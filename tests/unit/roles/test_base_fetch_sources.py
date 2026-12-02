"""The base role's change of the host's Ubuntu sources and the update of apt's lists that must follow it."""

import os
import stat
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
STEP = next(
    step
    for step in yaml.safe_load((ROOT / "roles/base/tasks/fetch.yml").read_text())
    if "update the lists" in step["name"]
)
SCRIPT = STEP["ansible.builtin.command"]["argv"][2]


def host(tmp_path):
    """A fetch folder whose porelo-packages.sh writes the mirror list as the test says, a pinned.sh whose retry runs
    the command once, and an apt-get that counts its calls; all under a root the script's own variable names."""
    fetch = tmp_path / "fetch"
    fetch.mkdir()
    (fetch / "pinned.sh").write_text('pinned_retry() { shift; "$@"; }\n')
    (fetch / "porelo-packages.sh").write_text(
        'mkdir -p "$PORELO_PACKAGES_ROOT/etc/apt/porelo-mirrors" "$PORELO_PACKAGES_ROOT/etc/apt/sources.list.d"\n'
        'printf "%b" "$MIRRORS" > "$PORELO_PACKAGES_ROOT/etc/apt/porelo-mirrors/ubuntu.list"\n'
        'echo "URIs: mirror+file:/etc/apt/porelo-mirrors/ubuntu.list" > "$PORELO_PACKAGES_ROOT/etc/apt/sources.list.d/ubuntu.sources"\n'
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "apt-get").write_text(f'#!/bin/sh\necho "$*" >> {tmp_path}/apt\n[ -z "$UPDATE_FAILS" ]\n')
    (bin_dir / "apt-get").chmod(0o755 | stat.S_IEXEC)
    return fetch, bin_dir


def run(tmp_path, mirrors, update_fails=False):
    fetch, bin_dir = host(tmp_path) if not (tmp_path / "fetch").exists() else (tmp_path / "fetch", tmp_path / "bin")
    done = subprocess.run(
        ["bash", "-c", SCRIPT, "porelo-mirrors", str(fetch), "ubuntu-26.04"],
        capture_output=True,
        text=True,
        check=False,
        env=dict(
            os.environ,
            PATH=f"{bin_dir}:{os.environ['PATH']}",
            PORELO_PACKAGES_ROOT=str(tmp_path / "root"),
            MIRRORS=mirrors,
            UPDATE_FAILS="yes" if update_fails else "",
        ),
    )
    calls = (tmp_path / "apt").read_text().splitlines() if (tmp_path / "apt").exists() else []
    return done, calls


A = "http://a/ubuntu/\\tpriority:1\\nhttp://b/ubuntu/\\tpriority:2\\n"
B_FIRST = "http://b/ubuntu/\\tpriority:1\\nhttp://a/ubuntu/\\tpriority:2\\n"
OTHER = "http://c/ubuntu/\\tpriority:1\\n"
UPDATE = "update -qq -o APT::Update::Error-Mode=any"


def test_the_lists_are_updated_when_the_sources_change_and_then_not_again(tmp_path):
    """Prevent packages not found because apt's lists predate the sources, whatever age they have."""
    done, calls = run(tmp_path, A)
    assert done.returncode == 0 and "lists-updated" in done.stdout and calls == [UPDATE], done.stderr
    done, calls = run(tmp_path, A)
    assert "lists-updated" not in done.stdout and calls == [UPDATE]
    done, calls = run(tmp_path, OTHER)
    assert "lists-updated" in done.stdout and calls == [UPDATE, UPDATE]


def test_a_mirror_that_only_moved_in_the_list_changes_nothing(tmp_path):
    """Prevent a flapping mirror reporting changed on every run and updating the lists each time."""
    run(tmp_path, A)
    done, calls = run(tmp_path, B_FIRST)
    assert "lists-updated" not in done.stdout and calls == [UPDATE]


def test_a_run_that_died_between_the_change_and_the_update_is_healed_by_the_next(tmp_path):
    """Prevent sources changed, lists never updated, and the rerun seeing nothing to do."""
    done, calls = run(tmp_path, A, update_fails=True)
    assert done.returncode != 0 and not (tmp_path / "fetch/apt-updated.stamp").exists()
    done, calls = run(tmp_path, A)
    assert done.returncode == 0 and "lists-updated" in done.stdout and calls == [UPDATE, UPDATE]
    assert (tmp_path / "fetch/apt-updated.stamp").exists()
