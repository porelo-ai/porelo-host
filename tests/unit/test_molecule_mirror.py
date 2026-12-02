"""Keep the Molecule VM's first apt call on the shared mirror lists and the shared rule, never on the image's own."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONVERGE = ROOT / "extensions/molecule/default/converge.yml"


def converge_tasks():
    return yaml.safe_load(CONVERGE.read_text())[0]["tasks"]


def named(tasks, name):
    found = [index for index, item in enumerate(tasks) if item.get("name") == name]
    assert len(found) == 1, name
    return found[0]


def test_the_vm_takes_the_shared_mirror_lists_before_its_first_download():
    """Prevent ansible-core being fetched from the image's one mirror, which a runner's outage stops."""
    tasks = converge_tasks()
    scripts = named(tasks, "Copy the shared download scripts onto the VM")
    mirrors = named(tasks, "Point apt at the shared Ubuntu mirror lists")
    install = named(tasks, "Install Ubuntu's own ansible-core")
    assert scripts < mirrors < install
    copy = tasks[scripts]["ansible.builtin.copy"]
    assert copy["dest"] == "/usr/local/lib/porelo-fetch/"
    assert copy["src"] == "{{ converge_fetch }}"
    play = yaml.safe_load(CONVERGE.read_text())[0]
    assert play["vars"]["converge_fetch"].endswith("/.github/actions/porelo-fetch/")
    assert tasks[mirrors]["ansible.builtin.command"]["cmd"].endswith("porelo-packages.sh mirrors ubuntu-26.04")


def test_every_apt_call_of_the_first_install_is_tried_again_by_the_one_rule():
    """Prevent one failed index read or download ending the run, as the image's own apt would."""
    tasks = converge_tasks()
    install = tasks[named(tasks, "Install Ubuntu's own ansible-core")]
    commands = [line for line in install["ansible.builtin.shell"]["cmd"].splitlines() if "apt-get" in line]
    assert len(commands) == 2
    assert all(line.strip().startswith("pinned_retry ") for line in commands), commands
    assert install["ansible.builtin.shell"]["executable"] == "/bin/bash"
    # The rule's 15 minutes and one attempt then running must fit in the task's own limit.
    assert install["timeout"] >= 25 * 60


def test_no_mirror_chain_is_named_by_the_run_any_more():
    """Prevent a second list of mirrors beside the shared one."""
    assert "MOLECULE_MIRRORS" not in CONVERGE.read_text()
    assert "MOLECULE_MIRRORS" not in (ROOT / "build/molecule.sh").read_text()
