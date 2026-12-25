"""A feature's removal, run by the real ansible-playbook under a test root, with Porelo's commands stubbed."""

import json
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = Path(__file__).parents[3]
HOLDER = {
    "holder": "porelod",
    "user": "alice",
    "pid": 4242,
    "start": 1,
    "since": "2026-12-13T08:00:00Z",
    "why": "lends a forge token to one task",
}


def machine(tmp_path, feature, state="installed", lock=True, run_lock=True, also=(), lock_file=True):
    """A test root with the features' records and lock files, and /proc/locks naming this run's installation lock."""
    root = tmp_path / "root"
    (root / "etc/porelo-host/features").mkdir(parents=True)
    (root / "run/porelo-features").mkdir(parents=True)
    (root / "run/porelo-host").mkdir(parents=True)
    (root / "proc").mkdir()
    for name in (feature, *also):
        if state:
            (root / f"etc/porelo-host/features/{name}.json").write_text(
                json.dumps({"feature": name, "state": state}) + "\n"
            )
        if lock:
            (root / f"run/porelo-features/{name}.lock").touch()
    installation = root / "run/porelo-host/installation.lock"
    installation.touch()
    status = installation.stat()
    device = "%02x:%02x" % (os.major(status.st_dev), os.minor(status.st_dev))
    (root / "proc/locks").write_text(
        ("1: FLOCK  ADVISORY  WRITE 5151 %s:%d 0 EOF\n" % (device, status.st_ino) if run_lock else "")
        + "2: FLOCK  ADVISORY  READ 4242 00:19:99 0 EOF\n"
    )
    if not lock_file:
        installation.unlink()
    return root


def stubs(tmp_path, take, holders=0):
    """A porelo answering take with the given exit (or each feature's from a mapping) and holders with one holder or
    the given exit, logging every call."""
    take = take if isinstance(take, dict) else {name: take for name in ("matrix", "forge", "kvm", "vm-pool", "filter")}
    folder = tmp_path / "bin"
    folder.mkdir()
    calls = tmp_path / "calls"
    porelo = folder / "porelo"
    porelo.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"open({str(calls)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
        "if sys.argv[1:3] == ['feature', 'take']:\n"
        f"    sys.exit({take!r}[sys.argv[3]])\n"
        "if sys.argv[1:3] == ['feature', 'holders']:\n"
        f"    if {holders}:\n"
        f"        sys.exit({holders})\n"
        f"    print(json.dumps({{'version': 1, 'features': [{{'feature': sys.argv[3], 'installed': True,"
        f" 'holders': [{HOLDER!r}]}}]}}))\n"
    )
    porelo.chmod(0o755)
    return folder, calls


def remove(root, folder, feature, play="remove.yml", **given):
    environment = dict(
        os.environ,
        ANSIBLE_STDOUT_CALLBACK="porelo.host.lines",
        ANSIBLE_NOCOLOR="1",
        PATH=f"{folder}:{os.environ['PATH']}",
    )
    environment.pop("PORELO_HOST_LINES_FILE", None)
    done = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(HERE / "plays" / play),
            "-e",
            json.dumps(
                {"__porelo_host_many" if play == "remove-many.yml" else "__porelo_host_removing": feature}
                | {"__base_feature_root": str(root)}
                | given
            ),
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [json.loads(line) for line in done.stdout.splitlines()]
    for line in lines:
        del line["at"]
    return done.returncode, lines, done.stdout + done.stderr


def started(lines):
    return [line["task"] for line in lines if line.get("state") == "started"]


def test_a_held_feature_is_refused_with_its_holders_before_anything_changes(tmp_path):
    root = machine(tmp_path, "forge")
    folder, calls = stubs(tmp_path, take=75)
    code, lines, output = remove(root, folder, "forge")
    assert code != 0, output
    assert lines[-1] == {"v": 1, "state": "held", "feature": "forge", "holders": [HOLDER]}, output
    assert "feature take forge --until-pid 5151 --at-most 3600" in calls.read_text(), calls.read_text()
    assert not [task for task in started(lines) if "being taken out" in task or "Stop the forge" in task], output
    assert json.loads((root / "etc/porelo-host/features/forge.json").read_text())["state"] == "installed"


def test_a_lock_that_cannot_be_taken_is_unchecked_and_changes_nothing(tmp_path):
    root = machine(tmp_path, "matrix")
    folder = stubs(tmp_path, take=69)[0]
    code, lines, output = remove(root, folder, "matrix")
    assert code != 0, output
    assert lines[-1]["state"] == "unchecked" and lines[-1]["feature"] == "matrix", output
    assert json.loads((root / "etc/porelo-host/features/matrix.json").read_text())["state"] == "installed"


def test_an_installed_feature_without_its_lock_file_is_unchecked(tmp_path):
    root = machine(tmp_path, "kvm", lock=False)
    folder, calls = stubs(tmp_path, take=0)
    code, lines, output = remove(root, folder, "kvm")
    assert code != 0, output
    assert lines[-1]["state"] == "unchecked" and "lock file is missing" in lines[-1]["msg"], output
    assert not calls.exists()


