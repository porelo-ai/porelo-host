"""Hold the build scripts' fetches to the shared mechanisms: a pinned digest, a second source, and a loaded archive."""

import hashlib
import shutil
import stat
import subprocess
import sys
import tarfile
import io
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Stands in for curl as pinned.sh calls it: the url's file in $STUB_CURL_SERVES is served with 200, any other url with
# 404, and each url asked is logged.
CURL = f"""#!{sys.executable}
import os, shutil, sys
args = sys.argv[1:]
url = args[-1]
out = args[args.index("-o") + 1]
serves = os.environ["STUB_CURL_SERVES"]
with open(os.path.join(serves, "asked"), "a") as asked:
    asked.write(url + "\\n")
name = url.removeprefix("https://").replace("/", "_")
path = os.path.join(serves, name)
if os.path.isfile(path):
    shutil.copy(path, out)
    print("200", end="")
else:
    print("404", end="")
"""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def executable(path, text):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def stubs(tmp_path):
    """A folder of stand-in programs first on the PATH, and the folder curl serves from."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    serves = tmp_path / "serves"
    serves.mkdir()
    executable(bin_dir / "curl", CURL)
    return bin_dir, serves


def tree(tmp_path, *names):
    """A copy of the named files of this checkout, with the shared scripts linked in, whose scripts find their root."""
    copy = tmp_path / "checkout"
    for name in names:
        (copy / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, copy / name)
    (copy / ".github").symlink_to(ROOT / ".github")
    return copy


def environment(tmp_path, bin_dir, serves=None, **more):
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path / "home"), "PORELO_PINNED_MIRROR": ""}
    if serves is not None:
        env["STUB_CURL_SERVES"] = str(serves)
        env.pop("PORELO_PINNED_MIRROR")
    env.update(more)
    return env


def archive(directory, content=b"layer"):
    """An OCI archive podman could load, of one blob, and the reference that names it by the digest."""
    hex_ = sha256(content)
    index = json.dumps({"manifests": [{"digest": f"sha256:{hex_}"}]}).encode()
    directory.mkdir(parents=True, exist_ok=True)
    with tarfile.open(directory / f"{hex_}.tar", "w") as tar:
        for name, data in (("index.json", index), (f"blobs/sha256/{hex_}", content)):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return f"registry.example.org/tools/image:v1@sha256:{hex_}"


PODMAN = """#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_PODMAN_LOG"
case "$1 $2" in
    "image exists") [ -e "$STUB_PODMAN_LOG.loaded" ] || [ -n "${STUB_PODMAN_HAS:-}" ] ;;
    "load --input") touch "$STUB_PODMAN_LOG.loaded"; echo "Loaded image: localhost/loaded:latest" ;;
esac
"""


def run_tools(tmp_path, stubs, reference, archives, has=False):
    bin_dir, _serves = stubs
    executable(bin_dir / "podman", PODMAN)
    copy = tree(tmp_path, "build/tools.sh")
    (copy / "build/tools-image").write_text(reference + "\n")
    log = tmp_path / "podman.log"
    env = environment(tmp_path, bin_dir, STUB_PODMAN_LOG=str(log), HOST_TOOLS_IMAGES=str(archives))
    if has:
        env["STUB_PODMAN_HAS"] = "1"
    done = subprocess.run(
        ["sh", str(copy / "build/tools.sh"), "yamllint", "."], capture_output=True, text=True, check=False, env=env
    )
    return done, log.read_text().splitlines() if log.exists() else []


def test_tools_load_their_image_from_the_archive_where_podman_lacks_it(tmp_path, stubs):
    """Prevent the Ansible tools being pulled from a registry that may be down, bypassing the archive."""
    reference = archive(tmp_path / "archives")
    done, calls = run_tools(tmp_path, stubs, reference, tmp_path / "archives")
    assert done.returncode == 0, done.stderr
    verbs = [line.split()[0] + " " + line.split()[1] for line in calls]
    assert verbs[:2] == ["image exists", "load --input"], calls
    assert any(line.startswith("run ") and reference in line for line in calls), calls
    assert not any(line.startswith("pull") for line in calls), calls


def test_tools_load_nothing_where_podman_has_the_image(tmp_path, stubs):
    """Prevent a load of a gigabyte archive on every call."""
    reference = archive(tmp_path / "archives")
    done, calls = run_tools(tmp_path, stubs, reference, tmp_path / "archives", has=True)
    assert done.returncode == 0, done.stderr
    assert [line.split()[0] for line in calls] == ["image", "run"], calls


def run_sanity(tmp_path, stubs, reference, archives):
    """sanity.sh in a git checkout of its own, with podman a stand-in that logs each call."""
    bin_dir, _serves = stubs
    executable(bin_dir / "podman", PODMAN)
    copy = tree(tmp_path, "build/tools.sh", "build/sanity.sh")
    (copy / "build/tools-image").write_text(reference + "\n")
    git = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(copy)], check=True, env=git)
    subprocess.run(["git", "-C", str(copy), "add", "build"], check=True, env=git)
    log = tmp_path / "podman.log"
    env = environment(tmp_path, bin_dir, STUB_PODMAN_LOG=str(log), HOST_TOOLS_IMAGES=str(archives))
    done = subprocess.run(["sh", str(copy / "build/sanity.sh")], capture_output=True, text=True, check=False, env=env)
    return done, log.read_text().splitlines() if log.exists() else []


def test_sanity_builds_on_the_tools_image_from_the_archive_and_never_pulls_it(tmp_path, stubs):
    """Prevent the sanity image's build pulling the tools image from a registry that may be down, past the archive."""
    reference = archive(tmp_path / "archives")
    done, calls = run_sanity(tmp_path, stubs, reference, tmp_path / "archives")
    assert done.returncode == 0, done.stderr
    verbs = [" ".join(line.split()[:2]) for line in calls]
    assert verbs[:2] == ["image exists", "load --input"], calls
    build = next(line for line in calls if line.startswith("build "))
    assert "--pull=never" in build.split(), build
    assert verbs.index("load --input") < calls.index(build), calls
    assert not any(line.startswith("pull") or "--pull=missing" in line for line in calls), calls


