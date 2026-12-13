"""up's kept settings, run by the real ansible-playbook under a test root: what the root entry starts its next action
from."""

import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).parent


def keep(tmp_path, variables):
    done = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(HERE / "plays" / "keep.yml"),
            "-e",
            json.dumps(variables | {"__porelo_host_keep_root": str(tmp_path), "__porelo_host_keep_owner": ""}),
        ],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads((tmp_path / "etc/porelo-host/inventory.json").read_text())


# up sets a local installation's name from the machine's own and refuses it given, so it is never kept.
def test_a_local_installation_keeps_its_person_and_not_the_machines_name(tmp_path):
    kept = keep(
        tmp_path,
        {"porelo_host_installation": "local", "porelo_host_person": "alice", "porelo_host_name": "laptop"},
    )
    assert kept == {"porelo_host_installation": "local", "porelo_host_person": "alice"}


def test_a_host_keeps_its_name_and_nothing_beyond_the_named_settings(tmp_path):
    kept = keep(
        tmp_path,
        {"porelo_host_installation": "host", "porelo_host_name": "host-1", "forge_job_cpus": 2, "other_value": "x"},
    )
    assert kept == {"forge_job_cpus": 2, "porelo_host_installation": "host", "porelo_host_name": "host-1"}
