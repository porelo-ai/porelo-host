"""The one copy of the shared download scripts reaches the tarball and the host, and a tarball without it is refused."""

import io
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / ".github/actions/porelo-fetch"
STAGED = Path("roles/base/files/porelo-fetch")
SHIPPED = ["pinned.sh", "porelo-image.sh", "porelo-packages.sh", "mirrors/ubuntu.list"]


def checkout(tmp_path):
    """A checkout holding only the staging script and the shared folder, as the script finds its own root."""
    (tmp_path / "build").mkdir()
    shutil.copy(ROOT / "build/stage-fetch.sh", tmp_path / "build/stage-fetch.sh")
    shutil.copytree(SOURCE, tmp_path / ".github/actions/porelo-fetch")
    return tmp_path


def stage(root):
    return subprocess.run(["sh", str(root / "build/stage-fetch.sh")], capture_output=True, text=True, check=False)


def test_the_staged_folder_is_the_shared_folders_scripts_and_lists_and_nothing_else(tmp_path):
    """Prevent a second tracked copy, or a stale file, standing in the collection beside the shared one."""
    root = checkout(tmp_path)
    (root / STAGED).mkdir(parents=True)
    (root / STAGED / "stale.sh").write_text("left from an older build")
    done = stage(root)
    assert done.returncode == 0, done.stderr
    staged = {str(path.relative_to(root / STAGED)) for path in (root / STAGED).rglob("*") if path.is_file()}
    wanted = {"pinned.sh", "porelo-image.sh", "porelo-packages.sh"} | {
        f"mirrors/{path.name}" for path in (SOURCE / "mirrors").glob("*.list")
    }
    assert staged == wanted
    for name in wanted:
        assert (root / STAGED / name).read_bytes() == (SOURCE / name).read_bytes()


def test_a_shared_folder_that_lacks_a_script_stops_the_staging_loudly(tmp_path):
    """Prevent a tarball built from half a folder, which check-tarball would refuse only later."""
    root = checkout(tmp_path)
    (root / ".github/actions/porelo-fetch/pinned.sh").unlink()
    done = stage(root)
    assert done.returncode != 0 and "pinned.sh is missing" in done.stderr
    assert not (root / STAGED).exists()


def tarball(path, names):
    with tarfile.open(path, "w:gz") as tar:
        for name in names:
            entry = tarfile.TarInfo(name)
            entry.size = 1
            tar.addfile(entry, io.BytesIO(b"x"))
    return path


BASE = ["MANIFEST.json", "FILES.json", "README.md", "LICENSE", "meta/runtime.yml"]


def check(path):
    return subprocess.run(
        ["sh", str(ROOT / "build/check-tarball.sh"), str(path)], capture_output=True, text=True, check=False
    )


def test_a_tarball_that_ships_the_staged_files_is_accepted(tmp_path):
    done = check(tarball(tmp_path / "c.tar.gz", BASE + [f"{STAGED}/{name}" for name in SHIPPED]))
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("missing", SHIPPED)
def test_a_tarball_built_without_the_staging_is_refused_naming_the_file(tmp_path, missing):
    """Prevent a collection whose up fails on a host for want of the scripts every download calls."""
    names = BASE + [f"{STAGED}/{name}" for name in SHIPPED if name != missing]
    done = check(tarball(tmp_path / "c.tar.gz", names))
    assert done.returncode == 1 and f"lacks {STAGED}/{missing}" in done.stderr


def test_base_puts_the_scripts_on_the_host_before_it_changes_its_sources_and_both_before_any_install():
    """Prevent an apt call, or a fetch of another role, running before the shared mirrors and scripts are there."""
    main = yaml.safe_load((ROOT / "roles/base/tasks/main.yml").read_text())
    included = [step.get("ansible.builtin.include_tasks", "") for step in main]
    names = [Path(text).name for text in included]
    assert names.index("cpu.yml") < names.index("fetch.yml") < names.index("install.yml")
    fetch = yaml.safe_load((ROOT / "roles/base/tasks/fetch.yml").read_text())
    kinds = [next(key for key in step if key.startswith("ansible.builtin.")) for step in fetch]
    assert kinds == [
        "ansible.builtin.stat",
        "ansible.builtin.assert",
        "ansible.builtin.copy",
        "ansible.builtin.command",
    ]
    assert fetch[2]["ansible.builtin.copy"]["src"] == "{{ role_path }}/files/porelo-fetch/"
    argv = fetch[3]["ansible.builtin.command"]["argv"]
    assert 'bash "$1/porelo-packages.sh" mirrors "$2"' in argv[2] and argv[-1].startswith("ubuntu-")


def test_the_scripts_go_where_porelo_machines_puts_them_in_one_variable_every_play_loads():
    plays = yaml.safe_load((ROOT / "playbooks/up.yml").read_text())
    assert all("vars/fetch.yml" in play["vars_files"] for play in plays)
    assert yaml.safe_load((ROOT / "playbooks/vars/fetch.yml").read_text()) == {
        "__porelo_host_fetch": "/usr/local/lib/porelo-fetch"
    }
