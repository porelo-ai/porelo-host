"""Inventory version 3's installation, and what a local one leaves out, read by the real ansible-playbook."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
PLAYS = Path(__file__).parent / "plays"
# A time factor the limits check refuses: should a check under test let a run through, it stops right after, before
# the machine check or any role.
STOP_AFTER = {"porelo_host_limits_services": 0}


def run(play, variables, *extra, path=None, callback=None):
    environment = dict(os.environ, ANSIBLE_NOCOLOR="1")
    if path is not None:
        environment["PATH"] = f"{path}{os.pathsep}{os.environ['PATH']}"
    if callback is not None:
        environment["ANSIBLE_STDOUT_CALLBACK"] = callback
    done = subprocess.run(
        ["ansible-playbook", "-c", "local", "-i", "localhost,", str(play), "-e", json.dumps(variables), *extra],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize("installation", [None, "laptop", True, ""])
@pytest.mark.parametrize("playbook", ["up", "down"])
def test_an_installation_neither_local_nor_host_stops_before_anything(playbook, installation):
    """Prevent a run guessing which machine it is on: the installation is named, never detected."""
    variables = {"porelo_host_inventory_version": 3, "porelo_host_name": "alpha", **STOP_AFTER}
    if installation is not None:
        variables["porelo_host_installation"] = installation
    code, output = run(ROOT / f"playbooks/{playbook}.yml", variables, "--check")
    assert code != 0 and "porelo_host_installation must be local or host" in output, output
    assert "porelo_host_limits_services" not in output, output


@pytest.mark.parametrize("version", [2, "3", True])
def test_an_inventory_of_another_version_stops(version):
    code, output = run(
        ROOT / "playbooks/up.yml",
        {"porelo_host_inventory_version": version, "porelo_host_installation": "host", "porelo_host_name": "alpha"},
        "--check",
    )
    assert code != 0 and "porelo_host_inventory_version must be 3" in output, output


@pytest.mark.parametrize(
    "given",
    [
        {},
        {"porelo_host_person": ""},
        {"porelo_host_person": "root"},
        {"porelo_host_person": "no-such-porelo-person"},
        {"porelo_host_person": "../alice"},
        {"porelo_host_person": 1000},
    ],
)
@pytest.mark.parametrize("playbook", ["up", "down"])
def test_a_local_installation_without_a_valid_person_stops_before_anything(playbook, given):
    """Prevent a local installation putting a system account, or nobody, into the gate's group."""
    variables = {"porelo_host_inventory_version": 3, "porelo_host_installation": "local", **STOP_AFTER, **given}
    code, output = run(ROOT / f"playbooks/{playbook}.yml", variables, "--check")
    assert code != 0 and "porelo_host_person" in output, output
    assert "porelo_host_limits_services" not in output, output


def stubs(tmp_path, name):
    """A getent that knows alice (uid 1000) and sys (uid 999), and a hostname that prints the given name."""
    getent = tmp_path / "getent"
    getent.write_text(
        "#!/bin/sh\n"
        'case "$1 $2" in\n'
        "'passwd alice') echo 'alice:x:1000:1000::/home/alice:/bin/bash' ;;\n"
        "'passwd sys') echo 'sys:x:999:999::/:/usr/sbin/nologin' ;;\n"
        "*) exit 2 ;;\n"
        "esac\n"
    )
    hostname = tmp_path / "hostname"
    hostname.write_text(f"#!/bin/sh\nprintf '%s\\n' '{name}'\n")
    for stub in (getent, hostname):
        stub.chmod(0o755)
    return tmp_path


@pytest.mark.parametrize(
    "name,label",
    [
        ("laptop", "laptop"),
        ("My_Laptop.Example", "my-laptop-example"),
        ("-WSL-", "wsl"),
        ("a" * 70, "a" * 63),
        ("a" * 62 + ".b", "a" * 62),
    ],
)
def test_a_local_installation_makes_the_machines_own_name_one_label_and_never_sets_it(tmp_path, name, label):
    variables = {"porelo_host_installation": "local", "porelo_host_person": "alice"}
    code, output = run(PLAYS / "installation.yml", variables, path=stubs(tmp_path, name))
    assert code == 0, output
    assert f"name={label} uid=1000" in output, output


def test_a_machine_name_without_a_usable_character_stops(tmp_path):
    variables = {"porelo_host_installation": "local", "porelo_host_person": "alice"}
    code, output = run(PLAYS / "installation.yml", variables, path=stubs(tmp_path, "___"))
    assert code != 0 and "makes no DNS label" in output, output


def test_a_person_below_uid_1000_stops(tmp_path):
    variables = {"porelo_host_installation": "local", "porelo_host_person": "sys"}
    code, output = run(PLAYS / "installation.yml", variables, path=stubs(tmp_path, "laptop"))
    assert code != 0 and "uid 1000 or more" in output, output


@pytest.mark.parametrize(
    "variables",
    [
        {"porelo_host_installation": "local", "porelo_host_person": "alice", "porelo_host_name": "alpha"},
        {"porelo_host_installation": "host", "porelo_host_name": "alpha", "porelo_host_person": "alice"},
        {"porelo_host_installation": "host"},
        {"porelo_host_installation": "host", "porelo_host_name": "Alpha"},
    ],
)
def test_a_name_or_person_given_to_the_wrong_installation_stops(tmp_path, variables):
    """Prevent a host name a local installation would silently replace, or a person a host would never read."""
    code, output = run(PLAYS / "installation.yml", variables, path=stubs(tmp_path, "laptop"))
    assert code != 0, output


