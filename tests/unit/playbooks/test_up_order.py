"""up: a run the check refuses changes nothing, so no task that writes comes before the check."""

from pathlib import Path

import yaml

PLAY = yaml.safe_load((Path(__file__).parents[3] / "playbooks/up.yml").read_text())[0]
# Task files only these steps include, which hold asserts alone.
READING = {
    "ansible.builtin.assert",
    "ansible.builtin.include_tasks",
    "ansible.builtin.import_tasks",
    "ansible.builtin.fail",
    "ansible.builtin.set_fact",
}


def test_nothing_is_written_before_the_check():
    before = []
    for task in PLAY["tasks"]:
        if task.get("ansible.builtin.include_role", {}).get("name") == "porelo.host.check":
            break
        before.append(task)
    else:
        raise AssertionError("up includes no check")
    writing = [task["name"] for task in before if not READING & task.keys()]
    assert not writing, f"up changes the machine before the check may refuse: {writing}"
