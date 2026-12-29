"""Keeps the tests from starting this collection's real up, down, remove or taking off on a machine somebody uses."""

import os
import re
import subprocess
import tempfile
from pathlib import Path

import pytest

REAL = re.compile(r"(^|/|\.)(up|down|remove|take_off)(\.yml)?$")
CONTAINER = Path("/run/.containerenv")
INSTALLED = Path("/etc/porelo-host")


def starts_the_real_playbook(command):
    """Whether a command hands ansible-playbook a playbook of this collection that changes the machine it runs on."""
    if isinstance(command, (str, bytes, os.PathLike)):
        words = os.fsdecode(command).split()
    else:
        words = [os.fsdecode(word) for word in command]
    # A stand-in of a test's own lies by its whole path under the temporary folder.
    if not any(
        Path(word).name == "ansible-playbook" and not Path(word).is_relative_to(tempfile.gettempdir()) for word in words
    ):
        return False
    return any(
        REAL.search(word) and (word.startswith("porelo.host.") or Path(word).parent.name == "playbooks")
        for word in words
    )


def why_not_here(container=CONTAINER, installed=INSTALLED):
    """Why a real playbook must not start here; None where it may."""
    if not container.exists():
        return "this is no container"
    if os.path.lexists(installed):
        return f"{installed} stands here"
    return None


@pytest.fixture(autouse=True, scope="session")
def real_playbooks_only_in_the_tools_container():
    """Ends the whole run before the first such call, so that no later test tries it again."""
    begin = subprocess.Popen.__init__

    def guarded(self, args, *rest, **named):
        if starts_the_real_playbook(args) and (reason := why_not_here()):
            pytest.exit(
                f"REFUSED: a test starts the real playbook, and {reason}: run it with build/tools.sh pytest",
                returncode=3,
            )
        begin(self, args, *rest, **named)

    subprocess.Popen.__init__ = guarded
    yield
    subprocess.Popen.__init__ = begin
