"""The collection ships exactly the setup script its own pin names."""

import hashlib
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "roles/porelo/files/porelo-setup.sh"
CONTENT = b"#!/bin/sh\necho marker\n"
DIGEST = hashlib.sha256(CONTENT).hexdigest()


def names(tmp_path, digest):
    text = (ROOT / "roles/porelo/vars/main.yml").read_text()
    before, after = text.split("__porelo_setup_script:\n")
    url, sha256, rest = after.split("\n", 2)
    assert sha256.startswith("  sha256: ")
    path = tmp_path / "roles/porelo/vars/main.yml"
    path.parent.mkdir(parents=True)
    path.write_text(f'{before}__porelo_setup_script:\n{url}\n  sha256: {digest}\n{rest}')


@pytest.mark.parametrize("case,refused", [("right", None), ("missing", "lacks " + SCRIPT), ("other", "SHA-256")])
def test_a_tarball_without_the_pinned_script_is_refused(tmp_path, case, refused):
    names(tmp_path, DIGEST)
    for name in ("MANIFEST.json", "FILES.json", "README.md", "LICENSE", "meta/runtime.yml"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("{}\n")
    if case != "missing":
        (tmp_path / SCRIPT).parent.mkdir()
        (tmp_path / SCRIPT).write_bytes(CONTENT if case == "right" else b"echo another\n")
    tarball = tmp_path / "porelo-host-1.0.0.tar.gz"
    with tarfile.open(tarball, "w:gz") as archive:
        for path in sorted(tmp_path.rglob("*")):
            if path.is_file() and path != tarball:
                archive.add(path, str(path.relative_to(tmp_path)))
    done = subprocess.run(
        ["sh", str(ROOT / "build/check-tarball.sh"), str(tarball)], capture_output=True, text=True, check=False
    )
    assert (done.returncode == 0) is (refused is None), done.stderr
    assert refused is None or refused in done.stderr


@pytest.mark.parametrize("standing", [CONTENT, b"echo another\n", None])
def test_the_build_puts_the_pinned_script_in_place_and_keeps_one_that_fits(tmp_path, standing):
    names(tmp_path, DIGEST)
    (tmp_path / "build").mkdir()
    (tmp_path / "build/fetch-setup.sh").write_bytes((ROOT / "build/fetch-setup.sh").read_bytes())
    fetch = tmp_path / ".github/actions/porelo-fetch/pinned.sh"
    fetch.parent.mkdir(parents=True)
    # The shared rule's own tests hold what it does with a digest; here it only says what it was asked.
    fetch.write_text('pinned_fetch() { echo "$1 $2" > "$3.asked"; printf "#!/bin/sh\\necho marker\\n" > "$3"; }\n')
    script = tmp_path / SCRIPT
    script.parent.mkdir()
    if standing is not None:
        script.write_bytes(standing)
    done = subprocess.run(["sh", str(tmp_path / "build/fetch-setup.sh")], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert script.read_bytes() == CONTENT
    asked = (script.parent / "porelo-setup.sh.asked").read_text()
    assert asked.startswith("https://") and asked.endswith(f" {DIGEST}\n")
