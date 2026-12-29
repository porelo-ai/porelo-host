"""The record of what Porelo added: porelo-host writes the contract's one form, and reads nothing it cannot trust."""

import fcntl
import json
import subprocess
import time
from pathlib import Path

import pytest

PROGRAM = Path(__file__).parents[3] / "roles/base/files/porelo-host-added"
FOREIGN = '{"v":1,"by":"porelo-setup","kind":"subids","account":"anna","ids":"uid","from":231072,"count":65536}\n'


def run(root, *args):
    return subprocess.run(
        ["python3", "-I", str(PROGRAM), "--root", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )


@pytest.fixture
def root(tmp_path):
    (tmp_path / "var/lib/porelo").mkdir(parents=True)
    for path in (tmp_path, tmp_path / "var", tmp_path / "var/lib", tmp_path / "var/lib/porelo"):
        path.chmod(0o755)
    return tmp_path


def record(root):
    return root / "var/lib/porelo/added.jsonl"


def written(root, text):
    record(root).write_text(text)
    record(root).chmod(0o644)


def test_each_kind_is_written_in_the_contracts_form(root):
    assert run(root, "add", "package", "jq", "libstdc++6").stdout == "2\n"
    assert run(root, "add", "group", "porelo-people").stdout == "1\n"
    assert run(root, "add", "member", "porelo-people", "anna").stdout == "1\n"
    firewall = ("/etc/porelo-host-firewall.nft", "porelo-host-firewall.service")
    assert run(root, "add", "firewall", *firewall).stdout == "1\n"
    assert (
        run(root, "add", "ssh", "/etc/ssh/sshd_config.d/10-porelo-host.conf", "yes", "prohibit-password").stdout
        == "1\n"
    )
    assert record(root).read_text().splitlines() == [
        '{"v":1,"by":"porelo-host","kind":"package","name":"jq"}',
        '{"v":1,"by":"porelo-host","kind":"package","name":"libstdc++6"}',
        '{"v":1,"by":"porelo-host","kind":"group","name":"porelo-people"}',
        '{"v":1,"by":"porelo-host","kind":"member","group":"porelo-people","account":"anna"}',
        '{"v":1,"by":"porelo-host","kind":"firewall","path":"/etc/porelo-host-firewall.nft",'
        '"unit":"porelo-host-firewall.service"}',
        '{"v":1,"by":"porelo-host","kind":"ssh","path":"/etc/ssh/sshd_config.d/10-porelo-host.conf",'
        '"passwords":"yes","root":"prohibit-password"}',
    ]
    assert record(root).stat().st_mode & 0o777 == 0o644
    assert (record(root).parent / "added.lock").stat().st_mode & 0o777 == 0o600


def machine_with(root, packages, groups):
    """What stands on the machine: dpkg's answer for each package asked for, and the group file."""
    (root / "usr/bin").mkdir(parents=True)
    states = dict(name.split("=") for name in packages)
    (root / "usr/bin/dpkg-query").write_text(
        f"#!/usr/bin/python3 -I\nimport sys\nstates = {states!r}\nasked = sys.argv[3:]\n"
        "print(''.join(f'{states[name]}\\n' for name in asked if name in states), end='')\n"
        "raise SystemExit(0 if set(asked) <= set(states) else 1)\n"
    )
    (root / "usr/bin/dpkg-query").chmod(0o755)
    (root / "etc").mkdir()
    (root / "etc/group").write_text(groups)


# A line left by a run that broke off would make a thing somebody else adds later under its name Porelo's.
def test_forgetting_takes_out_exactly_the_own_lines_whose_thing_is_not_there(root):
    machine_with(
        root,
        ["jq=installed", "xorriso=config-files", "passt=half-configured"],
        "root:x:0:\nporelo-people:x:990:anna,ben\n",
    )
    written(root, FOREIGN + '{"v":1,"by":"porelo-setup","kind":"package","name":"gone"}\n')
    run(root, "add", "package", "jq", "xorriso", "passt", "virtinst")
    run(root, "add", "group", "porelo-people", "other")
    run(root, "add", "member", "porelo-people", "anna", "porelo-people", "carla", "other", "anna")
    run(root, "add", "firewall", "/etc/porelo-host-firewall.nft", "porelo-host-firewall.service")
    done = run(root, "forget")
    assert (done.returncode, done.stdout) == (0, "6\n"), done.stderr
    left = [json.loads(line) for line in record(root).read_text().splitlines()]
    assert [entry.get("name") or entry["account"] for entry in left] == [
        "anna",
        "gone",
        "jq",
        "passt",
        "porelo-people",
        "anna",
    ]
    assert run(root, "forget").stdout == "0\n"


# Not knowing is no "not there": the lines stay.
def test_forgetting_stops_where_dpkg_gives_no_answer(root):
    machine_with(root, [], "root:x:0:\n")
    run(root, "add", "package", "jq")
    (root / "usr/bin/dpkg-query").write_text("#!/bin/sh\nexit 2\n")
    before = record(root).read_text()
    done = run(root, "forget")
    assert done.returncode == 5 and "dpkg-query" in done.stderr and record(root).read_text() == before


# A second up would otherwise name a thing twice.
def test_a_thing_recorded_already_adds_no_line(root):
    run(root, "add", "package", "jq")
    before = record(root).read_bytes()
    assert run(root, "add", "package", "jq", "jq").stdout == "0\n"
    assert record(root).read_bytes() == before


# A line left behind would later take off a package a person installed themselves.
def test_only_the_named_own_lines_go_and_the_others_stay_as_they_are(root):
    written(root, FOREIGN + '{"v":1,"by":"porelo-setup","kind":"package","name":"jq"}\n')
    run(root, "add", "package", "jq", "xorriso")
    assert run(root, "remove", "package", "jq").stdout == "1\n"
    assert record(root).read_text() == (
        FOREIGN
        + '{"v":1,"by":"porelo-setup","kind":"package","name":"jq"}\n'
        + '{"v":1,"by":"porelo-host","kind":"package","name":"xorriso"}\n'
    )
    assert json.loads(run(root, "list").stdout) == [{"v": 1, "by": "porelo-host", "kind": "package", "name": "xorriso"}]


@pytest.mark.parametrize(
    "line",
    [
        '{"v":1, "by":"porelo-host","kind":"package","name":"jq"}\n',
        '{"by":"porelo-host","v":1,"kind":"package","name":"jq"}\n',
        '{"v":1,"by":"porelo-host","kind":"package","name":"j\\"q"}\n',
        '{"v":1,"by":"porelo-host","kind":"package","name":""}\n',
        '{"v":1,"by":"porelo-host","kind":"rumor","name":"jq"}\n',
        '{"v":2,"by":"porelo-host","kind":"package","name":"jq"}\n',
        '{"v":1,"by":"somebody","kind":"package","name":"jq"}\n',
        '{"v":1,"by":"porelo-host","kind":"package","name":"jq"}\r\n',
        "\n",
        '{"v":1,"by":"porelo-host","kind":"package","name":"jq"}',
    ],
)
def test_a_line_of_another_form_stops_reading_and_writing_and_is_named(root, line):
    written(root, FOREIGN + line)
    for args in (["list"], ["add", "package", "xorriso"], ["remove", "package", "jq"]):
        answer = run(root, *args)
        assert (answer.returncode, answer.stdout) == (5, "")
        assert "line 2 of" in answer.stderr or "last line of" in answer.stderr
    assert record(root).read_bytes() == (FOREIGN + line).encode()


@pytest.mark.parametrize("which", ["var/lib/porelo/added.jsonl", "var/lib/porelo", "var/lib"])
def test_a_record_somebody_else_can_write_is_not_read(root, which):
    written(root, FOREIGN)
    (root / which).chmod(0o777 if (root / which).is_dir() else 0o666)
    answer = run(root, "list")
    assert answer.returncode == 5 and "not to be trusted" in answer.stderr


def test_a_link_in_the_records_place_is_not_followed(root):
    (root / "elsewhere").write_text(FOREIGN)
    record(root).symlink_to(root / "elsewhere")
    assert run(root, "add", "package", "jq").returncode == 5
    assert (root / "elsewhere").read_text() == FOREIGN


def test_a_name_the_record_cannot_hold_is_refused_before_anything_is_written(root):
    assert run(root, "add", "package", "jq", 'a "b"').returncode == 2
    assert run(root, "add", "member", "porelo-people").returncode == 2
    assert run(root, "add", "account", "anna").returncode == 2
    assert not record(root).exists()


def test_without_a_record_nothing_is_listed_and_none_is_made(root):
    (root / "var/lib/porelo").rmdir()
    assert run(root, "list").stdout == "[]\n"
    assert run(root, "remove", "package", "jq").stdout == "0\n"
    assert not (root / "var/lib/porelo").exists()


# The setup script holds the lock while it calls the entry, which would otherwise wait for its own caller for ever.
def test_a_writer_waits_for_the_lock_unless_its_caller_holds_it(root):
    with open(record(root).parent / "added.lock", "w") as lock:
        (record(root).parent / "added.lock").chmod(0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert run(root, "--held", "add", "package", "jq").stdout == "1\n"
        waiting = subprocess.Popen(
            ["python3", "-I", str(PROGRAM), "--root", str(root), "add", "package", "xorriso"], stdout=subprocess.PIPE
        )
        time.sleep(1)
        assert waiting.poll() is None and "xorriso" not in record(root).read_text()
        fcntl.flock(lock, fcntl.LOCK_UN)
        assert waiting.communicate(timeout=10)[0] == b"1\n"
