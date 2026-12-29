"""The taking off's own steps, run by the real ansible-playbook in plays of the tests' own."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
PLAYS = Path(__file__).resolve().parent / "plays"
PROGRAM = """#!/bin/sh
here=$(dirname "$0")
echo "$*" >> "$here/calls"
[ "$3" != refused ] || { echo "refused has commits that wait" >&2; exit 65; }
"""


def run(play, **given):
    done = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(play), "-e", json.dumps(given)],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


def purge(tmp_path, *accounts):
    (tmp_path / "var/lib/porelo-host").mkdir(parents=True)
    program = tmp_path / "porelo-host"
    program.write_text(PROGRAM)
    program.chmod(0o755)
    given = {"__porelo_host_program": str(program), "__base_feature_root": str(tmp_path)}
    code, output = run(PLAYS / "taking_off.yml", porelo_host_accounts=list(accounts), **given)
    calls = tmp_path / "calls"
    asked = calls.read_text().splitlines() if calls.exists() else []
    return code, output, asked, (tmp_path / "var/lib/porelo-host/taking-off").exists()


def test_each_person_is_purged_in_the_order_named_and_then_the_checks_count_as_passed(tmp_path):
    code, output, asked, marked = purge(tmp_path, "anna", "adam")
    assert code == 0 and marked, output
    assert asked == [f"person purge {name} --server-taken-off" for name in ("anna", "adam")]


# The next feature's removal would take the forge with commits that exist nowhere else.
def test_one_refused_purge_stops_with_every_feature_standing(tmp_path):
    code, output, asked, marked = purge(tmp_path, "refused", "adam")
    assert code != 0 and "commits that wait" in output and not marked
    assert "person purge adam --server-taken-off" not in asked


def test_a_local_installation_has_nobody_to_purge(tmp_path):
    code, output, asked, marked = purge(tmp_path)
    assert (code, asked, marked) == (0, [], True), output


@pytest.mark.parametrize("playbook", ["down", "remove"])
def test_the_accounts_go_after_the_last_check_and_before_any_feature(playbook):
    """Their purge needs the forge, the homeserver, forge.conf and Porelo."""
    tasks = yaml.safe_load((ROOT / f"playbooks/{playbook}.yml").read_text())[0]["tasks"]
    files = [str(task.get("ansible.builtin.include_tasks", "")) for task in tasks]
    at = files.index("tasks/taking_off.yml")
    check = next(
        index
        for index, task in enumerate(tasks)
        if task.get("ansible.builtin.include_role", {}).get("tasks_from") == "give_back_check"
    )
    removals = [
        index
        for index, task in enumerate(tasks)
        if files[index] == "tasks/remove_feature.yml" and task["vars"]["__porelo_host_phase"] == "remove"
    ]
    assert check < at < min(removals)
    assert tasks[at]["when"] == "porelo_host_taking_off | default(false) | bool", "a plain run keeps the accounts"


def test_an_up_forgets_a_taking_off_before_it_changes_anything_else():
    tasks = yaml.safe_load((ROOT / "playbooks/up.yml").read_text())[0]["tasks"]
    names = [task["name"] for task in tasks]
    assert names.index("Forget a taking off that this run goes back on") < names.index(
        "Prepare the machine with Porelo's setup script"
    )


@pytest.mark.parametrize("recorded, taken", [(True, True), (False, False)])
def test_a_services_account_is_used_only_where_the_feature_is_recorded(tmp_path, recorded, taken):
    """Prevent an account somebody else made from being used for a service, and removed with its home later."""
    features = tmp_path / "etc/porelo-host/features"
    features.mkdir(parents=True)
    if recorded:
        (features / "forge.json").write_text("{}")
    code, output = accounts_checked(tmp_path)
    assert (code == 0) == taken, output
    assert taken or "are not Porelo's: root;" in output


@pytest.mark.parametrize("sign", ["etc/porelo-host/host.yml", "etc/systemd/system/porelo-forge-git.socket"])
def test_a_server_set_up_before_there_was_a_record_is_raised_as_ever(tmp_path, sign):
    """Prevent an update from stopping on the accounts of a server whose first up recorded nothing."""
    (tmp_path / sign).parent.mkdir(parents=True)
    (tmp_path / sign).touch()
    if "systemd" in sign:
        # Raised once since, for another feature: the folder of the records is there, this one's record is not.
        (tmp_path / "etc/porelo-host/features").mkdir(parents=True)
    code, output = accounts_checked(tmp_path)
    assert code == 0, output


def test_a_new_machine_with_such_an_account_is_refused(tmp_path):
    code, output = accounts_checked(tmp_path)
    assert code != 0 and "are not Porelo's: root;" in output


@pytest.mark.parametrize(
    "kind, set_up, sign, refused",
    [
        ("host", True, None, True),
        ("host", True, "etc/porelo-host/host.yml", False),
        ("host", True, "var/lib/porelo-host/accounts/porelo-telemetry", False),
        ("host", False, None, False),
        ("local", True, None, False),
    ],
)
def test_the_telemetrys_account_is_checked_where_a_host_is_set_up(tmp_path, kind, set_up, sign, refused):
    """Prevent an account of the telemetry's name from being used and later removed, which no feature names."""
    # The folder of the records, so the server is none from before there were any.
    (tmp_path / "etc/porelo-host/features").mkdir(parents=True)
    if sign:
        (tmp_path / sign).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / sign).touch()
    given = {"porelo_host_installation": kind, "__porelo_host_set_up": set_up, "__porelo_host_changing": []}
    given["__porelo_host_service_accounts"] = [{"feature": "telemetry", "account": "root"}]
    code, output = run(PLAYS / "foreign_accounts.yml", __base_feature_root=str(tmp_path), **given)
    assert (code != 0) is refused, output


# root has the number 0 on every machine.
@pytest.mark.parametrize(
    "mark, taking_off, goes", [("0\n", True, True), ("1107\n", True, False), (None, True, False), (None, False, True)]
)
def test_only_ups_mark_of_the_very_number_lets_the_taking_off_take_an_account(tmp_path, mark, taking_off, goes):
    """Prevent an account somebody made later under a service's name from going with its home."""
    if mark is not None:
        (tmp_path / "var/lib/porelo-host/accounts").mkdir(parents=True)
        (tmp_path / "var/lib/porelo-host/accounts/root").write_text(mark)
    given = {"__base_feature_root": str(tmp_path), "porelo_host_taking_off": taking_off}
    code, output = run(PLAYS / "service_account_whose.yml", base_service_account="root", **given)
    assert code == 0 and f"goes={goes}" in output, output


def accounts_checked(root):
    return run(
        PLAYS / "foreign_accounts.yml",
        __base_feature_root=str(root),
        __porelo_host_changing=["forge"],
        porelo_host_installation="local",
        __porelo_host_set_up=True,
        # root stands on every machine.
        __porelo_host_service_accounts=[
            {"feature": "forge", "account": "root"},
            {"feature": "matrix", "account": "root"},
        ],
    )


def test_an_account_nobody_has_and_a_feature_nobody_asked_for_stop_nothing(tmp_path):
    accounts = [{"feature": "forge", "account": "porelo-none"}, {"feature": "matrix", "account": "root"}]
    given = {"__porelo_host_changing": ["forge"], "__porelo_host_service_accounts": accounts}
    given |= {"porelo_host_installation": "local", "__porelo_host_set_up": True}
    code, output = run(PLAYS / "foreign_accounts.yml", __base_feature_root=str(tmp_path), **given)
    assert code == 0, output
