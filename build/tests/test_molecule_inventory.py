"""Prevent a Molecule step from passing on no host when the scenario's inventory cannot be parsed."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PLAYBOOK = "- hosts: all\n  gather_facts: false\n  tasks:\n    - ansible.builtin.debug:\n        msg: reached\n"


def run_play(tmp_path, *sources):
    """Run a one-task play on every host with the scenario's Ansible environment and the given inventory sources."""
    scenario = yaml.safe_load((ROOT / "extensions/molecule/default/molecule.yml").read_text())
    playbook = tmp_path / "play.yml"
    playbook.write_text(PLAYBOOK)
    environment = {**os.environ, **{key: str(value) for key, value in scenario["ansible"]["env"].items()}}
    words = ["ansible-playbook", "-c", "local", str(playbook)]
    for source in sources:
        words += ["-i", str(source)]
    return subprocess.run(words, env=environment, capture_output=True, text=True, check=False, cwd=tmp_path)


@pytest.fixture
def inventory(tmp_path):
    """An inventory naming one local host, as Molecule's own generated inventory does."""
    path = tmp_path / "molecule-inventory.yml"
    path.write_text("all:\n  hosts:\n    one:\n      ansible_connection: local\n")
    return path


def test_a_missing_inventory_stops_the_step_naming_it(tmp_path, inventory):
    """Prevent a step from playing on no host when the run's inventory.yml is gone."""
    gone = tmp_path / "target/molecule/run/inventory.yml"
    done = run_play(tmp_path, inventory, gone)
    assert done.returncode != 0, done.stdout + done.stderr
    assert str(gone) in done.stdout + done.stderr


def test_both_inventories_present_still_reach_the_host(tmp_path, inventory):
    """Prevent the stricter parsing from failing a normal run."""
    second = tmp_path / "inventory.yml"
    second.write_text("all:\n  hosts:\n    two:\n      ansible_connection: local\n")
    done = run_play(tmp_path, inventory, second)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count("reached") == 2, done.stdout
