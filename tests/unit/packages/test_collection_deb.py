"""Guard the installed privilege boundary and prevent collection archive path escapes."""

import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

BUILD = Path(__file__).parents[3] / "build/build-collection-deb.py"
FIRST = "0.5.1~snapshot.4711"


def archive(tmp_path, extra=None):
    source = tmp_path / "collection.tar.gz"
    galaxy = (BUILD.parent.parent / "galaxy.yml").read_text().splitlines()
    version = next(line.split(":", 1)[1].strip() for line in galaxy if line.startswith("version:"))
    files = {
        "MANIFEST.json": json.dumps({"collection_info": {"namespace": "porelo", "name": "host", "version": version}}),
        "FILES.json": "{}",
        "README.md": "Collection\n",
        "LICENSE": "License\n",
        "meta/runtime.yml": "requires_ansible: '>=2.19.0'\n",
        "plugins/callback/lines.py": "# callback\n",
        "roles/porelo/vars/main.yml": f'__porelo_gvisor_floor: "{FIRST}"\n',
    }
    files.update(
        {
            f"playbooks/{name}.yml": (BUILD.parent.parent / f"playbooks/{name}.yml").read_text()
            for name in ("up", "remove", "down")
        }
    )
    files.update(extra or {})
    with tarfile.open(source, "w:gz") as tar:
        for name, content in files.items():
            record = tarfile.TarInfo(name)
            if isinstance(content, tuple):
                record.type, record.linkname = content
                tar.addfile(record)
            else:
                payload = content.encode()
                record.size = len(payload)
                tar.addfile(record, io.BytesIO(payload))
    return source, version.replace("-snapshot", "~snapshot")


def ar_members(deb):
    """The members of a Debian package's ar archive, by name, in their order."""
    raw = deb.read_bytes()
    assert raw.startswith(b"!<arch>\n")
    members, offset = {}, 8
    while offset < len(raw):
        header = raw[offset : offset + 60]
        assert header.endswith(b"`\n"), header
        name, size = header[:16].decode().strip(), int(header[48:58])
        members[name] = raw[offset + 60 : offset + 60 + size]
        offset += 60 + size + size % 2
    return members


def build(tmp_path, source, *options):
    return subprocess.run(
        [sys.executable, str(BUILD), *options, str(source), str(tmp_path / "out")],
        text=True,
        capture_output=True,
        check=False,
    )


# A hand-over that sorts above a later channel build would keep a machine from ever taking that one.
def test_a_hand_over_lies_between_the_installed_snapshot_and_the_next(tmp_path):
    source, version = archive(tmp_path)
    release = version.split("~")[0]
    done = build(tmp_path, source, "--installed", f"{release}~snapshot.75")
    assert done.returncode == 0, done.stdout + done.stderr
    (deb,) = (tmp_path / "out").glob("*.deb")
    made = re.fullmatch(r"porelo-host-collection_(.+)_all\.deb", deb.name)[1]
    assert re.fullmatch(re.escape(f"{release}~snapshot.75+local.") + r"[0-9]{8}T[0-9]{6}", made), made
    with tarfile.open(fileobj=io.BytesIO(ar_members(deb)["control.tar.gz"])) as meta:
        assert f"Version: {made}\n" in meta.extractfile("./control").read().decode()
    if shutil.which("dpkg"):
        for lower, higher in ((f"{release}~snapshot.75", made), (made, f"{release}~snapshot.76")):
            subprocess.run(["dpkg", "--compare-versions", lower, "lt", higher], check=True)


@pytest.mark.parametrize("installed", ["0.0.1~snapshot.75", "{release}~snapshot", "{release}~snapshot.75+local.1"])
def test_a_hand_over_for_another_release_or_an_unnumbered_snapshot_is_refused(tmp_path, installed):
    source, version = archive(tmp_path)
    done = build(tmp_path, source, "--installed", installed.format(release=version.split("~")[0]))
    assert done.returncode != 0 and "REFUSED" in done.stderr, done.stdout + done.stderr
    assert not list(tmp_path.rglob("*.deb"))


