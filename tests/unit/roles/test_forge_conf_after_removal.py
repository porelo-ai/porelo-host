"""What /etc/porelo-host/forge.conf holds once the forge is gone, run by the real ansible-playbook under a test root."""

import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[3]
FORGE = "host=alpha\nname=alpha.localhost\nport=3000\ngit_port=3001\naccount=porelo-forge\nadapter=forgejo\npeople=3\n"


def conf(tmp_path, text, stays=None):
    """The file after the forge's step on a machine that held text, or none; None when it is gone."""
    path = tmp_path / "etc/porelo-host/forge.conf"
    path.parent.mkdir(parents=True)
    if text is not None:
        path.write_text(text)
    play = tmp_path / "play.yml"
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "name": "Take forge.conf's forge out",
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "vars_files": [str(ROOT / "roles/forge/defaults/main.yml")],
                    "tasks": [
                        {
                            "name": "Run the step",
                            "ansible.builtin.include_tasks": str(ROOT / "roles/forge/tasks/down_conf.yml"),
                        }
                    ],
                }
            ]
        )
    )
    given = {
        "__base_feature_root": str(tmp_path),
        "__forge_conf_owner": os.getuid(),
        "__forge_conf_group": os.getgid(),
    }
    if stays is not None:
        given["forge_host_stays"] = stays
    done = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(play), "-e", json.dumps(given)],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return path.read_text() if path.exists() else None


def test_a_host_that_goes_on_keeps_its_name_and_its_number_of_people_alone(tmp_path):
    """Prevent no task starting, and a person locked in the organization keeping the access to the host."""
    assert conf(tmp_path, FORGE, stays=True) == "host=alpha\naccount=\npeople=3\n"


def test_a_host_given_back_keeps_no_settings(tmp_path):
    assert conf(tmp_path, FORGE) is None


def test_a_file_an_earlier_removal_deleted_is_not_made_with_parts_missing(tmp_path):
    """Prevent the follow reading a file that names no host."""
    assert conf(tmp_path, None, stays=True) is None


def test_only_the_removal_from_a_host_lets_the_host_go_on():
    """Prevent a local installation keeping a forge.conf without a forge, and down leaving one behind."""
    remove = yaml.safe_load((ROOT / "playbooks/remove.yml").read_text())[0]["tasks"]
    given = next(t for t in remove if t["name"] == "Take the forge out")["vars"]["forge_host_stays"]
    assert given == "{{ porelo_host_installation == 'host' }}"
    assert "forge_host_stays" not in (ROOT / "playbooks/down.yml").read_text()
    down = yaml.safe_load((ROOT / "roles/porelo/tasks/down.yml").read_text())
    names = [t["name"] for t in down]
    gone = next(i for i, t in enumerate(down) if "/etc/porelo-host/forge.conf" in str(t.get("ansible.builtin.file")))
    assert gone > names.index("down | Forget the follow's units")
    assert down[gone]["ansible.builtin.file"]["state"] == "absent"
