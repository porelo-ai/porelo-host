"""Every assert's condition is a string: an unquoted ': ' inside one makes YAML read it as a mapping, which Ansible
refuses only when the task runs."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[2]
FILES = sorted(
    path
    for pattern in ("roles/*/tasks/*.yml", "playbooks/*.yml", "playbooks/tasks/*.yml", "extensions/molecule/*/*.yml")
    for path in ROOT.glob(pattern)
)


def tasks(node):
    if isinstance(node, list):
        for item in node:
            yield from tasks(item)
    elif isinstance(node, dict):
        yield node
        for key in ("tasks", "block", "rescue", "always", "pre_tasks", "post_tasks"):
            yield from tasks(node.get(key))


@pytest.mark.parametrize("path", FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_every_assert_condition_is_a_string(path):
    broken = []
    for task in tasks(yaml.safe_load(path.read_text())):
        module = task.get("ansible.builtin.assert")
        if isinstance(module, dict):
            that = module.get("that")
            broken += [
                condition
                for condition in (that if isinstance(that, list) else [that])
                if not isinstance(condition, str)
            ]
    assert not broken, f"conditions YAML did not read as strings: {broken}"
