"""Guard which adapter a host installs for its organization's central forge, and when up refuses to go on.

The role's real tasks run through ansible-playbook with stand-ins for dpkg-query and dpkg first on the path, and a
message in apt's place; nothing of this machine is changed.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
TASKS = ROOT / "roles/porelo/tasks"
FLOOR = yaml.safe_load((ROOT / "roles/porelo/vars/main.yml").read_text())["__porelo_host_floor"]
OLDER = "0.5.1~snapshot.1"


def settings(adapter=None):
    given = {"repository": "git@central.example:acme/organization.git"}
    if adapter is not None:
        given["forge_adapter"] = adapter
    return yaml.safe_dump({"adapter": "git", "settings": given})


def played(tmp_path, text, porelo=FLOOR, host=FLOOR, version=""):
    """Plays the settings' reading and the organization's tasks up to its first file, and says what was asked of apt."""
    binaries = tmp_path / "bin"
    binaries.mkdir()
    query = binaries / "dpkg-query"
    query.write_text(f"#!/bin/sh\nprintf 'porelo {porelo}\\nporelo-host {host}\\n'\n")
    query.chmod(0o755)
    # The tools image has no dpkg: only the floor itself is new enough here.
    dpkg = binaries / "dpkg"
    dpkg.write_text(
        "#!/bin/sh\n"
        f"[ \"$1 $3 $4\" = '--compare-versions ge {FLOOR}' ] || exit 2\n"
        f"case $2 in '{FLOOR}') exit 0 ;; '{OLDER}') exit 1 ;; *) exit 2 ;; esac\n"
    )
    dpkg.chmod(0o755)
    reading = yaml.safe_load((TASKS / "organization_settings.yml").read_text())
    organization = yaml.safe_load((TASKS / "organization.yml").read_text())
    first_file = next(i for i, task in enumerate(organization) if "Inspect credential directories" in task["name"])
    # The machine file's owner and mode are the real root's; its content is given instead of read.
    kept = [task for task in reading if "machine_stat" not in str(task) and "slurp" not in str(task)]
    tasks = kept + organization[1:first_file]
    for task in tasks:
        if "forge_adapter.yml" in str(task.get("ansible.builtin.include_tasks")):
            del task["ansible.builtin.include_tasks"]
            task["ansible.builtin.debug"] = {"msg": "apt: porelo-adapter-{{ porelo_forge_adapter }}"}
    tasks.append(
        {"name": "Newest", "ansible.builtin.debug": {"msg": "newest: {{ __porelo_newest_programs | to_json }}"}}
    )
    tasks.append({"name": "Written", "ansible.builtin.debug": {"msg": "organization.yml is written"}})
    play = tmp_path / "play.yml"
    files = ["roles/porelo/defaults/main.yml", "roles/porelo/vars/main.yml", "playbooks/vars/forge.yml"]
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "name": "Central",
                    "hosts": "localhost",
                    "gather_facts": False,
                    "vars_files": [str(ROOT / name) for name in files],
                    "tasks": tasks,
                }
            ]
        )
    )
    variables = {
        "porelo_host_installation": "host",
        "porelo_host_features": ["forge"],
        "porelo_distribution": "snapshots",
        "porelo_version": version,
        "__porelo_organization": {"settings": text, "known_hosts": "central.example key", "pin": "admin key"},
    }
    done = subprocess.run(
        ["ansible-playbook", "-c", "local", "-i", "localhost,", str(play), "-e", json.dumps(variables)],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1", PATH=f"{binaries}{os.pathsep}{os.environ['PATH']}"),
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, " ".join((done.stdout + done.stderr).replace('\\"', '"').split())


def test_the_adapter_the_settings_name_is_installed_and_raised_beside_the_hosts_own(tmp_path):
    """Prevent a host that follows nothing, and a token sent in another forge's form."""
    code, output = played(tmp_path, settings("github"))
    assert code == 0, output
    assert "apt: porelo-adapter-github" in output and "organization.yml is written" in output, output
    assert '"porelo-adapter-forgejo", "porelo-adapter-github"]' in output, output


def test_one_adapter_for_both_forges_is_asked_for_once(tmp_path):
    code, output = played(tmp_path, settings("forgejo"))
    assert code == 0 and output.count('"porelo-adapter-forgejo"') == 1, output


def test_a_named_porelo_raises_no_adapter(tmp_path):
    """Prevent an adapter newer than the named porelo, which that porelo refuses."""
    code, output = played(tmp_path, settings("github"), version=FLOOR)
    assert code == 0 and "apt: porelo-adapter-github" in output, output
    assert '"porelo-adapter-' not in output.split("newest: ")[1], output


@pytest.mark.parametrize("name", ["github=1.0", "../x", "-o", "", "github\n", "GitHub", 7, None, ["github"]])
def test_a_name_that_is_no_adapters_stops_before_apt_and_before_any_file(tmp_path, name):
    """Prevent root installing a package, or taking an option, that the settings' author chose."""
    text = yaml.safe_dump(
        {"adapter": "git", "settings": {"repository": "git@central.example:a/o.git", "forge_adapter": name}}
    )
    code, output = played(tmp_path, text)
    assert code != 0 and "settings.forge_adapter" in output, output
    assert "apt: " not in output and "organization.yml is written" not in output, output


@pytest.mark.parametrize("old", ["porelo", "porelo-host"])
def test_a_porelo_too_old_to_read_the_name_stops_before_any_file(tmp_path, old):
    """Prevent a host that no longer follows its organization, so a removed person keeps their access."""
    code, output = played(tmp_path, settings("github"), **{"porelo" if old == "porelo" else "host": OLDER})
    assert code != 0, output
    assert f"needs {old} {FLOOR} or newer; installed is {OLDER}" in output, output
    assert "apt: " not in output and "organization.yml is written" not in output, output


@pytest.mark.parametrize("text", [settings(), "organization: {address: x}\n", "adapter: git\nsettings:\n"])
def test_settings_without_the_name_give_a_note_and_go_on_with_an_older_porelo(tmp_path, text):
    """Prevent a host whose refresh fails later with nobody told why."""
    code, output = played(tmp_path, text, porelo=OLDER, host=OLDER)
    assert code == 0 and "organization.yml is written" in output, output
    assert "so none was installed for it" in output and "apt: " not in output, output


def test_the_adapter_is_there_before_the_organization_is_followed():
    """Prevent a first follow that finds no adapter for the central forge."""
    tasks = [task["name"] for task in yaml.safe_load((TASKS / "organization.yml").read_text())]
    install = next(i for i, name in enumerate(tasks) if "Install the central forge's adapter" in name)
    assert install < next(i for i, name in enumerate(tasks) if "Enable the follow" in name)
    wanted = yaml.safe_load((TASKS / "install.yml").read_text())
    names = [task["name"] for task in wanted]
    read = next(i for i, name in enumerate(names) if "Read the organization's settings" in name)
    assert read < next(i for i, name in enumerate(names) if "Install the newest Porelo" in name)
