"""Prevent up passing with a gVisor no task can use, and down failing or keeping silent about one that stays."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
FLOOR = yaml.safe_load((ROOT / "roles/porelo/vars/main.yml").read_text())["__porelo_gvisor_floor"]
READY = {"v": 1, "state": "installed", "release": "B", "named": "B", "oldest": "A"}


def script(folder, status, install='{"v": 1, "changed": true, "release": "B"}', code=0):
    """Porelo's script as far as these tasks call it: its answers, and an install that may fail with its words."""
    (folder / "status").write_text(status if isinstance(status, str) else json.dumps(status))
    (folder / "install").write_text(install)
    path = folder / "porelo-gvisor.sh"
    path.write_text(
        '#!/bin/sh\n[ "$2" = --json ] || exit 2\necho "$1" >> "${0%/*}/log"\n'
        f'[ "$1" = status ] || [ {code} = 0 ] || {{ echo "echo marker" >&2; exit {code}; }}\ncat "${{0%/*}}/$1"\n'
    )
    path.chmod(0o755)


def play(folder, tasks, *options, **given):
    variables = {
        "tasks_from": tasks,
        "__porelo_gvisor_script": str(folder / "porelo-gvisor.sh"),
        "__porelo_host_limits": {"services": 1.0, "machines": 1.0, "polling": 1.0, "retries": 1.0},
        **given,
    }
    done = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(HERE / "plays/gvisor.yml"), "-e", json.dumps(variables), *options],
        env=dict(os.environ, ANSIBLE_STDOUT_CALLBACK="porelo.host.lines", ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    return done, done.stdout + done.stderr


@pytest.mark.parametrize("changed", [True, False])
def test_up_installs_gvisor_and_says_whether_anything_changed(tmp_path, changed):
    script(tmp_path, READY, json.dumps({"v": 1, "changed": changed, "release": "B"}))
    done, said = play(tmp_path, "gvisor")
    assert done.returncode == 0, said
    assert (tmp_path / "log").read_text().split() == ["install", "status"]
    states = [json.loads(line).get("state") for line in done.stdout.splitlines() if line.startswith("{")]
    assert ("changed" in states) == changed, said


@pytest.mark.parametrize(
    "status, code, words",
    [
        (READY, 5, "echo marker"),
        (READY | {"release": "A"}, 0, "not the release"),
        ({"v": 1, "state": "partial", "release": "B", "named": "B", "missing": ["the lock"]}, 0, "not the release"),
        ("no answer", 0, "failed"),
    ],
)
def test_up_stops_where_gvisor_is_not_the_named_release_after_it(tmp_path, status, code, words):
    script(tmp_path, status, code=code)
    done, said = play(tmp_path, "gvisor")
    assert done.returncode != 0 and words in said, said


def test_up_stops_on_an_installed_porelo_without_the_script(tmp_path):
    done, said = play(tmp_path, "gvisor")
    assert done.returncode != 0 and FLOOR in said, said


# A dry run changes nothing, so neither the script nor its release need be there after it.
@pytest.mark.parametrize("there", [True, False])
def test_a_dry_run_passes_where_gvisor_is_still_to_come(tmp_path, there):
    if there:
        script(tmp_path, {"v": 1, "state": "absent", "named": "B", "oldest": "A"})
    done, said = play(tmp_path, "gvisor", "--check")
    assert done.returncode == 0, said
    assert not (tmp_path / "log").exists()


# The role's own default names a release older than the script, so a host that says nothing is refused too.
@pytest.mark.parametrize("version, asked", [("0.5.1", "0.5.1"), (None, "0.5.0"), ("", None)])
@pytest.mark.parametrize("answer", [0, 1])
def test_a_named_porelo_too_old_for_gvisor_is_refused(tmp_path, monkeypatch, version, asked, answer):
    dpkg = tmp_path / "dpkg"
    dpkg.write_text(f'#!/bin/sh\necho "$*" > "{tmp_path}/asked"\nexit {answer}\n')
    dpkg.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    done, said = play(tmp_path, "gvisor_version", **({} if version is None else {"porelo_version": version}))
    if asked is None:
        assert done.returncode == 0 and not (tmp_path / "asked").exists(), said
        return
    assert (tmp_path / "asked").read_text().split() == ["--compare-versions", asked, "ge", FLOOR]
    assert (done.returncode == 0) == (answer == 0), said
    assert answer == 0 or f"which porelo {asked} does not bring" in said, said


@pytest.mark.parametrize(
    "status, speaks",
    [
        (READY, True),
        ({"v": 1, "state": "absent", "named": "B", "oldest": "A"}, False),
        ("no answer", True),
        (None, False),
    ],
)
def test_down_says_that_gvisor_stays_and_never_fails_over_it(tmp_path, status, speaks):
    if status is not None:
        script(tmp_path, status)
    done, said = play(tmp_path, "gvisor_kept")
    assert done.returncode == 0, said
    assert ("gVisor stays on this host" in done.stdout) == speaks, said
    assert not (tmp_path / "log").exists() or (tmp_path / "log").read_text().split() == ["status"]


# Refused after the first change, a host would stand half upgraded over a word in its inventory.
def test_up_refuses_a_porelo_too_old_before_it_changes_anything():
    tasks = yaml.safe_load((ROOT / "playbooks/up.yml").read_text())[0]["tasks"]
    roles = [task.get("ansible.builtin.include_role", {}) for task in tasks]
    refusal = next(at for at, role in enumerate(roles) if role.get("tasks_from") == "gvisor_version")
    assert roles[refusal - 1].get("name") == "porelo.host.check", "nothing stands between the check and the refusal"
