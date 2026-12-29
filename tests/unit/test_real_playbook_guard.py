import os
import subprocess
import sys
from pathlib import Path

import conftest
import pytest
from conftest import starts_the_real_playbook, why_not_here


@pytest.mark.parametrize(
    "command",
    [
        ["ansible-playbook", "-c", "local", "porelo.host.down"],
        ["/usr/bin/ansible-playbook", "porelo.host.up", "--check"],
        ["ansible-playbook", "/work/porelo-host/playbooks/remove.yml"],
        ["env", "ansible-playbook", "porelo.host.take_off"],
        "ansible-playbook -c local porelo.host.down",
    ],
)
def test_a_real_playbook_is_known(command):
    assert starts_the_real_playbook(command)


@pytest.mark.parametrize(
    "command",
    [
        ["ansible-playbook", "/tmp/test-1/play.yml"],
        ["ansible-playbook", "/tmp/test-1/down.yml"],
        ["/tmp/test-1/usr/bin/ansible-playbook", "porelo.host.up"],
        ["cat", "playbooks/down.yml"],
        ["ansible-playbook", "porelo.host.measure"],
    ],
)
def test_a_play_of_a_tests_own_is_not(command):
    assert not starts_the_real_playbook(command)


def test_it_may_start_in_a_container_without_an_installation_alone(tmp_path):
    container, installed = tmp_path / "containerenv", tmp_path / "porelo-host"
    assert why_not_here(container, installed) == "this is no container"
    container.touch()
    assert why_not_here(container, installed) is None
    installed.mkdir()
    assert why_not_here(container, installed) == f"{installed} stands here"


def test_a_run_ends_before_the_call(tmp_path):
    """A run of its own with a stand-in for ansible-playbook, which would leave a mark, and no container to be in."""
    guard = tmp_path / "conftest.py"
    text = Path(conftest.__file__).read_text(encoding="utf-8")
    guard.write_text(text.replace("/run/.containerenv", str(tmp_path / "none")))
    program = tmp_path / "ansible-playbook"
    program.write_text(f"#!/bin/sh\ntouch {tmp_path}/started\n")
    program.chmod(0o755)
    (tmp_path / "test_it.py").write_text(
        "import subprocess\ndef test_it():\n    subprocess.run(['ansible-playbook', 'porelo.host.down'])\n"
    )
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", str(tmp_path / "test_it.py")],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}"),
        check=False,
    )
    assert done.returncode == 3 and "REFUSED: a test starts the real playbook" in done.stdout + done.stderr
    assert not (tmp_path / "started").exists()
