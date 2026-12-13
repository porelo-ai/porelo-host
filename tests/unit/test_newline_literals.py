"""A '\\n' in a template reaches Jinja as a newline only from a double-quoted YAML string; in a plain or folded block it
stays a backslash and an n, and a split or join on it silently does nothing."""

from pathlib import Path

import re

import pytest
import yaml

ROOT = Path(__file__).parents[2]
FILES = sorted(
    path
    for pattern in ("roles/*/tasks/*.yml", "playbooks/*.yml", "playbooks/tasks/*.yml", "extensions/molecule/*/*.yml")
    for path in ROOT.glob(pattern)
)


# A quoted '\n' or "\n" inside a {{ }} expression: shell and regular expressions outside one mean the two characters.
LITERAL = re.compile(r"\{\{(?:(?!\}\}).)*?['\"]\\n['\"]", re.S)


def strings(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value)
    elif isinstance(node, str):
        yield node


@pytest.mark.parametrize("path", FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_no_template_holds_a_backslash_n_that_yaml_left_as_two_characters(path):
    found = [text for text in strings(yaml.safe_load(path.read_text())) if LITERAL.search(text)]
    assert not found, f"templates whose \\n is no newline: {found}"
