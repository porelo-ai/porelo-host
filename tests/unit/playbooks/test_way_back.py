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


# The set-up's mark goes first, so a way back that stops halfway reads as partial and can be run again.
def test_the_way_back_takes_the_mark_away_before_anything_else():
    steps = yaml.safe_load((ROOT / "playbooks/tasks/remove_set_up.yml").read_text())
    assert steps[0]["ansible.builtin.file"] == {"path": "/var/lib/porelo-host/set-up", "state": "absent"}, steps[0]
    remove = names("remove.yml")
    check = remove.index("Stop while a project's work or a person's membership keeps the set-up")
    assert remove.index("Take the lock of each named feature, refused while held") < check
    assert check < remove.index("Take the VM pool out"), remove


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


# The filter stays with Porelo: a record of it would take it out with the set-up.
def test_the_filter_is_never_recorded_and_never_goes_with_the_way_back():
    install = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    recorded = [
        str(task["vars"]["base_added_packages"])
        for task in install
        if task.get("ansible.builtin.include_role", {}).get("tasks_from") == "added"
        and "base_added_packages" in task.get("vars", {})
    ]
    assert recorded and not [text for text in recorded if "porelo-message-sluice-filter" in text], recorded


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
