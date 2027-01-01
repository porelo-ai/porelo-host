#!/usr/bin/env python3
"""Build the all-architecture Debian package from the checked collection tarball, without installing it.

Run where Ansible is, through build/tools.sh: it reads the playbooks' steps with Ansible's own YAML library."""

import argparse
import io
import json
import re
import shutil
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import yaml

PACKAGE = Path(__file__).resolve().parents[1] / "packages/porelo-host-collection"
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-snapshot(?:\.[0-9]+)?)?")
ROOT_FILES = {"MANIFEST.json", "FILES.json", "README.md", "LICENSE", "CHANGELOG.md"}
ROOT_DIRS = {"meta", "roles", "playbooks", "plugins"}


def unpack(source, destination):
    with tarfile.open(source, "r:gz") as archive:
        names = set()
        for member in archive.getmembers():
            path = PurePosixPath(member.name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or not path.parts
                or any(part.startswith(".") for part in path.parts)
                or (path.parts[0] not in ROOT_DIRS and str(path) not in ROOT_FILES)
                or not (member.isdir() or member.isfile())
                or str(path) in names
            ):
                raise ValueError(f"Unsafe or unexpected archive member: {member.name}")
            names.add(str(path))
            target = destination.joinpath(*path.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as data, target.open("xb") as output:
                    shutil.copyfileobj(data, output)
                target.chmod(0o644)
        for needed in ("MANIFEST.json", "FILES.json", "README.md", "LICENSE", "meta/runtime.yml"):
            if needed not in names:
                raise ValueError(f"Collection archive lacks {needed}")
    manifest = json.loads((destination / "MANIFEST.json").read_text(encoding="utf-8"))
    identity = manifest["collection_info"]
    version = identity["version"]
    if identity["namespace"] != "porelo" or identity["name"] != "host" or not VERSION.fullmatch(version):
        raise ValueError("The archive must name porelo.host and a release or snapshot version")
    return version.replace("-snapshot", "~snapshot")


def hand_over(version, installed):
    """The version of a hand-over: above the installed snapshot, below the channel's next, so that one still comes."""
    numbered = re.fullmatch(r"([0-9]+\.[0-9]+\.[0-9]+)~snapshot\.[0-9]+", installed)
    if not numbered or numbered[1] != version.split("~")[0]:
        raise ValueError(f"--installed must be a numbered snapshot of {version.split('~')[0]}, not {installed}")
    return f"{installed}+local.{datetime.now(timezone.utc):%Y%m%dT%H%M%S}"


def first_porelo(collection):
    """The first porelo with every feature this collection knows, from the one place that names it."""
    names = yaml.safe_load((collection / "roles/porelo/vars/main.yml").read_text(encoding="utf-8"))
    version = str(names["__porelo_gvisor_floor"])
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:~snapshot\.[0-9]+)?", version):
        raise ValueError(f"__porelo_gvisor_floor is no version of porelo: {version}")
    return version


def copy(source, destination, mode):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(mode)


def steps(playbook):
    """A playbook's described steps in its order, so the entry names them where no Ansible stands yet."""
    found = []
    for play in yaml.safe_load(playbook.read_text(encoding="utf-8")):
        for task in play["tasks"]:
            step = task.get("vars", {}).get("porelo_host_step")
            if step is None:
                continue
            if set(step) != {"text", "seconds", "part"} or task["name"] in [known["task"] for known in found]:
                raise ValueError(f"{playbook.name}: the step {task['name']} lacks a field or stands twice")
            condition = str(task.get("when", ""))
            if "porelo_host_installation == 'host'" in condition:
                # A host's own set-up is host up's, never the entry's; its summary is written beside each feature.
                if "__porelo_host_set_up" in condition:
                    continue
                step = {**step, "part": "host"}
            found.append({"task": task["name"], **step})
    if not found:
        raise ValueError(f"{playbook.name} describes no step")
    return found


def owned_by_root(member):
    # Every file of the package is root's, with no time of the machine that built it.
    member.uid = member.gid = 0
    member.uname = member.gname = "root"
    member.mtime = 0
    return member


def payload(stage, names):
    """A gzip tar of the given files and folders under stage, as dpkg reads one: ./-relative, root's."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz", format=tarfile.GNU_FORMAT) as archive:
        archive.add(stage, arcname=".", recursive=False, filter=owned_by_root)
        for path in names:
            archive.add(path, arcname="./" + path.relative_to(stage).as_posix(), recursive=False, filter=owned_by_root)
    return data.getvalue()


def ar_member(name, content):
    header = f"{name:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(content):<10}`\n".encode("ascii")
    return header + content + (b"\n" if len(content) % 2 else b"")


def write_deb(stage, artifact):
    """The Debian package format: an ar archive of debian-binary, control.tar.gz and data.tar.gz, in that order."""
    control = payload(stage / "DEBIAN", [stage / "DEBIAN/control"])
    files = sorted(path for path in stage.rglob("*") if "DEBIAN" not in path.relative_to(stage).parts)
    data = payload(stage, files)
    with artifact.open("xb") as target:
        target.write(b"!<arch>\n")
        for name, content in (("debian-binary", b"2.0\n"), ("control.tar.gz", control), ("data.tar.gz", data)):
            target.write(ar_member(name, content))


def build(source, output, installed=None):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="collection-deb-", dir=output) as temporary:
        stage = Path(temporary)
        collection = stage / "usr/share/porelo-host/collection/ansible_collections/porelo/host"
        collection.mkdir(parents=True)
        version = unpack(source, collection)
        if installed is not None:
            version = hand_over(version, installed)
        copy(PACKAGE / "installation", stage / "usr/libexec/porelo-host/installation", 0o755)
        copy(
            PACKAGE / "org.porelo.host.installation.policy",
            stage / "usr/share/polkit-1/actions/org.porelo.host.installation.policy",
            0o644,
        )
        catalogue = stage / "usr/share/porelo-host/steps.json"
        catalogue.write_text(
            json.dumps(
                {name: steps(collection / f"playbooks/{name}.yml") for name in ("up", "remove", "down")}, indent=2
            )
            + "\n",
            encoding="utf-8",
        )
        catalogue.chmod(0o644)
        copy(collection / "LICENSE", stage / "usr/share/doc/porelo-host-collection/copyright", 0o644)
        control = stage / "DEBIAN/control"
        control.parent.mkdir()
        control.write_text(
            (PACKAGE / "control")
            .read_text(encoding="utf-8")
            .replace("@VERSION@", version)
            .replace("@PORELO@", first_porelo(collection)),
            encoding="utf-8",
        )
        control.chmod(0o644)
        for directory in (stage, *(path for path in stage.rglob("*") if path.is_dir())):
            directory.chmod(0o755)
        artifact = output / f"porelo-host-collection_{version}_all.deb"
        if artifact.exists():
            raise ValueError(f"The package already exists: {artifact}")
        metadata = control.read_text(encoding="utf-8")
        if f"Package: porelo-host-collection\nVersion: {version}\n" not in metadata:
            raise ValueError(f"Unexpected package metadata: {metadata}")
        write_deb(stage, artifact)
        print(f"OK    {artifact}: porelo-host-collection {version}, root-owned payload")
        return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tarball", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--installed",
        metavar="VERSION",
        help="build a hand-over, versioned <VERSION>+local.<UTC stamp>, for a machine that holds this snapshot",
    )
    args = parser.parse_args()
    try:
        build(args.tarball, args.output, args.installed)
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError) as error:
        print(f"REFUSED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