def test_a_run_holding_no_installation_lock_is_unchecked(tmp_path):
    root = machine(tmp_path, "vm-pool", run_lock=False)
    folder, calls = stubs(tmp_path, take=0)
    code, lines, output = remove(root, folder, "vm-pool")
    assert code != 0, output
    assert lines[-1]["state"] == "unchecked" and "installation lock" in lines[-1]["msg"], output
    assert not calls.exists()


def test_an_absent_feature_is_left_alone(tmp_path):
    root = machine(tmp_path, "forge", state=None, lock=False)
    folder, calls = stubs(tmp_path, take=0)
    code, lines, output = remove(root, folder, "forge")
    assert code == 0, output
    assert not calls.exists()


@pytest.mark.parametrize(
    "features",
    [["printer"], ["filter"], ["gvisor"], ["forge", "forge"], [], "forge"],
    ids=["unknown", "filter", "gvisor", "twice", "empty", "string"],
)
def test_the_remove_playbook_refuses_a_feature_list_it_cannot_mean_before_any_feature(features):
    done = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(ROOT / "playbooks" / "remove.yml"),
            "-e",
            json.dumps({"porelo_host_features": features, "porelo_host_installation": "host"}),
        ],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode != 0 and "porelo_host_features must list" in done.stdout + done.stderr
    assert "Take the lock of each named feature" not in done.stdout + done.stderr


def test_a_run_whose_installation_lock_file_is_gone_is_unchecked(tmp_path):
    root = machine(tmp_path, "forge", lock_file=False)
    folder, calls = stubs(tmp_path, take=0)
    code, lines, output = remove(root, folder, "forge")
    assert code != 0, output
    assert lines[-1]["state"] == "unchecked" and "installation lock" in lines[-1]["msg"], output
    assert not calls.exists()


# Held, but nobody can say by whom: never a held line naming nobody, never a plain failure.
def test_a_held_feature_whose_holders_cannot_be_read_is_unchecked(tmp_path):
    root = machine(tmp_path, "forge")
    folder = stubs(tmp_path, take=75, holders=69)[0]
    code, lines, output = remove(root, folder, "forge")
    assert code != 0, output
    assert lines[-1]["state"] == "unchecked" and "holders could not be read" in lines[-1]["msg"], output
    assert json.loads((root / "etc/porelo-host/features/forge.json").read_text())["state"] == "installed"


@pytest.mark.parametrize(
    "record", [{"feature": "kvm", "state": "bogus"}, {"feature": "kvm", "state": "installed", "x": 1}]
)
def test_a_record_this_collection_did_not_write_is_unchecked(tmp_path, record):
    root = machine(tmp_path, "kvm")
    (root / "etc/porelo-host/features/kvm.json").write_text(json.dumps(record) + "\n")
    folder, calls = stubs(tmp_path, take=0)
    code, lines, output = remove(root, folder, "kvm")
    assert code != 0, output
    assert lines[-1]["state"] == "unchecked" and "not one of installing" in lines[-1]["msg"], output
    assert not calls.exists()


# Every lock first: a held matrix stops the run before the free forge before it is touched.
def test_several_features_are_all_locked_before_any_is_taken_out(tmp_path):
    root = machine(tmp_path, "forge", also=("matrix",))
    folder, calls = stubs(tmp_path, take={"forge": 0, "matrix": 75})
    code, lines, output = remove(root, folder, ["forge", "matrix"], play="remove-many.yml")
    assert code != 0, output
    assert lines[-1] == {"v": 1, "state": "held", "feature": "matrix", "holders": [HOLDER]}, output
    assert calls.read_text().splitlines()[:2] == [
        "feature take forge --until-pid 5151 --at-most 3600",
        "feature take matrix --until-pid 5151 --at-most 3600",
    ], calls.read_text()
    assert not [
        line for line in lines if "Run the removal" in line.get("task", "") and line["state"] in ("ok", "changed")
    ], output
    assert not [task for task in started(lines) if "being taken out" in task], output
    assert json.loads((root / "etc/porelo-host/features/forge.json").read_text())["state"] == "installed"


def test_the_forge_stays_while_a_projects_work_is_not_at_its_central_forge(tmp_path):
    """Prevent commits that exist on this host alone from going with its forge."""
    root = machine(tmp_path, "forge")
    (root / "etc/porelo-host/projects").mkdir()
    folder, unused_calls = stubs(tmp_path, take=0)
    program = tmp_path / "porelo-host"
    program.write_text('#!/bin/sh\necho "$*: alpha/app ahead by 1 commit(s)" >&2\nexit 65\n')
    program.chmod(0o755)
    code, lines, output = remove(root, folder, "forge", __porelo_host_program=str(program))
    assert code != 0 and "project give-back-check: alpha/app ahead by 1 commit(s)" in output, output
    assert json.loads((root / "etc/porelo-host/features/forge.json").read_text())["state"] == "installed"
    assert not any("porelo.host.forge" in task for task in started(lines)), f"nothing of it may go: {started(lines)}"