def test_tools_fetch_only_loads_the_image_and_runs_nothing(tmp_path, stubs):
    """Prevent the fetch a caller makes before its own build starting a tool container or skipping the archive."""
    bin_dir, _serves = stubs
    reference = archive(tmp_path / "archives")
    executable(bin_dir / "podman", PODMAN)
    copy = tree(tmp_path, "build/tools.sh")
    (copy / "build/tools-image").write_text(reference + "\n")
    log = tmp_path / "podman.log"
    env = environment(tmp_path, bin_dir, STUB_PODMAN_LOG=str(log), HOST_TOOLS_IMAGES=str(tmp_path / "archives"))
    done = subprocess.run(
        ["sh", str(copy / "build/tools.sh"), "--fetch-only"], capture_output=True, text=True, check=False, env=env
    )
    assert done.returncode == 0, done.stderr
    calls = log.read_text().splitlines()
    verbs = [" ".join(line.split()[:2]) for line in calls]
    assert verbs[:2] == ["image exists", "load --input"], calls
    assert not any(line.startswith(("run ", "pull")) for line in calls), calls


def molecule_tree(tmp_path, stubs, content):
    """molecule.sh in a checkout whose package staging, libvirt and VM script are stand-ins that stop it after the image."""
    bin_dir, serves = stubs
    digest = sha256(content)
    copy = tree(tmp_path, "build/molecule.sh")
    (copy / "build/test-image").write_text(f"https://cloud-images.example.org/releases/ubuntu.img {digest}\n")
    executable(
        copy / "build/stage-packages.sh",
        '#!/bin/sh\nmkdir -p "$1" && echo 0.5.1 > "$1/porelo-host.version"\n',
    )
    executable(copy / "build/porelo-vm", '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$STUB_VM_LOG"\nexit 1\n')
    executable(bin_dir / "virsh", "#!/bin/sh\ncase \"$1\" in vol-list) printf 'Name Path\\n----\\n' ;; esac\n")
    return copy, digest


def run_molecule(tmp_path, stubs, copy):
    bin_dir, serves = stubs
    log = tmp_path / "vm.log"
    env = environment(tmp_path, bin_dir, serves, STUB_VM_LOG=str(log), PORELO_HOST_MOLECULE_POOL="off")
    done = subprocess.run(["sh", str(copy / "build/molecule.sh")], capture_output=True, text=True, check=False, env=env)
    return done, log.read_text().splitlines() if log.exists() else []


