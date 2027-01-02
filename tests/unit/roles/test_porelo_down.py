"""What the porelo role puts on a host is known to its taking down."""

from pathlib import Path

import pytest
import yaml

TASKS = Path(__file__).resolve().parents[3] / "roles/porelo/tasks"
UNITS = "/etc/systemd/system/"


def tasks(name):
    return yaml.safe_load((TASKS / name).read_text())


def test_down_takes_every_unit_the_role_installs():
    installed = {
        unit
        for name in ("organization.yml", "person.yml")
        for task in tasks(name)
        if task.get("ansible.builtin.template", {}).get("dest") == UNITS + "{{ item }}"
        for unit in task["loop"]
    }
    down = tasks("down.yml")
    removed = {
        path.removeprefix(UNITS)
        for task in down
        if task.get("ansible.builtin.file", {}).get("state") == "absent"
        for path in task.get("loop", [])
        if path.startswith(UNITS)
    }
    stopped = {
        unit
        for task in down
        if task.get("ansible.builtin.systemd_service", {}).get("state") == "stopped"
        for unit in task.get("loop", [task["ansible.builtin.systemd_service"]["name"]])
    }
    assert {"porelo-host-follow.timer", "porelo-host-task-sweep.timer"} <= installed
    assert removed == installed
    assert stopped == {unit for unit in installed if unit.endswith(".timer")}


@pytest.mark.parametrize("scratch", ["/var/lib/porelo-host/scratch", "/var/cache/porelo-host-project-copy"])
def test_only_a_whole_down_removes_the_host_program_s_working_folders(scratch):
    """Prevent a repository's content staying on a server given back, and a running landing losing its folder."""
    down = tasks("down.yml")
    stopped = next(i for i, task in enumerate(down) if "porelo-host-follow.timer" in str(task.get("loop")))
    removing = [i for i, task in enumerate(down) if scratch in task.get("loop", [])]
    assert len(removing) == 1 and removing[0] > stopped, removing
    task = down[removing[0]]
    assert task["ansible.builtin.file"] == {"path": "{{ item }}", "state": "absent"} and "when" not in task
    forge = (TASKS.parents[1] / "forge/tasks/down.yml").read_text()
    assert scratch not in forge, "the forge alone is taken out of a host whose follow goes on"


def test_up_makes_the_administrators_group_it_records():
    """Prevent each repeated up from forgetting and recording again a group no follow has made yet."""
    steps = tasks("organization.yml")
    recorded = next(
        i for i, step in enumerate(steps) if step.get("vars", {}).get("base_added_groups") == ["porelo-host-admins"]
    )
    assert steps[recorded + 1]["ansible.builtin.group"] == {"name": "porelo-host-admins", "system": True}
    enabled = next(i for i, step in enumerate(steps) if "'name': 'porelo-host-follow.timer'" in str(step))
    assert recorded + 1 < enabled
