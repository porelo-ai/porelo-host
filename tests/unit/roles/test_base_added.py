"""Base's added step: each task that reads one kind's names runs only for that kind, since the others leave it undefined."""

from pathlib import Path

import pytest
import yaml

ROLES = Path(__file__).parents[3] / "roles"
TASKS = yaml.safe_load((ROLES / "base/tasks/added.yml").read_text())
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


# One program alone knows the record's form: no template puts a line together.
def test_the_record_is_written_by_its_program_alone():
    calls = [str(task["ansible.builtin.command"]) for task in TASKS if "ansible.builtin.command" in task]
    assert [call for call in calls if "/files/porelo-host-added" in call], calls
    assert not [task for task in TASKS if {"ansible.builtin.copy", "ansible.builtin.lineinfile"} & set(task)]


def adding(tasks):
    """Each task that installs a package or makes a group or porelo-people's member, with the tasks before it."""
    for number, task in enumerate(tasks):
        apt = task.get("ansible.builtin.apt", {})
        user = task.get("ansible.builtin.user", {})
        if apt.get("name") or "ansible.builtin.group" in task or "porelo-people" in user.get("groups", []):
            if (apt or task.get("ansible.builtin.group") or {}).get("state") != "absent":
                yield task, tasks[:number]


# A host is taken off by its record too, so nothing is added there that the record does not name first.
@pytest.mark.parametrize("path", sorted(ROLES.glob("*/tasks/*.yml")), ids=lambda p: "/".join(p.parts[-3::2]))
def test_whatever_adds_a_package_or_a_group_records_it_first_on_every_installation(path):
    for task, before in adding(yaml.safe_load(path.read_text()) or []):
        recording = [one for one in before if any(kind in one.get("vars", {}) for kind in KINDS)]
        assert recording, f"{path.name}: {task['name']} records nothing before it"
        assert not [one["name"] for one in recording if "== 'local'" in condition(one)]


@pytest.mark.parametrize(
    ("name", "kind", "made"), [("firewall", "firewall", "Write the rules"), ("ssh", "ssh", "key directory")]
)
def test_the_firewall_and_the_ssh_policy_are_recorded_before_they_are_made(name, kind, made):
    tasks = yaml.safe_load((ROLES / f"base/tasks/{name}.yml").read_text())
    names = [task["name"] for task in tasks]
    record = next(n for n, t in enumerate(tasks) if kind in t.get("ansible.builtin.command", {}).get("argv", []))
    assert record < next(n for n, text in enumerate(names) if made in text)
    assert "stat.exists" in condition(tasks[record])
