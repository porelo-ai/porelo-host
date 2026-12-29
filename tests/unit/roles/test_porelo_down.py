"""What the porelo role puts on a host is known to its taking down."""

from pathlib import Path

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


def test_up_makes_the_administrators_group_it_records():
    """Prevent each repeated up from forgetting and recording again a group no follow has made yet."""
    steps = tasks("organization.yml")
    recorded = next(
        i for i, step in enumerate(steps) if step.get("vars", {}).get("base_added_groups") == ["porelo-host-admins"]
    )
    assert steps[recorded + 1]["ansible.builtin.group"] == {"name": "porelo-host-admins", "system": True}
    enabled = next(i for i, step in enumerate(steps) if "'name': 'porelo-host-follow.timer'" in str(step))
    assert recorded + 1 < enabled
