"""Inventory version 3's feature list, read by up before anything changes: a version 2 switch or a bad list stops."""

import json
import os
import subprocess
from pathlib import Path

import pytest

PLAY = Path(__file__).parent / "plays" / "features.yml"


def read(variables):
    environment = dict(os.environ, ANSIBLE_NOCOLOR="1")
    done = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(PLAY), "-e", json.dumps(variables)],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize(
    "features, pool",
    [([], None), (["gvisor"], None), (["matrix", "forge", "kvm", "vm-pool", "filter", "gvisor"], {"systems": []})],
)
def test_a_list_of_known_features_is_taken(features, pool):
    variables = {"porelo_host_features": features} | ({"porelo_host_vm_pool": pool} if pool is not None else {})
    code, output = read(variables)
    assert code == 0 and "feature list taken" in output, output


# An older inventory is never read as one that asks for nothing: each switch stops the run by its name.
@pytest.mark.parametrize("switch", ["porelo_host_forge", "porelo_host_kvm", "porelo_host_room"])
def test_a_version_2_switch_stops_by_its_name(switch):
    code, output = read({"porelo_host_features": ["matrix"], switch: True})
    assert code != 0 and "feature list taken" not in output, output
    assert f"{switch} belong to inventory version 2" in output, output


@pytest.mark.parametrize(
    "variables",
    [
        {},
        {"porelo_host_features": "matrix"},
        {"porelo_host_features": {"matrix": True}},
        {"porelo_host_features": ["matrix", "room"]},
        {"porelo_host_features": ["matrix", "matrix"]},
        {"porelo_host_features": ["forge", "vm-pool"], "porelo_host_vm_pool": {"systems": []}},
        {"porelo_host_features": ["forge", "kvm", "vm-pool"]},
        {"porelo_host_features": ["forge", "kvm"], "porelo_host_vm_pool": {"systems": []}},
    ],
)
def test_a_list_up_cannot_install_stops(variables):
    code, output = read(variables)
    assert code != 0 and "feature list taken" not in output, output
    assert "porelo_host_features must list each of" in output, output
