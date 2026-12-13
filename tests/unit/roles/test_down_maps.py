"""Prevent a refusal path of down living only in its playbook, where the forge's uninstall cannot share it."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_down_holds_only_its_input_checks_and_role_calls():
    tasks = yaml.safe_load((ROOT / "playbooks/down.yml").read_text())[0]["tasks"]
    others = [
        task["name"]
        for task in tasks
        if "ansible.builtin.assert" not in task
        and "ansible.builtin.include_role" not in task
        and task.get("ansible.builtin.include_tasks")
        not in ("tasks/limits.yml", "tasks/remove_feature.yml", "tasks/local_owner.yml")
        and task.get("ansible.builtin.import_tasks") != "tasks/installation.yml"
    ]
    assert others == [], f"down.yml runs work of its own: {others}"
    roles = [task["ansible.builtin.include_role"] for task in tasks if "ansible.builtin.include_role" in task]
    # The way back's own check changes nothing, so it may stand before the give-back check pauses the follow.
    assert [role.get("tasks_from") for role in roles[:3]] == ["test_mode", "down_local_check", "give_back_check"]
    assert tasks[[t.get("ansible.builtin.include_role") for t in tasks].index(roles[0])]["vars"] == {
        "__porelo_test_switches": []
    }, "the test mode goes first, before any check may refuse"
