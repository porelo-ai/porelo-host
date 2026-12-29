"""down's hold on people's unattended starts, run by the real ansible-playbook against a stand-in host program."""

import json
import os
import subprocess
from pathlib import Path

import yaml

ROLE_DOWNS = ("porelo.host.matrix :", "porelo.host.vm_pool :", "porelo.host.forge :", "porelo.host.base :")

# The stand-in logs each call; FAIL_HOLD makes the hold fail for alice alone, ADMIT is a record the hold's run lays down
# as a follow admitting someone in between would, and FAIL_RELEASE makes the release fail.
STAND_IN = """#!/bin/sh
here=$(dirname "$0")
echo "$*" >> "$here/calls.log"
if [ "$*" = "starts hold" ]; then
    if [ -f "$here/FAIL_HOLD" ]; then echo "alice: the hold could not be written" >&2; exit 1; fi
    if [ -f "$here/ADMIT" ]; then cp "$here/ADMIT" "$here/people/erin.conf"; chmod 600 "$here/people/erin.conf"; fi
fi
if [ "$*" = "starts release" ] && [ -f "$here/FAIL_RELEASE" ]; then
    echo "alice: the release could not be written" >&2; exit 1
fi
exit 0
"""


def host(tmp_path, records):
    """A people directory with the given records and a stand-in host program beside it."""
    people = tmp_path / "people"
    people.mkdir(mode=0o700)
    for user, text in records.items():
        path = people / f"{user}.conf"
        path.write_text(text)
        path.chmod(0o600)
    program = tmp_path / "porelo-host"
    program.write_text(STAND_IN)
    program.chmod(0o755)
    return people, program


def calls(tmp_path):
    log = tmp_path / "calls.log"
    return log.read_text().splitlines() if log.exists() else []