# What a local installation leaves out: each task below keeps its real condition, and a harmless marker stands in
# for its action, so this reads the conditions Ansible evaluates without changing this machine.
HOST_ONLY = {
    "roles/base/tasks/main.yml": ["Restrict SSH", "Leave only SSH"],
    "roles/matrix/tasks/names.yml": ["Keep cloud-init", "Name the host", "Resolve the host's own name"],
    "roles/porelo/tasks/person.yml": [
        "Release the unattended starts",
        "Configure the organization",
        "Write or take away the host's test mode",
        "Allow people their own commands",
        "Restore private runtime directories",
        "Install the daily task token sweep",
        "Enable the daily task token sweep",
    ],
    "roles/porelo/tasks/install.yml": [
        "Read the organization's settings",
        "Read which agents the repository publishes",
        "Name the published agents",
        "Refuse a repository that publishes no agent",
        "Install every published agent",
        "Install the adapter of the machine's own forge",
    ],
    "playbooks/up.yml": ["Write and print what the host's card needs"],
}
WITH_A_LOCAL_FORGE = {"Allow people their own commands", "Install the adapter of the machine's own forge"}


def probes(tmp_path):
    tasks = []
    for source, prefixes in HOST_ONLY.items():
        loaded = yaml.safe_load((ROOT / source).read_text())
        shared = loaded[-1].get("vars", {}) if source.startswith("playbooks/") else {}
        found = [task for play in loaded for task in play["tasks"]] if source.startswith("playbooks/") else loaded
        for prefix in prefixes:
            (task,) = [task for task in found if prefix in task.get("name", "")]
            assert "when" in task, f"{source}: {task['name']} runs on every installation"
            tasks.append(
                {
                    "name": prefix,
                    "ansible.builtin.debug": {"msg": f"ran: {prefix}"},
                    "when": task["when"],
                    "vars": shared,
                }
            )
    play = tmp_path / "probes.yml"
    play.write_text(yaml.safe_dump([{"name": "Probes", "hosts": "localhost", "gather_facts": False, "tasks": tasks}]))
    return play


@pytest.mark.parametrize("features,runs", [([], set()), (["matrix", "forge"], WITH_A_LOCAL_FORGE)])
def test_a_local_installation_runs_no_ssh_firewall_rename_organization_agent_or_host_card_task(
    tmp_path, features, runs
):
    """Prevent a person's own machine getting a host's SSH policy, firewall, name, admission, agents or card."""
    variables = {"porelo_host_installation": "local", "porelo_host_features": features}
    code, output = run(probes(tmp_path), variables)
    assert code == 0, output
    ran = {prefix for prefixes in HOST_ONLY.values() for prefix in prefixes if f"ran: {prefix}" in output}
    assert ran == runs, output


def test_a_host_still_runs_every_one_of_them(tmp_path):
    variables = {"porelo_host_installation": "host", "porelo_host_features": ["forge"]}
    code, output = run(probes(tmp_path), variables)
    assert code == 0, output
    every = {prefix for prefixes in HOST_ONLY.values() for prefix in prefixes}
    assert {prefix for prefix in every if f"ran: {prefix}" in output} == every, output


@pytest.mark.parametrize("installation,ssh", [("local", False), ("host", True)])
def test_a_local_installation_installs_no_ssh_server(tmp_path, installation, ssh):
    play = tmp_path / "packages.yml"
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "name": "Packages",
                    "hosts": "localhost",
                    "gather_facts": False,
                    "vars_files": [
                        str(ROOT / "roles/base/defaults/main.yml"),
                        str(ROOT / "roles/base/vars/main.yml"),
                    ],
                    "tasks": [
                        {"name": "Say", "ansible.builtin.debug": {"msg": "{{ __base_install_packages | to_json }}"}}
                    ],
                }
            ]
        )
    )
    code, output = run(play, {"porelo_host_installation": installation})
    assert code == 0, output
    assert ("openssh-server" in output) is ssh and "nftables" in output, output


def plan(installation):
    """up's plan line, which the lines callback prints before any task; the tag runs no task."""
    variables = {"porelo_host_inventory_version": 3, "porelo_host_installation": installation}
    code, output = run(
        ROOT / "playbooks/up.yml", variables, "--tags", "porelo_host_plan_only", callback="porelo.host.lines"
    )
    assert code == 0, output
    return next(json.loads(line) for line in output.splitlines() if line.startswith("{") and '"plan"' in line)


def test_the_local_plan_names_the_group_step_and_no_host_card():
    """Prevent the person's window promising a host card, or leaving the group step's next login unsaid."""
    steps = {step["task"]: step for step in plan("local")["steps"]}
    assert "Write and print what the host's card needs of the host" not in steps, steps
    group = steps["Put the person into the group porelo-people"]
    assert "next login" in group["text"] and group["seconds"] == 2


def test_the_host_plan_names_the_host_card_and_no_group_step():
    steps = {step["task"] for step in plan("host")["steps"]}
    assert "Write and print what the host's card needs of the host" in steps
    assert "Put the person into the group porelo-people" not in steps


def test_every_kind_of_set_up_makes_the_folder_its_mark_goes_into():
    """Prevent up from failing on a server without an organization that no root entry prepared: a window runs the
    playbook itself, and the folder was made for an organization's server alone."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    made = [task for task in tasks if task.get("ansible.builtin.file", {}).get("path") == "/var/lib/porelo-host"]
    assert len(made) == 1 and "when" not in made[0], made
    steps = [task["name"] for task in yaml.safe_load((ROOT / "playbooks/up.yml").read_text())[0]["tasks"]]
    mark = steps.index("Record that the local installation's set-up is complete")
    assert steps.index("Install Porelo's pinned programs") < mark, steps
