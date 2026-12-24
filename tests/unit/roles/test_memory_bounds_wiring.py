"""Where a host's memory bounds are written and taken away: never too late for a service, never left behind."""

import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
# The task file that makes each service's account, and the one that takes it away.
ACCOUNTS = {
    "forge": ("tasks/accounts.yml", "tasks/down.yml"),
    "matrix": ("tasks/account.yml", "tasks/down_account.yml"),
    "telemetry": ("tasks/account.yml", "tasks/down.yml"),
}


def tasks(path):
    """The tasks of a file of the collection."""
    return yaml.safe_load((ROOT / path).read_text())


def at(rows, holds):
    """Where the one task stands that this holds for."""
    found = [index for index, task in enumerate(rows) if holds(task)]
    assert len(found) == 1, [rows[index]["name"] for index in found]
    return found[0]


def calls(entry):
    """Whether a task includes this entry point of the base role."""
    return lambda task: task.get("ansible.builtin.include_role") == {"name": "porelo.host.base", "tasks_from": entry}


def test_every_role_that_makes_an_account_is_known_here():
    making = {
        path.parts[-3]
        for path in (ROOT / "roles").glob("*/tasks/*.yml")
        if any(task.get("ansible.builtin.user", {}).get("create_home") for task in tasks(path.relative_to(ROOT)) or [])
    }
    assert making == set(ACCOUNTS)


@pytest.mark.parametrize("role", ACCOUNTS)
def test_a_services_account_has_its_own_bound_before_anything_of_it_starts(role):
    """Harm: the telemetry, the forge or the homeserver is ended by a person's bound."""
    rows = tasks(f"roles/{role}/{ACCOUNTS[role][0]}")
    made = at(rows, lambda task: task.get("ansible.builtin.user", {}).get("create_home"))
    bound = at(rows, calls("bounds_account"))
    linger = at(rows, lambda task: "enable-linger" in str(task.get("ansible.builtin.command", "")))
    assert made < bound < linger
    assert "porelo_host_installation" in rows[bound]["when"], "a person's own computer gets no bound"


@pytest.mark.parametrize("role", ACCOUNTS)
def test_a_services_bound_goes_after_its_processes_and_before_its_account(role):
    """Harm: a person who gets the account's number later is held to the forge's bound."""
    rows = tasks(f"roles/{role}/{ACCOUNTS[role][1]}")
    stopped = at(rows, lambda task: "terminate-user" in str(task.get("ansible.builtin.shell", "")))
    lifted = at(rows, calls("down_bounds"))
    gone = at(rows, lambda task: task.get("ansible.builtin.user", {}).get("state") == "absent")
    assert stopped < lifted < gone


def test_the_bounds_stand_before_the_first_service_and_come_with_every_later_feature():
    """Harm: the telemetry starts under no bound, or a forge that comes later leaves everybody their old share."""
    rows = tasks("playbooks/up.yml")[0]["tasks"]
    bounds = at(rows, calls("bounds"))
    assert at(rows, calls_role("base")) < bounds < at(rows, calls_role("telemetry"))
    assert rows[bounds]["when"] == "porelo_host_installation == 'host'"


def calls_role(name):
    """Whether a task includes this role whole."""
    return lambda task: task.get("ansible.builtin.include_role") == {"name": f"porelo.host.{name}"}


def test_the_root_entry_knows_every_setting_up_keeps():
    """Harm: the entry refuses the host's own settings, and no feature can be added."""
    loader = importlib.machinery.SourceFileLoader(
        "installation_kept", str(ROOT / "packages/porelo-host-collection/installation")
    )
    spec = importlib.util.spec_from_loader(loader.name, loader)
    entry = importlib.util.module_from_spec(spec)
    loader.exec_module(entry)
    kept = json.dumps(tasks("playbooks/tasks/keep.yml")[1]["vars"])
    assert entry.KEPT.fullmatch("porelo_host_people") and "|people|" in kept
    assert not entry.KEPT.fullmatch("porelo_host_peoples")


def test_down_lets_sshd_forget_the_waiting_people_before_the_text_it_names_goes():
    """Harm: a host given back goes on showing a line of Porelo's to logins, or sshd names a file that is missing."""
    rows = tasks("roles/porelo/tasks/down.yml")
    units = at(rows, lambda task: "/etc/systemd/system/porelo-host-follow.timer" in task.get("loop", []))
    settings = at(rows, lambda task: "20-porelo-host-waiting.conf" in str(task.get("ansible.builtin.file", "")))
    reload = at(rows, lambda task: task.get("ansible.builtin.service") == {"name": "ssh", "state": "reloaded"})
    text = at(rows, lambda task: "waiting-banner" in str(task.get("ansible.builtin.file", "")))
    assert units < settings < reload < text
    # A reload that failed is made up for by the next run, which finds the text and no settings any more.
    assert "waiting-banner" in str(rows[at(rows, lambda task: task.get("register") == "__porelo_waiting")])
    assert "__porelo_waiting.stat.exists" in rows[reload]["when"]


def test_the_way_back_takes_every_shared_bound_away():
    """Harm: a machine given back holds its next owner's logins to Porelo's bounds."""
    written = {
        row["name"]
        for task in tasks("roles/base/tasks/bounds.yml")
        for row in (task["loop"] if isinstance(task.get("loop"), list) else [])
    }
    written |= {
        task["vars"]["__base_slice"]["name"]
        for task in tasks("roles/base/tasks/bounds.yml")
        if "__base_slice" in task.get("vars", {}) and "{{" not in task["vars"]["__base_slice"]["name"]
    }
    rows = tasks("roles/base/tasks/down.yml")
    shared = tasks("roles/base/vars/main.yml")["__base_shared_units"]
    gone = rows[at(rows, lambda task: "50-porelo-host.conf" in str(task.get("ansible.builtin.file", "")))]
    assert "__base_shared_units" in gone["loop"] and written == set(shared)
    assert {"user-.slice", "user.slice", "machine.slice", "system.slice", "ssh.service"} <= written
    folders = [row["ansible.builtin.file"]["path"] for row in rows if "ansible.builtin.file" in row]
    assert not [path for path in folders if path.endswith(".d")], "a drop-in of the admin's own goes with the folder"
    assert "inventory.json" in str(rows[-1]), "a way back that stopped before its end is run again from the settings"
