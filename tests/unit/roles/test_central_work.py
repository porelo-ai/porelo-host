"""The check of the projects' work before a forge goes, run by the real ansible-playbook against a stand-in program."""

import json
import os
import subprocess
from pathlib import Path

import pytest

PLAY = Path(__file__).resolve().parent / "plays/central_work.yml"
GATES = ("web", "git", "runner")


def ask(tmp_path, state=None, gates=(), projects=True, marked=False):
    """The exit code, the output and the program's calls, with work that is not at its central forge."""
    root = tmp_path / "root"
    units = root / "etc/systemd/system"
    units.mkdir(parents=True)
    features = root / "etc/porelo-host/features"
    features.mkdir(parents=True)
    if projects:
        (root / "etc/porelo-host/projects").mkdir()
    if marked:
        (root / "var/lib/porelo-host").mkdir(parents=True)
        (root / "var/lib/porelo-host/taking-off").touch()
    if state:
        (features / "forge.json").write_text(json.dumps({"feature": "forge", "state": state}))
    for gate in gates:
        (units / f"porelo-forge-{gate}.socket").touch()
    calls = tmp_path / "calls"
    program = tmp_path / "porelo-host"
    program.write_text(f'#!/bin/sh\necho "$*" >> {calls}\necho "alpha/app ahead by 1 commit(s)" >&2\nexit 65\n')
    program.chmod(0o755)
    given = {"__base_feature_root": str(root), "__porelo_host_program": str(program)}
    done = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(PLAY), "-e", json.dumps(given)],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    asked = calls.read_text().splitlines() if calls.exists() else []
    return done.returncode, done.stdout + done.stderr, asked


@pytest.mark.parametrize(
    "state, gates",
    [("installed", GATES), ("installed", ()), ("installing", ()), (None, ()), ("removing", GATES)]
    + [("removing", (gate,)) for gate in GATES],
)
def test_work_not_at_central_stops_the_removal_unless_an_earlier_one_closed_the_forge(tmp_path, state, gates):
    """Prevent commits that exist on this host alone from going with its forge because the check was skipped."""
    code, output, asked = ask(tmp_path, state, gates)
    assert asked == ["project give-back-check"], f"the check must be asked: {output}"
    assert code != 0 and "ahead by 1 commit(s)" in output, output


def test_a_removal_that_stopped_after_closing_the_forge_goes_on(tmp_path):
    """Prevent a host whose down stopped halfway from never being given back, its copies being gone already."""
    code, output, asked = ask(tmp_path, "removing")
    assert (code, asked) == (0, []), f"nothing is left to compare: {output}"


def test_a_taking_off_that_had_passed_the_check_goes_on_once_the_forge_is_gone(tmp_path):
    """Prevent a server from never being taken off after a break, its forge and the forge's record being gone."""
    code, output, asked = ask(tmp_path, marked=True)
    assert (code, asked) == (0, []), output


@pytest.mark.parametrize("state, gates", [("installed", GATES), ("installed", ()), (None, ("web",))])
def test_its_mark_excuses_nothing_while_anything_of_the_forge_stands(tmp_path, state, gates):
    code, output, asked = ask(tmp_path, state, gates, marked=True)
    assert code != 0 and asked == ["project give-back-check"], output


def test_a_host_without_projects_is_not_asked(tmp_path):
    """Prevent a host that never had a project from being refused for a file only a forge writes."""
    code, output, asked = ask(tmp_path, "installed", GATES, projects=False)
    assert (code, asked) == (0, []), output
