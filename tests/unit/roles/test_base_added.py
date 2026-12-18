"""Base's added step: each task that reads one kind's names runs only for that kind, since the others leave it undefined."""

from pathlib import Path

import pytest
import yaml

TASKS = yaml.safe_load((Path(__file__).parents[3] / "roles/base/tasks/added.yml").read_text())
KINDS = ["base_added_packages", "base_added_groups", "base_added_members"]


def condition(task):
    when = task.get("when", [])
    return " ".join(when if isinstance(when, list) else [when])


@pytest.mark.parametrize("task", [t for t in TASKS if "assert" not in str(t)], ids=lambda t: t["name"])
def test_a_task_reading_one_kinds_names_runs_only_for_that_kind(task):
    body = yaml.safe_dump({k: v for k, v in task.items() if k not in ("name", "when")})
    read = [variable for variable in KINDS if variable in body.replace(f"{variable} is defined", "")]
    # Run only for its kind, or choose the kind inside the expression itself, as the getent call and the record do.
    assert not read or "__base_added_kind ==" in condition(task) + body, f"{task['name']} reads {read} for every kind"


# The root entry refuses a state directory of any other mode, and its plan reads the records as the caller's account.
def test_the_state_directory_is_made_readable_before_the_records_own():
    made = [
        (item["path"], item["mode"])
        for task in TASKS
        if task.get("ansible.builtin.file", {}).get("state") == "directory"
        for item in task.get("loop", [])
    ]
    assert made[:2] == [("/var/lib/porelo-host", "0755"), ("/var/lib/porelo-host/added", "0755")], made
