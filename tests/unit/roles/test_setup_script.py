"""up runs exactly one setup script of Porelo's as root: the installed package's own, or the pinned one it carries."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

PROGRAM = Path(__file__).parents[3] / "roles/porelo/files/porelo-host-setup"
FLOOR = "0.5.2~snapshot.10"
PACKAGED = "usr/share/porelo/setup/porelo-setup.sh"
# Says which file it was, with which arguments and apt settings it ran, and what apt said on standard error.
SCRIPT = """#!/bin/sh
printf '%s %s\\n' {name} "$*" >> "{root}/ran"
cat "$APT_CONFIG" >> "{root}/apt.conf"
echo 'echo marker of apt' >&2
printf '%s\\n' '{answer}'
exit {code}
"""
# dpkg's order for the versions Porelo publishes; the tools' image has no dpkg of its own.
DPKG = """#!/usr/bin/python3 -I
import sys
def order(version):
    release, _unused, snapshot = version.partition('~snapshot.')
    return [int(number) for number in release.split('.')], int(snapshot) if snapshot else float('inf')
option, left, relation, right = sys.argv[1:]
assert (option, relation) == ('--compare-versions', 'ge')
raise SystemExit(0 if order(left) >= order(right) else 1)
"""
ANSWER = '{"v":1,"changed":true,"parts":["key","source"]}'


def script(root, path, name, answer=ANSWER, code=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(SCRIPT.format(root=root, name=name, answer=answer, code=code))
    path.chmod(0o755)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "machine"
    (root / "usr/bin").mkdir(parents=True)
    installed(root, None)
    script(root, root / PACKAGED, "packaged")
    (root / "usr/bin/dpkg").write_text(DPKG)
    for path in [root, *root.rglob("*")]:
        path.chmod(0o755)
    return root


def installed(root, version):
    """What dpkg-query answers for porelo; None where it knows no such package."""
    answer = f"print('installed {version}', end='')" if version else "raise SystemExit(1)"
    (root / "usr/bin/dpkg-query").write_text(f"#!/usr/bin/python3 -I\n{answer}\n")
    (root / "usr/bin/dpkg-query").chmod(0o755)


def run(root, *args, carried=None, sha256=None):
    carried = carried or root.parent / "carried.sh"
    if sha256 is None and carried.exists():
        sha256 = hashlib.sha256(carried.read_bytes()).hexdigest()
    call = ["--root", str(root), "--floor", FLOOR, "--carried", str(carried), "--sha256", sha256 or "0" * 64, *args]
    return subprocess.run(
        ["python3", "-I", str(PROGRAM), *call], capture_output=True, text=True, check=False, timeout=20
    )


def ran(root):
    return (root / "ran").read_text().splitlines() if (root / "ran").exists() else []


ARGS = ("--", "--without", "porelo", "--json")


@pytest.mark.parametrize("version", [None, "0.5.2~snapshot.9", "0.5.1"])
def test_the_carried_script_runs_where_porelo_is_missing_or_too_old(root, version):
    installed(root, version)
    script(root, root.parent / "carried.sh", "carried")
    done = run(root, *ARGS)
    assert done.returncode == 0, done.stderr
    assert ran(root) == ["carried --without porelo --json"]
    assert json.loads(done.stdout) == json.loads(ANSWER) and "marker of apt" in done.stderr


@pytest.mark.parametrize("version", [FLOOR, "0.5.2", "0.6.0~snapshot.1"])
def test_the_packaged_script_runs_from_the_first_porelo_that_follows_the_contract(root, version):
    installed(root, version)
    # A collection built without the script needs none here.
    done = run(root, *ARGS)
    assert (done.returncode, ran(root)) == (0, ["packaged --without porelo --json"]), done.stderr


# The digest is what makes the carried file Porelo's; it is checked on the copy that then runs.
def test_a_carried_script_of_another_digest_is_refused_before_it_runs(root):
    script(root, root.parent / "carried.sh", "carried")
    for args in (("--check",), ARGS):
        done = run(root, *args, sha256="0" * 64)
        assert done.returncode == 5 and "SHA-256" in done.stderr and done.stdout == ""
    assert ran(root) == []


def test_a_collection_without_the_script_is_refused_before_anything_runs(root):
    done = run(root, "--check")
    assert done.returncode == 5 and "carries no" in done.stderr


# Root would run what another account wrote.
@pytest.mark.parametrize("writable", [PACKAGED, "usr/share/porelo", "usr"])
def test_a_packaged_script_somebody_else_can_write_is_refused(root, writable):
    installed(root, FLOOR)
    (root / writable).chmod(0o777)
    for args in (("--check",), ARGS):
        done = run(root, *args)
        assert done.returncode == 5 and "not to be trusted" in done.stderr
    assert ran(root) == []


def test_the_check_names_the_script_and_runs_nothing(root):
    installed(root, FLOOR)
    done = run(root, "--check")
    assert done.returncode == 0 and ran(root) == [], done.stderr


# up reads from the answer whether anything changed: a wrong form must not read as "nothing".
@pytest.mark.parametrize(
    "answer",
    [
        "",
        "echo marker",
        '{"v":2,"changed":false,"parts":[]}',
        '{"changed":false,"parts":[]}',
        '{"v":1,"changed":"no","parts":[]}',
        '{"v":1,"changed":true,"parts":[]}',
        '{"v":1,"changed":false,"parts":["key"]}',
        '{"v":true,"changed":false,"parts":[]}',
        '{"v":1,"changed":false,"parts":[1]}',
        "[]",
    ],
)
def test_an_answer_of_another_form_after_a_run_that_succeeded_is_refused(root, answer):
    installed(root, FLOOR)
    script(root, root / PACKAGED, "packaged", answer)
    done = run(root, *ARGS)
    assert done.returncode == 70 and "answer" in done.stderr and done.stdout == ""


@pytest.mark.parametrize("code", [2, 3, 4, 5, 6, 75, 100])
def test_the_script_s_own_exit_code_and_words_reach_the_caller(root, code):
    installed(root, FLOOR)
    script(root, root / PACKAGED, "packaged", "", code)
    done = run(root, *ARGS)
    assert done.returncode == code and "marker of apt" in done.stderr


# Ubuntu's daily package run holds dpkg's lock for minutes, and one silent source must not leave an old index.
def test_apt_waits_for_its_lock_and_fails_on_any_source(root):
    installed(root, FLOOR)
    assert run(root, "--lock-seconds", "450", *ARGS).returncode == 0
    assert (root / "apt.conf").read_text() == 'DPkg::Lock::Timeout "450";\nAPT::Update::Error-Mode "any";\n'
