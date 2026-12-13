"""The way back and the run for another person refuse before anything changes: the owner check run under a test root,
and the order and content of the playbooks' steps read from their files."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).parent
ROOT = Path(__file__).parents[3]


def owner(tmp_path, kept, variables):
    if kept is not None:
        (tmp_path / "etc/porelo-host").mkdir(parents=True)
        (tmp_path / "etc/porelo-host/local.json").write_text(json.dumps(kept) + "\n")
    done = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(HERE / "plays" / "local-owner.yml"),
            "-e",
            json.dumps(variables | {"__porelo_host_owner_root": str(tmp_path)}),
        ],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize(
    "kept, variables, refused",
    [
        (
            {"person": "alice", "matrix_port": 8448},
            {"porelo_host_installation": "local", "porelo_host_person": "bob"},
            True,
        ),
        (
            {"person": "alice", "matrix_port": 8448},
            {"porelo_host_installation": "local", "porelo_host_person": "alice"},
            False,
        ),
        (
            None,
            {"porelo_host_installation": "local", "porelo_host_person": "bob"},
            False,
        ),
        (
            {"person": "alice", "matrix_port": 8448},
            {"porelo_host_installation": "host"},
            False,
        ),
    ],
    ids=["another-person", "same-person", "no-port-kept", "host"],
)
def test_a_local_installation_is_refused_to_another_person(tmp_path, kept, variables, refused):
    code, output = owner(tmp_path, kept, variables)
    assert (code != 0) == refused, output
    if refused:
        assert '"alice"\'s, not "bob"\'s' in output, output


def names(playbook):
    return [task["name"] for task in yaml.safe_load((ROOT / "playbooks" / playbook).read_text())[0]["tasks"]]


# Before the follow, the features or the person change: the owner and apt's answer on what the way back takes out.
def test_down_checks_the_owner_and_the_way_back_before_anything_but_the_test_mode_changes():
    steps = names("down.yml")
    owner_step = steps.index("Stop on a local installation that is another person's")
    way_back = steps.index("Stop when the way back would take out what the local installation did not add")
    first_change = steps.index("Stop while the host may not go down, with the follow paused for the last answer")
    assert owner_step < way_back < first_change, steps


def test_up_and_remove_check_the_owner_before_they_change_anything():
    up = names("up.yml")
    assert up.index("Stop on a local installation that is another person's") < up.index(
        "Ask whether this machine can do what this host wants, before anything is installed"
    )
    assert up.index("Stop on the releases channel without a host program it lists") < up.index(
        "Keep the settings this run reads, for the installation's root entry"
    )
    remove = names("remove.yml")
    assert remove.index("Stop on a local installation that is another person's") < remove.index(
        "Take the lock of each named feature, refused while held"
    )


# The filter stays with Porelo: never recorded, and apt's answer is read against what is taken out alone.
def test_the_filter_is_never_recorded_and_never_goes_with_the_way_back():
    install = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    recorded = [
        str(task["vars"]["base_added_packages"])
        for task in install
        if task.get("ansible.builtin.include_role", {}).get("tasks_from") == "added"
        and "base_added_packages" in task.get("vars", {})
    ]
    assert recorded and not [text for text in recorded if "porelo-message-sluice-filter" in text], recorded
    check = (ROOT / "roles/base/tasks/down_local_check.yml").read_text()
    assert "difference(__base_down_standing)" in check and "^Inst (\\S+)" in check


# porelo recommends the filter, so apt brings it in with porelo: the record leaves it out by name, whatever pulls it in.
def test_every_record_of_porelo_s_packages_leaves_the_filter_out_by_name():
    install = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    recording = [
        task
        for task in install
        if task.get("ansible.builtin.include_role", {}).get("tasks_from") == "added"
        and "base_added_packages" in task.get("vars", {})
    ]
    assert len(recording) == 2, [task["name"] for task in recording]
    assert all(task["vars"].get("base_added_kept") == ["porelo-message-sluice-filter"] for task in recording)
    added = (ROOT / "roles/base/tasks/added.yml").read_text()
    assert "difference(base_added_kept | default([]))" in added
