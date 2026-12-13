"""Prevent up proceeding with a homeserver that exits after systemd starts it."""

import getpass
import json
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
UNIT = "porelo-matrix-homeserver.service"


def play(tmp_path, states):
    """Run only the real health check, with systemctl answering the given states."""
    answers = tmp_path / "states"
    answers.write_text("\n".join(states) + "\n")
    calls = tmp_path / "calls"
    stub = tmp_path / "systemctl"
    stub.write_text(
        "#!/usr/bin/env python3\n"
        "import os, pathlib, sys\n"
        f'assert sys.argv[1:] == ["--user", "is-active", "{UNIT}"]\n'
        'assert os.environ["XDG_RUNTIME_DIR"] == "/run/user/4242"\n'
        'assert os.environ["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/run/user/4242/bus"\n'
        f"answers = pathlib.Path({str(answers)!r})\n"
        "states = answers.read_text().splitlines()\n"
        "state = states[0]\n"
        "if len(states) > 1:\n"
        '    answers.write_text("\\n".join(states[1:]) + "\\n")\n'
        f'with pathlib.Path({str(calls)!r}).open("a") as log:\n'
        '    log.write(state + "\\n")\n'
        "print(state)\n"
        'sys.exit(0 if state == "active" else 3)\n'
    )
    stub.chmod(0o755)
    done = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(HERE / "plays/matrix_homeserver.yml"),
            "--tags",
            "matrix_homeserver_health",
            "-e",
            json.dumps(
                {
                    "ansible_become": False,
                    "matrix_account": getpass.getuser(),
                    "__matrix_uid": 4242,
                    "__porelo_host_limits": {"machines": 0.1, "polling": 0.1, "retries": 0.1},
                }
            ),
        ],
        env=dict(
            os.environ,
            PATH=f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            ANSIBLE_STDOUT_CALLBACK="porelo.host.lines",
            ANSIBLE_NOCOLOR="1",
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return done, calls.read_text().splitlines() if calls.exists() else []


@pytest.mark.parametrize("state", ["failed", "inactive"])
def test_a_homeserver_that_exits_at_start_fails_up_naming_the_unit_and_state(tmp_path, state):
    done, calls = play(tmp_path, [state])
    output = done.stdout + done.stderr
    assert done.returncode != 0, output
    assert UNIT in output and f"last state: {state}" in output, output
    assert calls and all(answer == state for answer in calls), output


def test_a_homeserver_that_stays_active_passes(tmp_path):
    done, calls = play(tmp_path, ["active"])
    assert done.returncode == 0, done.stdout + done.stderr
    assert calls == ["active", "active"], "the running unit must be checked again after settling"


def test_a_homeserver_that_is_still_starting_is_retried_before_confirmation(tmp_path):
    done, calls = play(tmp_path, ["activating", "active", "active"])
    assert done.returncode == 0, done.stdout + done.stderr
    assert calls == ["activating", "active", "active"], "startup needs a retry and a later active confirmation"


def test_a_homeserver_that_exits_after_the_first_active_check_fails_up(tmp_path):
    done, calls = play(tmp_path, ["active", "inactive"])
    output = done.stdout + done.stderr
    assert done.returncode != 0, output
    assert UNIT in output and "last state: inactive" in output, output
    assert calls == ["active", "inactive"], output
