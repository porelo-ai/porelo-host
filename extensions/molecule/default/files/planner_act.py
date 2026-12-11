#!/usr/bin/python3 -I
"""The person's planner on a host: switched on by two people in their own accounts, one of them then locked, and after
the host's reboot running for the other alone, with nobody logged in. Each step says what it asked, and the run ends
naming every wrong answer.

usage: planner_act.py prepare   while the stand-in answers porelo org, before the reboot
       planner_act.py check     with the real porelo back, after the reboot
       planner_act.py release   while the stand-in answers again: both people off the host, so down finds none
"""

import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

HELPER = "/usr/sbin/porelo-host"
KEYS = Path("/root/verify-org")
UNIT = "porelo-planner.service"
# The test person's vault passphrase, made by this act and kept beside the test people's keys for the phase after the
# reboot; it guards nothing but this VM's empty vault.
PASSPHRASE = KEYS / "planner-vault-passphrase"
ON, OFF = "pa", "pb"
ENVIRON = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"}
WRONG = []


def run(*words, given=""):
    return subprocess.run(words, input=given, text=True, capture_output=True, check=False, env=ENVIRON, timeout=300)


def check(fact, asked, seen=""):
    if fact:
        print("ok:", asked)
    else:
        WRONG.append(f"asked {asked}; got {seen}")


def answer(revision, **wanted):
    done = run("/root/org-answer.py", revision * 40, json.dumps(wanted))
    check(done.returncode == 0, f"the stand-in's answer {revision}", done.stderr)


def state(login):
    done = run(HELPER, "org", "status", "--json")
    persons = json.loads(done.stdout)["persons"] if done.returncode == 0 else []
    return next((item.get("state") for item in persons if item["login"] == login), None)


def follow():
    done = run(HELPER, "org", "follow")
    check(done.returncode == 0, "porelo-host org follow to answer 0", done.stdout + done.stderr)


def as_person(login, command, given=""):
    """The person's own ssh session, with no terminal, as the window opens it."""
    return run(
        "ssh",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "UserKnownHostsFile=/dev/null",
        "-i",
        str(KEYS / login),
        f"{login}@127.0.0.1",
        command,
        given=given,
    )


def uid(login):
    done = run("id", "-u", login)
    if done.returncode != 0 or not done.stdout.strip().isdigit():
        sys.exit(f"no account {login}: {done.stdout}{done.stderr}")
    return int(done.stdout.strip())


def processes(login):
    """The commands the account runs, by name, read from the whole process table, which must answer."""
    done = run("ps", "-e", "-o", "uid=,comm=")
    if done.returncode != 0:
        sys.exit(f"ps did not answer: {done.stderr}")
    rows = [line.split(None, 1) for line in done.stdout.splitlines() if line.strip()]
    return [row[1] for row in rows if len(row) == 2 and row[0] == str(uid(login))]


def manager(login):
    """The state of the account's user manager, as systemd names it, beside the uid it was asked for."""
    number = uid(login)
    return number, run("systemctl", "is-active", f"user@{number}.service").stdout.strip()


def user_systemctl(login, *words):
    return run("systemctl", f"--machine={login}@.host", "--user", *words)


def unit_state(login, *properties):
    """The unit's properties as one mapping, read from the person's own manager."""
    shown = user_systemctl(login, "show", UNIT, *(f"--property={name}" for name in properties))
    return dict(line.split("=", 1) for line in shown.stdout.splitlines() if "=" in line)


def installed():
    shown = run("dpkg-query", "--show", "--showformat=${Status}|${Version}", "porelo-planner")
    status, version = (shown.stdout.split("|", 1) + [""])[:2]
    return status == "install ok installed" and version, shown.stdout + shown.stderr