def run_down(tmp_path, people, program, **given):
    inventory = tmp_path / "inventory.yml"
    inventory.write_text(
        "all:\n  hosts:\n    localhost:\n  vars:\n    porelo_host_inventory_version: 3\n    porelo_host_installation: host\n"
        "    porelo_host_name: alpha\n"
    )
    done = subprocess.run(
        [
            "ansible-playbook",
            "-c",
            "local",
            "-i",
            str(inventory),
            "porelo.host.down",
            "-e",
            json.dumps({"__porelo_people_dir": str(people), "__porelo_host_program": str(program), **given}),
        ],
        env=dict(os.environ, ANSIBLE_STDOUT_CALLBACK="porelo.host.lines", ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [json.loads(line) for line in done.stdout.splitlines()]
    started = [line["task"] for line in lines if line["state"] == "started"]
    return done.returncode, started, done.stdout + done.stderr


HOST_ADMIN = "member=host-admin\nlocked=false\nssh=ssh-ed25519 AAAA\nexpires=\n"


def test_down_holds_a_kept_host_admins_starts_before_the_last_check_and_anything_stops(tmp_path):
    """Prevent a person down keeps, a host admin by default, from having their planner start tasks during down."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN})
    code, started, output = run_down(tmp_path, people, program)
    assert code == 0, output
    assert calls(tmp_path) == ["starts hold"], f"down must hold once and release nothing: {output}"
    hold = next(i for i, task in enumerate(started) if "Hold every admitted person's unattended starts" in task)
    last_check = max(i for i, task in enumerate(started) if "still holds a membership" in task)
    assert hold < last_check, f"the hold must come before the last answer: {started}"
    first_down = min(
        i for i, task in enumerate(started) if task.startswith(ROLE_DOWNS) or "porelo.host.porelo : down" in task
    )
    assert hold < first_down, f"the hold must come before anything is taken down: {started}"


def test_the_organizations_keys_go_after_every_feature(tmp_path):
    """Prevent a host with a project and a forge from being left half taken down: the forge's removal checks the
    project's work with the organization's read keys."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN})
    code, started, output = run_down(tmp_path, people, program)
    assert code == 0, output
    features = [i for i, task in enumerate(started) if task.startswith("Read whether a feature is installed")]
    keys = [i for i, task in enumerate(started) if "Remove both timers' units, the organization's keys" in task]
    assert len(features) == 8 and len(keys) == 1, f"four locks taken, four features taken out, one removal: {started}"
    assert features[-1] < keys[0], f"the keys must outlive the features: {started}"


def test_a_failed_hold_stops_down_by_name_and_releases_what_it_held(tmp_path):
    """Prevent down going past a person whose starts were not held, or others staying held on a host kept up."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN, "bob": HOST_ADMIN})
    (tmp_path / "FAIL_HOLD").touch()
    code, started, output = run_down(tmp_path, people, program)
    assert code != 0, output
    assert "alice" in output and "could not be written" in output, output
    assert calls(tmp_path) == ["starts hold", "starts release"], output
    assert not any(task.startswith(ROLE_DOWNS) for task in started), f"nothing may be taken down: {started}"
    assert not any("porelo.host.porelo : down |" in task for task in started), f"nothing may be taken down: {started}"


def test_a_refusal_after_the_hold_releases_it_and_stops_down(tmp_path):
    """Prevent a host that stays up after the last refusal from keeping every person's unattended starts held."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN})
    (tmp_path / "ADMIT").write_text("member=alpha developer\nlocked=false\nssh=ssh-ed25519 EEEE\nexpires=\n")
    code, started, output = run_down(tmp_path, people, program)
    assert code != 0, output
    assert "erin (alpha developer)" in output, output
    assert calls(tmp_path) == ["starts hold", "starts release"], output
    assert not any(task.startswith(ROLE_DOWNS) for task in started), f"nothing may be taken down: {started}"


def test_a_taking_off_stops_on_a_person_it_never_named(tmp_path):
    """Prevent the account of somebody a follow admitted since the answer from staying behind or going unnamed."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN})
    (tmp_path / "ADMIT").write_text(HOST_ADMIN)
    code, started, output = run_down(
        tmp_path, people, program, porelo_host_taking_off=True, porelo_host_accounts=["alice"]
    )
    assert code != 0 and "did not name these people" in output and "erin" in output, output
    assert calls(tmp_path) == ["starts hold", "starts release"], output
    assert not any(task.startswith(ROLE_DOWNS) for task in started), f"nothing may be taken down: {started}"


def test_the_homeservers_lock_waits_for_the_people_to_be_purged(tmp_path):
    """Prevent the Matrix adapter from refusing to expel a person because the run already takes the feature out."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN})
    code, started, output = run_down(
        tmp_path,
        people,
        program,
        porelo_host_taking_off=True,
        porelo_host_accounts=["alice"],
        __base_feature_root=str(tmp_path),
    )
    purge = started.index("Purge a person whose account Porelo made")
    locks = [i for i, task in enumerate(started) if task.startswith("Read whether a feature is installed")]
    assert "person purge alice --server-taken-off" in calls(tmp_path), output
    # Three locks before the people, the homeserver's after them; what follows is the removal.
    assert [i < purge for i in locks[:4]] == [True, True, True, False], started


def test_a_failed_release_after_a_refusal_is_said_beside_the_refusal(tmp_path):
    """Prevent a release that failed on a host staying up from going unsaid, leaving people held without word."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN})
    (tmp_path / "FAIL_HOLD").touch()
    (tmp_path / "FAIL_RELEASE").touch()
    code, unused_started, output = run_down(tmp_path, people, program)
    assert code != 0, output
    assert "the hold could not be written" in output and "the release could not be written" in output, output


def test_recorded_people_without_a_host_program_stop_down_before_anything_stops(tmp_path):
    """Prevent a host whose program is gone from being taken down over people whose starts nothing holds."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN})
    program.unlink()
    code, started, output = run_down(tmp_path, people, program)
    assert code != 0, output
    assert str(program) in output, output
    assert not any(task.startswith(ROLE_DOWNS) for task in started), f"nothing may be taken down: {started}"


def test_no_people_and_no_host_program_let_down_through_without_a_hold(tmp_path):
    """Keep a down after an up that stopped before the host program from being refused for a hold nobody needs."""
    code, unused_started, output = run_down(tmp_path, tmp_path / "no-people", tmp_path / "no-program")
    assert code == 0, output


def test_up_releases_the_downs_hold_before_anything_follows():
    """Prevent an up after a down that failed past its hold from never following again, since follows refuse while
    the hold stands, or an up lifting more than that hold."""
    root = Path(__file__).resolve().parents[3]
    listed = yaml.safe_load((root / "roles/porelo/tasks/person.yml").read_text())
    tasks = [step for task in listed for step in (task, *task.get("block", []))]
    argv = [task.get("ansible.builtin.command", {}).get("argv") for task in tasks]
    follow = argv.index(["env", "-i", "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "/usr/sbin/porelo-host", "org", "follow"])
    release = argv.index(
        ["env", "-i", "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "/usr/sbin/porelo-host", "starts", "release"]
    )
    timer = next(
        i for i, task in enumerate(tasks) if "organization.yml" in str(task.get("ansible.builtin.include_tasks"))
    )
    assert release < timer, "the release must come before organization.yml starts the follow timer"
    assert release < follow, "the release must come before up's own follow"
    lifts = [a for a in argv if a and ("lift" in a or "hold" in a)]
    assert lifts == [], f"up lifts nothing but the down's hold: {lifts}"
    up = yaml.safe_load((root / "playbooks/up.yml").read_text())
    roles = [t.get("ansible.builtin.include_role", {}) for play in up for t in play.get("tasks", [])]
    called = [(r.get("name"), r.get("tasks_from")) for r in roles]
    assert called.index(("porelo.host.forge", None)) < called.index(("porelo.host.porelo", "person")), called


def test_a_forge_uninstall_on_a_host_that_keeps_running_holds_nobody(tmp_path):
    """Prevent a give-back check that is no down from holding every person's starts with nobody to release them."""
    people, program = host(tmp_path, {"alice": HOST_ADMIN})
    play = Path(__file__).resolve().parent / "plays/give_back_check.yml"
    given = {
        "__porelo_people_dir": str(people),
        "__porelo_host_program": str(program),
        "porelo_host_give_back_people": False,
    }
    done = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(play), "-e", json.dumps(given)],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert calls(tmp_path) == [], f"no hold and no release without down: {done.stdout}"