def test_deb_contains_only_packaged_code_and_exact_polkit_authorization(tmp_path):
    source, version = archive(tmp_path)
    done = build(tmp_path, source)
    assert done.returncode == 0, done.stdout + done.stderr
    deb = tmp_path / f"out/porelo-host-collection_{version}_all.deb"
    members = ar_members(deb)
    assert list(members) == ["debian-binary", "control.tar.gz", "data.tar.gz"]
    assert members["debian-binary"] == b"2.0\n"
    with tarfile.open(fileobj=io.BytesIO(members["control.tar.gz"])) as meta:
        control = meta.extractfile("./control").read().decode()
    if shutil.which("dpkg-deb"):
        # Where dpkg is at hand, it must read the package as its own.
        assert subprocess.check_output(["dpkg-deb", "-f", str(deb), "Package"], text=True) == (
            "porelo-host-collection\n"
        )
    assert "Package: porelo-host-collection\n" in control
    assert f"Version: {version}\n" in control
    depends = next(line for line in control.splitlines() if line.startswith("Depends:"))
    # porelo's package brings this one onto every machine, so ansible-core must not come with it.
    assert {value.strip() for value in depends.split(":", 1)[1].split(",")} == {
        f"porelo (>= {FIRST})",
        "python3",
    }
    with tarfile.open(fileobj=io.BytesIO(members["data.tar.gz"])) as payload:
        members = payload.getmembers()
        assert all(member.uid == 0 and member.gid == 0 and not member.mode & 0o022 for member in members)
        executable = payload.getmember("./usr/libexec/porelo-host/installation")
        assert executable.mode == 0o755
        assert payload.extractfile(executable).read().startswith(b"#!/usr/bin/python3 -I\n")
        assert payload.getmember("./usr/share/porelo-host/collection/ansible_collections/porelo/host/MANIFEST.json")
        steps = json.loads(payload.extractfile("./usr/share/porelo-host/steps.json").read())
        for playbook in ("up", "remove"):
            tasks = [step["task"] for step in steps[playbook]]
            assert tasks and len(tasks) == len(set(tasks)), tasks
        assert {step["part"] for step in steps["up"]} == {
            "setup",
            "matrix",
            "forge",
            "kvm",
            "vm-pool",
            "gvisor",
            "host",
        }
        assert {step["part"] for step in steps["remove"]} == {"locks", "matrix", "forge", "kvm", "vm-pool", "setup"}
        actions_path = "./usr/share/polkit-1/actions/org.porelo.host.installation.policy"
        policy = ET.fromstring(payload.extractfile(actions_path).read())
        actions = policy.findall("action")
        assert len(actions) == 1 and actions[0].get("id") == "org.porelo.host.installation"
        annotations = {node.get("key"): node.text for node in actions[0].findall("annotate")}
        assert annotations == {
            "org.freedesktop.policykit.exec.path": "/usr/libexec/porelo-host/installation",
            "org.freedesktop.policykit.exec.allow_gui": "true",
        }
        assert [node.text for node in actions[0].find("defaults")] == ["auth_admin"] * 3


# A package without the porelo it needs, or with words in its place, could stand beside one that knows fewer features.
@pytest.mark.parametrize("floor", ['"0.5.1), other (= 1"', '""', "null"])
def test_a_first_porelo_that_is_no_version_makes_no_package(tmp_path, floor):
    source = archive(tmp_path, {"roles/porelo/vars/main.yml": f"__porelo_gvisor_floor: {floor}\n"})[0]
    done = build(tmp_path, source)
    assert done.returncode != 0 and "REFUSED" in done.stderr
    assert not list(tmp_path.rglob("*.deb"))


# A collection archive must never overwrite the builder's files or install a link or a hidden file.
@pytest.mark.parametrize(
    "name, content",
    [
        ("../echo-marker", "marker"),
        ("/tmp/echo-marker", "marker"),
        ("plugins/callback/planted.py", (tarfile.SYMTYPE, "/tmp/echo-marker")),
        # To a member the archive holds, so only its kind can refuse it.
        ("plugins/callback/planted.py", (tarfile.LNKTYPE, "plugins/callback/lines.py")),
        ("plugins/callback/.planted.py", "marker"),
    ],
)
def test_unsafe_archive_is_refused_without_a_package(tmp_path, name, content):
    source = archive(tmp_path, {name: content})[0]
    done = build(tmp_path, source)
    assert done.returncode != 0
    assert "REFUSED" in done.stderr and name in done.stderr
    assert not list(tmp_path.rglob("*.deb"))