def prepare():
    version, seen = installed()
    check(version, "porelo-planner to be installed by up", seen)
    unit = Path("/usr/lib/systemd/user") / UNIT
    check(unit.is_file(), f"the package's user unit at {unit}", unit.exists())
    bases = (Path("/etc/systemd/user"), Path("/usr/lib/systemd/user"))
    enabled = [str(path) for base in bases for path in base.glob(f"*/{UNIT}")]
    check(not enabled, "the planner enabled for no account by the collection or its package", enabled)
    project = {ON: "admin", OFF: "developer"}
    answer("1", admins=["hostadmin"], persons=["hostadmin", ON, OFF], projects={"planner-one": project})
    follow()
    for login in (ON, OFF):
        check(state(login) == "active", f"{login} to be admitted", state(login))
        linger = as_person(login, f"loginctl show-user {login} --property=Linger")
        check(linger.stdout.strip() == "Linger=yes", f"{login} to read their linger in their own session", linger)
        switched = as_person(login, f"systemctl --user enable --now {UNIT}")
        check(switched.returncode == 0, f"{login} to switch the planner on in their own session", switched)
        active = as_person(login, f"systemctl --user is-active {UNIT}")
        check(active.stdout.strip() == "active", f"{login}'s planner to run once switched on", active)
    check("planner" in processes(OFF), f"{OFF}'s planner seen running before the lock, as the later absence needs")
    # The first read of an account's holds records the boot it runs in; only a later boot is a restart that holds.
    probe = as_person(ON, "porelo task list --json")
    check(probe.returncode == 0, f"{ON}'s holds read before the reboot", (probe.returncode, probe.stderr))
    descriptor = os.open(PASSPHRASE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as kept:
        kept.write(os.urandom(24).hex() + "\n")
    made = as_person(ON, "porelo vault init --passphrase-stdin", given=PASSPHRASE.read_text(encoding="utf-8"))
    check(made.returncode == 0, f"{ON} to make their vault", made.stdout + made.stderr)
    people = ["hostadmin", ON, OFF]
    answer("2", admins=["hostadmin"], persons=people, revoked=[OFF], projects={"planner-one": {ON: "admin"}})
    follow()
    check(state(OFF) == "locked", f"{OFF} to be locked by the follow", state(OFF))
    check(state(ON) == "active", f"{ON} to stay admitted", state(ON))


def settled(login, limit=180):
    """The unit's state once systemd has stopped starting it after the boot, within a limit."""
    deadline = time.monotonic() + limit
    while True:
        seen = unit_state(login, "ActiveState", "MainPID", "NRestarts")
        if seen.get("ActiveState") not in ("activating", "reloading", None) or time.monotonic() > deadline:
            return seen
        time.sleep(2)


def kind(path, expected):
    """A path's own file type, owner and mode, never through a link."""
    try:
        seen = path.lstat()
    except FileNotFoundError:
        return None
    return (expected(seen.st_mode), seen.st_uid, oct(stat.S_IMODE(seen.st_mode)))


def check_after_reboot():
    sessions = run("loginctl", "list-sessions", "--json=short")
    check(sessions.returncode == 0, "loginctl to list the sessions", sessions.stderr)
    listed = json.loads(sessions.stdout) if sessions.returncode == 0 else []
    # A lingering account's user manager is listed as a session of class manager; a login is of class user.
    theirs = [item for item in listed if item.get("user") in (ON, OFF) and item.get("class") != "manager"]
    check(not theirs, "no login session of either person after the reboot", listed)
    own = uid(ON)
    seen = settled(ON)
    check(manager(ON)[1] == "active", f"{ON}'s user manager to run from the boot without a login", manager(ON))
    main = seen.get("MainPID", "0")
    check(seen.get("ActiveState") == "active", f"{ON}'s planner to be active, not failed or restarting", seen)
    check(main.isdigit() and int(main) > 0, f"{ON}'s planner to have a process", seen)
    check(seen.get("NRestarts") == "0", f"{ON}'s planner never restarted since the boot", seen)
    check("planner" in processes(ON), f"{ON}'s planner in the process table", processes(ON))
    runtime = Path(f"/run/user/{own}/porelo-planner")
    folder = kind(runtime, stat.S_ISDIR)
    check(folder == (True, own, "0o700"), f"{runtime} to be the person's own", folder)
    for name in ("planner.sock", "tasks.sock"):
        path = runtime / name
        socket = kind(path, stat.S_ISSOCK)
        check(socket == (True, own, "0o600"), f"{path} to be the person's alone", socket)
    health = run(
        "runuser", "-u", ON, "--", "curl", "-fsS", "--max-time", "10", "--unix-socket", str(runtime / "planner.sock"),
        "http://localhost/health",
    )
    check(health.returncode == 0, f"{ON}'s planner to answer /health on its socket", health.stdout + health.stderr)
    try:
        body = json.loads(health.stdout)
    except ValueError:
        body = None
    up = isinstance(body, dict) and body.get("status") == "UP"
    check(up, f"{ON}'s planner UP with the vault shut", health.stdout)
    tcp = run("ss", "-Htlnp")
    listening = tcp.returncode == 0 and f"pid={main}," not in tcp.stdout
    check(listening, "no TCP listener of the planner's process", tcp.stdout + tcp.stderr)
    shut = as_person(ON, "porelo vault status")
    check(shut.returncode == 3, f"{ON}'s vault to be shut after the reboot", shut.stdout + shut.stderr)
    unlocked = as_person(ON, "porelo vault unlock --for=10m --passphrase-stdin", given=PASSPHRASE.read_text("utf-8"))
    check(unlocked.returncode == 0, f"{ON} to unlock their vault", unlocked.stdout + unlocked.stderr)
    opened = as_person(ON, "porelo vault status")
    check(opened.returncode == 0, f"{ON}'s vault to be open after the unlock", opened.stdout + opened.stderr)
    after = unit_state(ON, "ActiveState", "MainPID", "NRestarts")
    same = {"ActiveState": "active", "MainPID": main, "NRestarts": "0"}
    check(after == same, f"{ON}'s planner to go on as the same process through the unlock", (seen, after))
    # A locked lingering account's manager is either not tried at boot or tried and failed; neither runs.
    check(
        manager(OFF)[1] in ("inactive", "failed"),
        f"the locked {OFF} to have no user manager after the reboot",
        manager(OFF),
    )
    check("planner" not in processes(OFF), f"the locked {OFF} to have no planner running", processes(OFF))
    check(manager("hostadmin")[1] == "active", "hostadmin's manager running, so its absence below says something")
    check("planner" not in processes("hostadmin"), "no planner for an account that did not switch it on")


def release():
    answer("3", admins=["hostadmin"], persons=["hostadmin"], projects={})
    follow()
    for login in (ON, OFF):
        check(state(login) == "locked", f"{login} locked once off the host, as down expects", state(login))


PHASES = {"prepare": prepare, "check": check_after_reboot, "release": release}
if len(sys.argv) != 2 or sys.argv[1] not in PHASES:
    sys.exit(f"usage: planner_act.py prepare|check|release, not {sys.argv[1:]}")
PHASES[sys.argv[1]]()
for wrong in WRONG:
    print("WRONG:", wrong, file=sys.stderr)
sys.exit(1 if WRONG else 0)
