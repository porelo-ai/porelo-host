"""Where a host's memory bounds are written and taken away: never too late for a service, never left behind."""

import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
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
    # The base role's own is the step each of them makes it by.
    assert making == {*ACCOUNTS, "base"}


@pytest.mark.parametrize("role", ACCOUNTS)
def test_a_services_account_has_its_own_bound_before_anything_of_it_starts(role):
    """Harm: the telemetry, the forge or the homeserver is ended by a person's bound."""
    rows = tasks(f"roles/{role}/{ACCOUNTS[role][0]}")
    made = at(rows, lambda task: task.get("ansible.builtin.user", {}).get("create_home"))
    bound = at(rows, calls("bounds_account"))
    linger = at(rows, lambda task: "enable-linger" in str(task.get("ansible.builtin.command", "")))
    assert made < bound < linger
    assert rows[bound]["when"] == "__porelo_host_bounded | bool and not ansible_check_mode"


@pytest.mark.parametrize("role", ACCOUNTS)
def test_a_services_bound_goes_after_its_processes_and_before_its_account(role):
    """Harm: a person who gets the account's number later is held to the forge's bound."""
    rows = tasks(f"roles/{role}/{ACCOUNTS[role][1]}")
    stopped = at(rows, lambda task: "terminate-user" in str(task.get("ansible.builtin.shell", "")))
    lifted = at(rows, calls("down_bounds"))
    gone = at(rows, calls("service_account_down"))
    assert stopped < lifted < gone


@pytest.mark.parametrize("role", ACCOUNTS)
def test_a_services_account_is_marked_before_it_is_made(role):
    """Harm: the taking off leaves an account of ours, or removes one with its home that somebody else made."""
    rows = tasks(f"roles/{role}/{ACCOUNTS[role][0]}")
    assert at(rows, calls("service_account")) < at(rows, lambda task: "ansible.builtin.user" in task)
    mark = tasks("roles/base/tasks/service_account.yml")
    assert all(task["when"] == "__base_service_account.rc == 2" for task in mark[1:]), "one that stands gets no mark"
    made = at(mark, lambda task: "ansible.builtin.user" in task)
    assert made < at(mark, lambda task: "__base_service_account_made.uid" in str(task.get("ansible.builtin.copy")))


@pytest.mark.parametrize("role", ACCOUNTS)
def test_an_account_that_stays_keeps_what_somebody_else_runs_in_it(role):
    """Harm: the taking off ends every container in an account it says it leaves."""
    rows = tasks(f"roles/{role}/{ACCOUNTS[role][1]}")
    shell = at(rows, lambda task: "terminate-user" in str(task.get("ansible.builtin.shell", "")))
    assert at(rows, calls("service_account_whose")) < shell
    ours = False
    for line in rows[shell]["ansible.builtin.shell"]["cmd"].splitlines():
        # What follows a question for an account that goes, on its line or below it.
        ours |= "$ours" in line and "ours:+" not in line
        if re.search(r"rm --all|disable-linger|terminate-user|/runner|/tls|podman\.socket", line):
            assert ours or "ours:+" in line, line


def test_only_an_account_that_goes_is_removed():
    removed = [task for task in tasks("roles/base/tasks/service_account_down.yml") if "ansible.builtin.user" in task]
    assert [task["when"] for task in removed] == ["__base_service_accounts_ours[base_service_account]"]


def test_the_bounds_stand_before_the_first_service_and_come_with_every_later_feature():
    """Harm: the telemetry starts under no bound, or a forge that comes later leaves everybody their old share."""
    rows = tasks("playbooks/up.yml")[0]["tasks"]
    bounds = at(rows, calls("bounds"))
    assert at(rows, calls_role("base")) < bounds < at(rows, calls_role("telemetry"))
    assert rows[bounds]["when"] == "__porelo_host_bounded | bool"
    lifted = at(rows, calls("unbound"))
    assert bounds < lifted < at(rows, calls("service_slices"))
    assert rows[lifted]["when"] == "not (__porelo_host_bounded | bool)"


BOUNDED = [
    ({"porelo_host_installation": "host"}, True),
    ({"porelo_host_installation": "host", "porelo_host_people": 3}, True),
    ({}, True),
    ({"porelo_host_installation": "local", "porelo_host_people": 2}, True),
    ({"porelo_host_installation": "local", "porelo_host_people": None}, False),
    ({"porelo_host_installation": "local"}, False),
    ({"porelo_host_installation": "processor"}, False),
]


