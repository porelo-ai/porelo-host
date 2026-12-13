"""down's first check on /etc/porelo-host/people, run by the real ansible-playbook with the lines callback."""

import json
import os
import subprocess


def run_down(tmp_path, people_dir, **given):
    """Runs porelo.host.down with the lines callback against a test people directory and a host program that holds."""
    program = tmp_path / "porelo-host"
    program.write_text("#!/bin/sh\nexit 0\n")
    program.chmod(0o755)
    inventory = tmp_path / "inventory.yml"
    inventory.write_text(
        "all:\n  hosts:\n    localhost:\n  vars:\n    porelo_host_inventory_version: 3\n    porelo_host_installation: host\n"
        "    porelo_host_name: alpha\n"
    )
    done = subprocess.run(
        [
            "ansible-playbook",
            "-c",
            "local",
            "-i",
            str(inventory),
            "porelo.host.down",
            "-e",
            json.dumps({"__porelo_people_dir": str(people_dir), "__porelo_host_program": str(program), **given}),
        ],
        env=dict(os.environ, ANSIBLE_STDOUT_CALLBACK="porelo.host.lines", ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [json.loads(line) for line in done.stdout.splitlines()]
    return done.returncode, lines, done.stdout + done.stderr


def test_down_refuses_teardown_while_people_hold_memberships(tmp_path):
    """Prevent tearing down the host while people still hold memberships, or omitting their names and ways back."""
    people = tmp_path / "people"
    people.mkdir(mode=0o700)
    records = {
        "alice": (
            "member=host-admin\nmember=alpha project-admin\nlocked=false\n"
            "ssh=ssh-ed25519 AAAA_PLANTED_ALICE\nexpires=\n"
        ),
        "bob": ("member=beta developer\nlocked=true\n" "ssh=ssh-ed25519 BBBB_PLANTED_BOB\nexpires=\n"),
        "carol": ("member=host-admin\nlocked=false\n" "ssh=ssh-ed25519 CCCC_PLANTED_CAROL\nexpires=\n"),
        "dan": "locked=true\nssh=ssh-ed25519 DDDD_PLANTED_DAN\nexpires=\n",
    }
    for user, text in records.items():
        path = people / f"{user}.conf"
        path.write_text(text)
        path.chmod(0o600)

    code, lines, output = run_down(tmp_path, people)
    assert code == 2, output
    plan = next(line for line in lines if line["state"] == "plan")
    texts = [step["text"].lower() for step in plan["steps"]]
    # Only the features' locks, which change nothing of the host, come before the check of work and people.
    first = next(i for i, text in enumerate(texts) if "central" in text and "people" in text)
    assert texts[:first] in (
        [],
        ["taking the features' locks for the run"],
    ), f"down must check work and people first: {plan}"
    started = [line["task"] for line in lines if line["state"] == "started"]
    work = next(i for i, task in enumerate(started) if "not at its central forge" in task)
    people = next(i for i, task in enumerate(started) if "still holds a membership" in task)
    assert work < people, f"down must check work, then people: {started}"
    failed = [line for line in lines if line["state"] == "failed"]
    assert len(failed) == 2, output
    started_tasks = [line["task"] for line in lines if line["state"] == "started"]
    assert not any(
        task.startswith(f"porelo.host.{role} :")
        for task in started_tasks
        for role in ("matrix", "vm_pool", "forge", "vpn")
    ), f"down must stop nothing while memberships remain: {started_tasks}"
    msg = failed[-1]["msg"]
    assert "alice" in msg and "host-admin" in msg and "alpha project-admin" in msg, msg
    assert "bob" in msg and "beta developer" in msg, msg
    assert "carol" not in msg, f"a host admin's own membership must not block down: {msg}"
    assert "dan" not in msg, f"a locked record with zero memberships left must not block down: {msg}"
    assert "Take the project off" in msg and "Purge" in msg, msg
    for secret_like in ("PLANTED_ALICE", "PLANTED_BOB", "PLANTED_CAROL", "PLANTED_DAN"):
        assert secret_like not in output, "card public keys must never be printed by down"


def test_down_fails_closed_on_a_malformed_or_untrusted_people_record(tmp_path):
    """Prevent a corrupt or symlinked person record from being skipped so host teardown proceeds over a person."""
    for kind in ("corrupt", "symlink"):
        case_dir = tmp_path / kind
        case_dir.mkdir()
        people = case_dir / "people"
        people.mkdir(mode=0o700)
        record = people / "alice.conf"
        if kind == "corrupt":
            record.write_text("not-a-valid-record\n")
            record.chmod(0o600)
        else:
            target = case_dir / "outside.conf"
            target.write_text("locked=true\nssh=ssh-ed25519 AAAA\nexpires=\n")
            target.chmod(0o600)
            record.symlink_to(target)
        code, lines, output = run_down(case_dir, people)
        assert code == 2, f"{kind} must stop down: {output}"
        started_tasks = [line["task"] for line in lines if line["state"] == "started"]
        assert not any(
            task.startswith(f"porelo.host.{role} :")
            for task in started_tasks
            for role in ("matrix", "vm_pool", "forge", "vpn")
        ), f"{kind} must fail before stopping services: {started_tasks}"


def test_down_goes_through_when_people_directory_is_absent_or_holds_no_memberships(tmp_path):
    """Prevent blocking host teardown when no people directory exists or every membership has already ended."""
    missing = tmp_path / "no-people"
    code, _, output = run_down(tmp_path, missing)
    assert code == 0, output

    empty_memberships = tmp_path / "people"
    empty_memberships.mkdir(mode=0o700)
    locked = empty_memberships / "dan.conf"
    locked.write_text("locked=true\nssh=ssh-ed25519 AAAA\nexpires=\n")
    locked.chmod(0o600)
    code, _, output = run_down(tmp_path, empty_memberships)
    assert code == 0, output


def test_a_host_admin_alone_lets_down_through(tmp_path):
    """An organization always has a host admin, so counting that membership would keep every followed host up."""
    people = tmp_path / "people"
    people.mkdir(mode=0o700)
    record = people / "hostadmin.conf"
    record.write_text("member=host-admin\nlocked=false\nssh=ssh-ed25519 AAAA\nexpires=\n")
    record.chmod(0o600)
    code, _, output = run_down(tmp_path, people)
    assert code == 0, output


def test_a_person_locked_with_a_day_still_stops_down_by_name(tmp_path):
    """Prevent the record the follow writes at a lost membership from reading as malformed to down."""
    people = tmp_path / "people"
    people.mkdir(mode=0o700)
    record = people / "alice.conf"
    record.write_text(
        "member=alpha developer\nlocked=true\nssh=ssh-ed25519 AAAA\nexpires=\nreason=membership\nlocked_on=2026-11-02\n"
    )
    record.chmod(0o600)
    unused_code, unused_lines, text = run_down(tmp_path, people)
    assert "alice (alpha developer)" in text and "malformed" not in text


def test_down_checks_people_before_stopping_and_rechecks_after_the_follow():
    """Keep refused hosts intact and prevent an active follow from invalidating the first checks."""
    from pathlib import Path

    import yaml

    root = Path(__file__).resolve().parents[3]
    tasks = yaml.safe_load((root / "roles/porelo/tasks/give_back_check.yml").read_text())
    pause = next(task for task in tasks if "ansible.builtin.systemd_service" in task)
    first, check = [task for task in tasks if "block" in task]
    facts = next(task for task in tasks if task.get("register") == "__porelo_follow_units")
    assert tasks.index(first) < tasks.index(facts) < tasks.index(pause) < tasks.index(check)
    held = check["block"][-1]
    assert first["block"] == held["block"], "the second check asks what the first asked"
    assert len(first["rescue"]) == 1 and "ansible.builtin.fail" in first["rescue"][0]
    assert facts["ansible.builtin.stat"]["path"] == "/etc/systemd/system/{{ item }}"
    assert facts["loop"] == ["porelo-host-follow.timer", "porelo-host-follow.service"]
    assert facts["register"] == "__porelo_follow_units"
    assert pause["loop"] == "{{ __porelo_follow_units.results }}"
    assert pause["ansible.builtin.systemd_service"] == {"name": "{{ item.item }}", "state": "stopped"}
    assert pause["when"] == "item.stat.exists", "absent units must be harmless"
    work, people = held["block"]
    assert work["ansible.builtin.command"]["argv"] == [
        "env",
        "-i",
        "PATH=/usr/sbin:/usr/bin:/sbin:/bin",
        "/usr/sbin/porelo-host",
        "project",
        "give-back-check",
    ]
    project_state = next(task for task in tasks if task.get("register") == "__porelo_project_helper")
    assert project_state["ansible.builtin.stat"]["path"] == "/etc/porelo-host/projects"
    assert people["ansible.builtin.include_tasks"] == "people.yml"
    assert people["when"] == "porelo_host_give_back_people | bool"
    unused_release, restart, refuse = check["rescue"]
    assert restart["ansible.builtin.systemd_service"] == {"name": "porelo-host-follow.timer", "state": "started"}
    assert restart["when"] == "__porelo_follow_units.results[0].stat.exists"
    assert refuse["ansible.builtin.fail"]["msg"].startswith(
        "{{ ansible_failed_result.stderr | default('', true) or ansible_failed_result.msg }}"
    ), "the give-back check's refusal is on its stderr; the people check's is its msg"
    down = yaml.safe_load((root / "playbooks/down.yml").read_text())[0]["tasks"]
    called = [task.get("ansible.builtin.include_role", {}).get("tasks_from") for task in down]
    assert called.index("give_back_check") < called.index("down"), "refused before anything is taken down"


def test_down_takes_the_test_mode_away_even_when_the_caller_names_switches(tmp_path):
    """Prevent a host given back with a check still switched off, because its caller passed the up's switches too."""
    import getpass

    people = tmp_path / "people"
    people.mkdir(mode=0o700)
    record = people / "alice.conf"
    record.write_text("member=alpha developer\nlocked=false\nssh=ssh-ed25519 AAAA\nexpires=\n")
    record.chmod(0o600)
    mode = tmp_path / "test-mode.json"
    mode.write_text('{"v": 1, "switches": ["start-uncertified"], "why": "fixture"}\n')
    code, _, output = run_down(
        tmp_path,
        people,
        porelo_host_test_switches=["start-uncertified"],
        __porelo_test_mode_path=str(mode),
        __porelo_test_mode_owner=getpass.getuser(),
    )
    assert code == 2, output
    assert not mode.exists(), f"the test mode must go before the refusal: {output}"
