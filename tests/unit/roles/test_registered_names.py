"""A task's own variable never takes a name a task registers: a registered result outranks it, so the task would
silently read the registered one."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[3]
FILES = sorted([*ROOT.glob("roles/*/tasks/*.yml"), *ROOT.glob("playbooks/*.yml"), *ROOT.glob("playbooks/tasks/*.yml")])


def tasks(node):
    """Every task in a file, blocks and plays opened."""
    if isinstance(node, list):
        for item in node:
            yield from tasks(item)
    elif isinstance(node, dict):
        if "name" in node or "register" in node:
            yield node
        for key in ("tasks", "block", "rescue", "always", "pre_tasks", "post_tasks"):
            yield from tasks(node.get(key))


@pytest.mark.parametrize("path", FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_no_task_variable_takes_a_registered_name(path):
    found = list(tasks(yaml.safe_load(path.read_text())))
    registered = {task["register"] for task in found if isinstance(task.get("register"), str)}
    shadowing = [
        (task.get("name"), name)
        for task in found
        if isinstance(task.get("vars"), dict)
        for name in task["vars"]
        if name in registered
    ]
    assert not shadowing, f"task variables that a registered result outranks: {shadowing}"