@pytest.mark.parametrize(("given", "bounded"), BOUNDED)
def test_a_host_and_a_local_machine_with_a_number_of_people_are_bounded_and_no_other(tmp_path, given, bounded):
    """Harm: a laptop's login is held to a bound, or the forge's settings and the bounds change each other's file."""
    settings = tasks("roles/forge/tasks/settings.yml")
    conf = settings[at(settings, lambda task: "forge.conf" in str(task.get("ansible.builtin.copy", "")))]
    names = ("forge_host", "forge_name", "forge_http_port", "forge_git_port", "forge_account")
    stand = dict.fromkeys((*names, "__porelo_host_forge_adapter"), "x") | {"porelo_host_bounds": {"people": 2}}
    rows = [
        {
            "name": "Write the settings",
            "ansible.builtin.copy": {
                "content": conf["ansible.builtin.copy"]["content"],
                "dest": str(tmp_path / "conf"),
            },
        },
        {
            "name": "Mark a bounded machine",
            "ansible.builtin.copy": {"content": "", "dest": str(tmp_path / "bounded")},
            "when": "__porelo_host_bounded | bool",
        },
    ]
    play(tmp_path, rows, stand | given, vars_files=["playbooks/vars/limits.yml"])
    assert (tmp_path / "bounded").exists() is bounded
    assert ("people=2" in (tmp_path / "conf").read_text().splitlines()) is bounded


def play(tmp_path, rows, given, vars_files=(), path=None):
    """Runs these tasks by the real ansible-playbook and returns its recap's number of changes."""
    book = tmp_path / "play.yml"
    handler = {"name": "Reload systemd for the memory bounds", "ansible.builtin.debug": {"msg": "reloaded"}}
    book.write_text(
        yaml.safe_dump(
            [
                {
                    "name": "Run the tasks",
                    "hosts": "localhost",
                    "gather_facts": False,
                    "vars_files": [str(ROOT / name) for name in vars_files],
                    "tasks": rows,
                    "handlers": [handler],
                }
            ]
        )
    )
    environment = dict(os.environ, ANSIBLE_NOCOLOR="1")
    if path is not None:
        environment["PATH"] = f"{path}{os.pathsep}{os.environ['PATH']}"
    done = subprocess.run(
        ["ansible-playbook", "-c", "local", "-i", "localhost,", str(book), "-e", json.dumps(given)],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return int(re.search(r"changed=([0-9]+)", done.stdout)[1])


def test_a_machine_without_a_number_any_more_loses_the_bounds_own_files_alone(tmp_path):
    """Harm: a computer stays held to shares nobody asks for, or loses a setting its admin made."""
    stub = tmp_path / "bin/getent"
    stub.parent.mkdir()
    stub.write_text('#!/bin/sh\n[ "$2" = porelo-forge ] || exit 2\necho "$2:x:1005:1005::/home/$2:/usr/sbin/nologin"\n')
    stub.chmod(0o755)
    root = tmp_path / "root"
    units = root / "etc/systemd/system"
    shared = tasks("roles/base/vars/main.yml")["__base_shared_units"]
    written = [*shared, "user-1005.slice"]
    kept = [units / "user.slice.d/60-admin.conf", units / "user-1009.slice.d/50-porelo-host.conf"]
    kept += [units / "porelo-host-verify-.service.d/50-porelo-host.conf"]
    for path in [units / f"{name}.d/50-porelo-host.conf" for name in written] + kept:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[Slice]\n")
    conf = root / "etc/porelo-host/forge.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text("host=laptop\naccount=porelo-forge\npeople=2\n")
    lift = [{"name": "Lift", "ansible.builtin.include_tasks": str(ROOT / "roles/base/tasks/unbound.yml")}]

    def run():
        given = {"__base_feature_root": str(root)}
        return play(tmp_path, lift, given, vars_files=["roles/base/vars/main.yml"], path=stub.parent)

    assert run() > 0
    assert sorted(path for path in units.rglob("*") if path.is_file()) == sorted(kept)
    assert sorted(path.name for path in units.iterdir()) == sorted({path.parent.name for path in kept})
    assert conf.read_text() == "host=laptop\naccount=porelo-forge\n"
    assert run() == 0, "a machine that has no bounds reports no change"
    conf.unlink()
    assert run() == 0 and not conf.exists()


def test_no_guard_of_the_bounds_repeats_the_condition():
    """Harm: one place bounds a server's account and another does not, so the second up changes what the first left."""
    named = {
        path.relative_to(ROOT).as_posix()
        for folder in ("roles", "playbooks")
        for path in (ROOT / folder).rglob("*.yml")
        if "__porelo_host_bounded" in path.read_text()
    }
    guards = {f"roles/{role}/{files[0]}" for role, files in ACCOUNTS.items()}
    assert named == guards | {"roles/forge/tasks/settings.yml", "playbooks/up.yml", "playbooks/vars/limits.yml"}


def test_the_set_up_of_a_local_installation_takes_the_shared_bounds_with_it():
    """Harm: a server given back holds its next owner's logins to Porelo's bounds."""
    assert at(tasks("playbooks/tasks/remove_set_up.yml"), calls("down")) >= 0
    rows = tasks("roles/base/tasks/down.yml")
    lifted = [row for row in rows if "__base_shared_units" in str(row.get("loop", ""))]
    assert len(lifted) == 2 and not [row for row in lifted if "when" in row]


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
    assert entry.KEPT.fullmatch("porelo_host_fetch_gigabytes") and "|fetch_gigabytes|" in kept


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