def test_molecule_takes_the_test_image_by_its_pinned_digest(tmp_path, stubs):
    """Prevent the VM's image being trusted on the word of a sums file served beside it."""
    _bin_dir, serves = stubs
    content = b"cloud image"
    copy, digest = molecule_tree(tmp_path, stubs, content)
    (serves / "cloud-images.example.org_releases_ubuntu.img").write_bytes(content)
    done, calls = run_molecule(tmp_path, stubs, copy)
    asked = (serves / "asked").read_text().split()
    assert asked == ["https://cloud-images.example.org/releases/ubuntu.img"], done.stderr
    assert calls and calls[0].startswith("base "), calls
    assert f"ubuntu.img.{digest}" in calls[0] and calls[0].split()[2] == digest, calls


def test_molecule_takes_the_test_image_from_porelo_files_when_its_own_address_refuses(tmp_path, stubs):
    """Prevent a down cloud-images.ubuntu.com failing the Build while the second source holds the image."""
    _bin_dir, serves = stubs
    content = b"cloud image"
    copy, digest = molecule_tree(tmp_path, stubs, content)
    second = f"fuinorg.jfrog.io_artifactory_porelo-files_pinned_{digest}_ubuntu.img"
    (serves / second).write_bytes(content)
    done, calls = run_molecule(tmp_path, stubs, copy)
    assert calls and calls[0].startswith("base "), (done.stderr, calls)
    assert "porelo-files/pinned/" + digest in (serves / "asked").read_text()


def test_molecule_refuses_an_image_of_another_digest_from_every_source(tmp_path, stubs):
    """Prevent a swapped image reaching the VM from either source."""
    _bin_dir, serves = stubs
    copy, digest = molecule_tree(tmp_path, stubs, b"cloud image")
    (serves / "cloud-images.example.org_releases_ubuntu.img").write_bytes(b"something else")
    (serves / f"fuinorg.jfrog.io_artifactory_porelo-files_pinned_{digest}_ubuntu.img").write_bytes(b"also else")
    done, calls = run_molecule(tmp_path, stubs, copy)
    assert done.returncode != 0 and calls == []
    assert "could not fetch" in done.stderr, done.stderr


def key_tree(tmp_path, stubs, key):
    """fetch-host-deb.sh in a checkout whose role pins the digest of these key bytes."""
    copy = tree(tmp_path, "build/fetch-host-deb.sh", "roles/porelo/vars/main.yml", "roles/porelo/defaults/main.yml")
    defaults = copy / "roles/porelo/defaults/main.yml"
    lines = [line for line in defaults.read_text().splitlines() if not line.startswith("porelo_key_sha256:")]
    defaults.write_text("\n".join(lines) + f'\nporelo_key_sha256: "{sha256(key)}"\n')
    return copy


def run_fetch_host_deb(tmp_path, stubs, copy):
    bin_dir, serves = stubs
    env = environment(tmp_path, bin_dir, serves)
    return subprocess.run(
        ["sh", str(copy / "build/fetch-host-deb.sh"), str(tmp_path / "packages")],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


KEY_URL = "fuinorg.jfrog.io_artifactory_api_security_keypair_porelo-packages_public"


def test_the_package_key_is_taken_by_its_pinned_digest(tmp_path, stubs):
    """Prevent the key being read from an address nothing holds to a digest."""
    _bin_dir, serves = stubs
    key = b"not a key, but the pinned bytes"
    (serves / KEY_URL).write_bytes(key)
    done = run_fetch_host_deb(tmp_path, stubs, key_tree(tmp_path, stubs, key))
    # It went past the fetch to the fingerprint, which these bytes cannot carry.
    assert "is not the one with the fingerprint" in done.stderr, done.stderr


def test_the_package_key_comes_from_porelo_files_when_its_own_address_refuses(tmp_path, stubs):
    """Prevent an outage of the package host's key address ending a Molecule run."""
    _bin_dir, serves = stubs
    key = b"not a key, but the pinned bytes"
    copy = key_tree(tmp_path, stubs, key)
    (serves / f"fuinorg.jfrog.io_artifactory_porelo-files_pinned_{sha256(key)}_public").write_bytes(key)
    done = run_fetch_host_deb(tmp_path, stubs, copy)
    assert "is not the one with the fingerprint" in done.stderr, done.stderr


def test_the_package_key_of_another_digest_is_refused_from_every_source(tmp_path, stubs):
    """Prevent a swapped key being installed as the one apt trusts."""
    _bin_dir, serves = stubs
    copy = key_tree(tmp_path, stubs, b"the pinned bytes")
    (serves / KEY_URL).write_bytes(b"swapped bytes")
    done = run_fetch_host_deb(tmp_path, stubs, copy)
    assert done.returncode != 0 and "cannot fetch Porelo's key" in done.stderr, done.stderr
