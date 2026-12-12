#!/usr/bin/python3 -I
"""What holds a person's unattended starts on a host: the restart's hold after the reboot, the host's hold of a lock
before the person's manager is touched, the lock beside an emergency stop, a lock whose hold cannot be written, a
purge, an update of the planner, and down's hold of the people it keeps. Each step says what it asked, and the run ends
naming every wrong answer.

A start is asked with a probe that reaches the hold before anything else: 75 is a start the hold refused, 2 one that
got past the hold and was refused for its missing project. So each case shows the start going past where no hold
stands, and the check can fail.

usage: starts_hold_act.py cycle   while the stand-in answers porelo org, after the reboot and the planner's check
       starts_hold_act.py up      after the planner's people are off, before down: the next up lifts a down's hold
       starts_hold_act.py down    after down, on the people it kept
"""

import datetime
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HELPER = "/usr/sbin/porelo-host"
KEYS = Path("/root/verify-org")
LOGS = Path("/var/lib/porelo-starts-probe")
PROBE = "/usr/local/libexec/porelo-starts-probe"
PROBE_UNIT = "porelo-starts-probe.service"
PLANNER_UNIT = "porelo-planner.service"
# The planner's people: ON switched it on and is admitted, OFF is locked; PC is this act's own person.
ON, OFF, PC = "pa", "pb", "pc"
# The code a held start exits with; the probe answers it while the account's listing names a hold.
HELD = 75
ENVIRON = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"}
WRONG = []


def run(*words, given=""):
    # From "/", since an account cannot enter the directory Ansible runs the act from.
    return subprocess.run(
        words, input=given, text=True, capture_output=True, check=False, env=ENVIRON, cwd="/", timeout=300
    )


def check(fact, asked, seen=""):
    if fact:
        print("ok:", asked)
    else:
        WRONG.append(f"asked {asked}; got {seen}")
    return fact


def answer(revision, **wanted):
    done = run("/root/org-answer.py", revision * 40, json.dumps(wanted))
    check(done.returncode == 0, f"the stand-in's answer {revision}", done.stderr)


def follow_failing(said):
    """A follow that must fail loud, naming what it could not do."""
    done = run(HELPER, "org", "follow")
    check(done.returncode != 0 and said in done.stderr, f"porelo-host org follow to fail, saying {said!r}", done.stderr)
    return done


def end_own_leftovers(login):
    """Ends the account's processes this act's own runuser calls left in its session, such as podman's pause process,
    so a purge meets only what the person's own manager and sessions run."""
    own = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip().rpartition("/")[0]
    ended = []
    for pid in run("pgrep", "-u", login).stdout.split():
        try:
            group = Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if group.rpartition("/")[0] == own:
            run("kill", pid)
            ended.append(pid)
    print(f"note: ended {len(ended)} of {login}'s processes this act left in its own session")


def follow():
    done = run(HELPER, "org", "follow")
    check(done.returncode == 0, "porelo-host org follow to answer 0", (done.returncode, done.stdout + done.stderr))
    return done


def status(login):
    done = run(HELPER, "org", "status", "--json")
    persons = json.loads(done.stdout)["persons"] if done.returncode == 0 else []
    return next((item for item in persons if item["login"] == login), None)


def state(login):
    found = status(login)
    return found.get("state") if found else None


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


def as_account(login, *words):
    """A command as the account, from root, also while the person's key and session are gone."""
    return run(
        "runuser", "-u", login, "--", "env", "-i", f"HOME=/home/{login}", "PATH=/usr/bin:/bin", "LANG=C.UTF-8", *words
    )


def runs_nothing(login):
    """Whether the account has no service manager of its own, as a finished lock leaves it: podman, which its listing
    calls, cannot run there."""
    number = uid(login)
    return number is not None and not Path(f"/run/user/{number}").is_dir()


def filed_holds(login):
    """A managerless account's host and emergency holds, read from the files its listing reads; a restart's hold is
    computed only by the listing, which the act never needs of a locked account."""
    state = Path(f"/home/{login}/.local/state/porelo")
    rows = []
    for kind, path in (("host", state / "starts-host/hold.json"), ("emergency", state / "starts-held-emergency.json")):
        if path.is_file():
            rows.append({"kind": kind, **json.loads(path.read_text())})
    return rows


def probe(login):
    """Whether the account's unattended starts are held, as its own listing says without porelod: HELD while a hold
    stands, 2 once none does. A start at the command line reads its hold only where it builds the image."""
    if runs_nothing(login):
        return subprocess.CompletedProcess([], HELD if filed_holds(login) else 2, "", "")
    done = as_account(login, "porelo", "task", "list", "--json")
    try:
        held = json.loads(done.stdout).get("startsHeld")
    except (ValueError, AttributeError):
        held = None
    code = 1 if not isinstance(held, list) else HELD if held else 2
    return subprocess.CompletedProcess(done.args, code, done.stdout, done.stderr)


def holds(login):
    """The account's standing holds as the contract's StartsHold rows, read without porelod."""
    if runs_nothing(login):
        return filed_holds(login)
    done = as_account(login, "porelo", "task", "list", "--json")
    try:
        listed = json.loads(done.stdout)
    except ValueError:
        listed = None
    if not isinstance(listed, dict) or not isinstance(listed.get("startsHeld"), list):
        WRONG.append(f"asked porelo task list --json of {login} for startsHeld; got {done.stdout}{done.stderr}")
        return []
    return listed["startsHeld"]


def kinds(login):
    return sorted(hold.get("kind") for hold in holds(login))


def host_reasons(login):
    return sorted(reason for hold in holds(login) if hold.get("kind") == "host" for reason in hold.get("reasons", []))


def uid(login):
    done = run("id", "-u", login)
    return int(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip().isdigit() else None


def manager(login):
    number = uid(login)
    return run("systemctl", "is-active", f"user@{number}.service").stdout.strip() if number is not None else "none"


def lines(login, since=0.0):
    """The probe's answers since a time, as (time, exit code)."""
    path = LOGS / f"{login}.log"
    if not path.exists():
        return []
    rows = [line.split() for line in path.read_text(encoding="utf-8").splitlines()]
    return [(float(row[0]), int(row[1])) for row in rows if len(row) == 2 and float(row[0]) >= since]


def seen_past(login, since, limit=120):
    """Waits until the probe has got past the hold once since a time."""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if any(code == 2 for unused_at, code in lines(login, since)):
            return True
        time.sleep(1)
    return False


def answers_once_held(login, start, end):
    """The probe's answers from its first refusal after start until end, None when it was never refused then."""
    rows = [row for row in lines(login, start) if row[0] <= end]
    first = next((i for i, row in enumerate(rows) if row[1] == HELD), None)
    return (rows[first:] if first is not None else None), rows[-12:]


def lock_day_back(login, days=8):
    """Sets the recorded lock day back, so the follow finds the person's purge due."""
    path = Path("/etc/porelo-host/people") / f"{login}.conf"
    day = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    text = path.read_text(encoding="utf-8")
    kept = [line for line in text.splitlines() if not line.startswith("locked_on=")]
    pending = [line for line in kept if line == "lock=pending"]
    body = [line for line in kept if line != "lock=pending"] + [f"locked_on={day}"] + pending
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return day


# PC is locked by leaving the organization, never by a revoked key, which the host refuses for good.
def people(*extra_revoked, persons=(ON, OFF, PC)):
    return {
        "admins": ["hostadmin"],
        "persons": ["hostadmin", *persons],
        "revoked": [OFF, *extra_revoked],
        "projects": {"planner-one": {ON: "admin", PC: "developer"} if PC in persons else {ON: "admin"}},
    }


def start_probe(login):
    """The probe as a user unit of the person's, switched on in their own session, so it comes up with their manager."""
    unit = (
        "[Unit]\nDescription=A stand-in planner asking for unattended starts\n\n"
        f"[Service]\nExecStart={PROBE}\nRestart=always\nRestartSec=1\n\n[Install]\nWantedBy=default.target\n"
    )
    made = as_person(login, f"mkdir -p ~/.config/systemd/user && cat > ~/.config/systemd/user/{PROBE_UNIT}", given=unit)
    check(made.returncode == 0, f"{login} to write the probe's unit", made.stderr)
    on = as_person(login, f"systemctl --user enable --now {PROBE_UNIT}")
    check(on.returncode == 0, f"{login} to switch the probe on in their own session", on.stdout + on.stderr)


def restart_hold():
    """After the reboot ON's starts wait for their Go on, which a lock and an admission of PC leave where they stood."""
    refused = probe(ON)
    check(refused.returncode == HELD, f"{ON}'s start refused after the reboot", (refused.returncode, refused.stderr))
    check(kinds(ON) == ["restart"], f"{ON} held by the restart alone", holds(ON))
    return refused


def lock_case(start):
    before = time.time()
    answer("5", **people(persons=(ON, OFF)))
    follow()
    end = time.time()
    check(state(PC) == "locked", f"{PC} locked by the follow", status(PC))
    held, rows = answers_once_held(PC, before, end)
    check(held is not None, f"{PC}'s probe asked and was refused during the lock", rows)
    check(
        all(code == HELD for unused_at, code in held or []),
        f"no start of {PC}'s went past the hold once it stood, across the lock",
        rows,
    )
    check(
        any(code == 2 for at, code in lines(PC, start) if at < before),
        f"{PC}'s probe went past before the lock, so the check can fail",
        lines(PC, start)[-6:],
    )
    check(host_reasons(PC) == ["lock"], f"{PC} held by the host for the lock", holds(PC))
    check(kinds(PC) == ["host"], f"{PC} held by the host alone", holds(PC))
    refused = probe(PC)
    check(refused.returncode == HELD, f"{PC}'s start refused while locked", (refused.returncode, refused.stderr))
    check(manager(PC) != "active", f"{PC}'s manager stopped by the lock", manager(PC))
    lifted = as_account(PC, "porelo", "lift", "host")
    check(lifted.returncode != 0 and kinds(PC) == ["host"], f"{PC} unable to lift the host's hold", lifted.stderr)


def admit_case():
    since = time.time()
    answer("6", **people())
    follow()
    check(state(PC) == "active", f"{PC} admitted again", status(PC))
    check(kinds(PC) == [], f"{PC} held by nothing once admitted", holds(PC))
    check(seen_past(PC, since), f"{PC}'s probe went past again after the admission", lines(PC, since)[-6:])


def emergency_beside_lock():
    stopped = as_person(PC, "porelo panic")
    check(stopped.returncode == 0, f"{PC}'s emergency stop", stopped.stdout + stopped.stderr)
    check(kinds(PC) == ["emergency"], f"{PC} held by the emergency stop", holds(PC))
    answer("7", **people(persons=(ON, OFF)))
    follow()
    check(kinds(PC) == ["emergency", "host"], f"{PC} held by the emergency stop and the lock together", holds(PC))
    answer("8", **people())
    follow()
    check(
        kinds(PC) == ["emergency"],
        "the admission to lift the host's hold alone, the emergency stop's staying",
        holds(PC),
    )
    refused = probe(PC)
    check(refused.returncode == HELD, f"{PC}'s start still refused for the emergency", refused.returncode)
    lifted = as_person(PC, "porelo lift emergency")
    check(lifted.returncode == 0, f"{PC} to lift their own emergency stop", lifted.stdout + lifted.stderr)
    passed = probe(PC)
    check(passed.returncode == 2, f"{PC}'s start past the hold once nothing stands", passed.returncode)


def hold_directory(login):
    """The directory of the account's host hold alone, which the earlier lock wrote; nothing else of the account."""
    path = Path(f"/home/{login}/.local/state/porelo/starts-host")
    found = check(path.is_dir(), f"{login}'s host hold directory {path}, made by the earlier lock", path.exists())
    return path if found else None


def unwritable_case(directory):
    expired_before = run("chage", "-l", PC).stdout
    frozen = run("chattr", "+i", str(directory))
    check(frozen.returncode == 0, f"{directory} made unwritable", frozen.stderr)
    try:
        answer("9", **people(persons=(ON, OFF)))
        follow_failing("unattended starts are not held")
        check(state(PC) == "pending", f"{PC}'s lock pending while the hold cannot be written", status(PC))
        key = as_person(PC, "true")
        check(key.returncode != 0, f"{PC}'s key refused", key.returncode)
        groups = run("id", "-nG", PC).stdout.split()
        check("porelo-people" not in groups, f"{PC} out of the people's group", groups)
        check(manager(PC) != "active", f"no manager of {PC}'s running", manager(PC))
        expires = run("chage", "-l", PC).stdout
        check(
            "never" not in next((line for line in expires.splitlines() if line.startswith("Account expires")), ""),
            f"{PC}'s account expired",
            (expired_before, expires),
        )
        lock_day_back(PC)
        end_own_leftovers(PC)
        run(HELPER, "org", "follow")
        check(uid(PC) is not None, f"{PC}'s purge refused while the hold cannot be written", status(PC))
        lock_day_back(PC, days=0)
    finally:
        thawed = run("chattr", "-i", str(directory))
        check(thawed.returncode == 0, f"{directory} writable again", thawed.stderr)


def purge_case():
    number = uid(PC)
    end_own_leftovers(PC)
    follow()
    check(state(PC) == "locked", f"{PC}'s lock done once the hold can be written", status(PC))
    check(host_reasons(PC) == ["lock"], f"{PC} held for the lock", holds(PC))
    since = time.time()
    lock_day_back(PC)
    end_own_leftovers(PC)
    follow()
    check(uid(PC) is None, f"{PC} purged once due", run("id", PC).stdout)
    left = run("ps", "-e", "-o", "uid=").stdout.split()
    check(str(number) not in left, f"no process left of {PC}'s former uid {number}", left.count(str(number)))
    check(not Path(f"/home/{PC}").exists(), f"{PC}'s home and with it every plan gone")
    asked = lines(PC, since)
    check(all(code != 2 for unused_at, code in asked), f"no start of {PC}'s went past across the purge", asked[-6:])
    # Whether the purge brought the manager, and so the probe, up at all is the host program's; said, not required.
    print(f"note: {PC}'s probe asked {len(asked)} times across the purge")


def lift_restart():
    check(kinds(ON) == ["restart"], f"{ON}'s restart hold where it stood after {PC}'s locks and admissions", holds(ON))
    lifted = as_person(ON, "porelo lift restart")
    check(lifted.returncode == 0, f"{ON} to say Go on", lifted.stdout + lifted.stderr)
    passed = probe(ON)
    check(
        passed.returncode == 2,
        f"{ON}'s start past the hold after Go on",
        (passed.returncode, passed.stderr),
    )


def planner_identity():
    shown = run("systemctl", f"--machine={ON}@.host", "--user", "show", PLANNER_UNIT, "--property=MainPID")
    pid = shown.stdout.strip().partition("=")[2]
    if not pid.isdigit() or pid == "0":
        return None
    try:
        exe = os.stat(f"/proc/{pid}/exe")
    except OSError:
        return None
    return pid, exe.st_ino


def planner_program():
    """The program the person's planner unit starts, as its ExecStart names it."""
    shown = run("systemctl", f"--machine={ON}@.host", "--user", "show", PLANNER_UNIT, "--property=ExecStart")
    found = re.search(r"\bpath=([^ ;]+)", shown.stdout)
    return found.group(1) if found else None


def update_case():
    before = planner_identity()
    check(before is not None, f"{ON}'s planner running before the update", before)
    inventory = Path("/root/porelo-host-inventory.yml").read_text(encoding="utf-8")
    folder = next(
        (
            line.split(":", 1)[1].strip().strip('"')
            for line in inventory.splitlines()
            if line.strip().startswith("porelo_local_packages:")
        ),
        "",
    )
    found = sorted(Path(folder).glob("porelo-planner*.deb")) if folder else []
    found = found or sorted(Path("/var/cache/apt/archives").glob("porelo-planner_*.deb"))
    if not check(found, "the planner's package on the host to install again", folder):
        return
    done = run("dpkg", "-i", str(found[-1]))
    check(done.returncode == 0, "the planner's package installed again", done.stdout + done.stderr)
    program = planner_program()
    file_inode = os.stat(program).st_ino if program and Path(program).exists() else None
    check(file_inode is not None, f"{ON}'s planner program found by its unit", program)
    # The planner notices its replaced program itself, after a while, and exits for its unit to start the new one.
    deadline = time.monotonic() + 300
    after = planner_identity()
    while (after is None or after == before) and time.monotonic() < deadline:
        time.sleep(2)
        after = planner_identity()
    check(
        after is not None and before is not None and after[0] != before[0],
        f"{ON}'s planner a new process after the update",
        (before, after),
    )
    check(
        after is not None and after[1] == file_inode,
        f"{ON}'s planner running the file the update installed",
        (after, file_inode),
    )
    # Each `systemctl --machine=<login>@.host` call above opens a session of class background that logind closes a
    # moment after the call returns; a login the planner needed stays.
    deadline = time.monotonic() + 15
    while True:
        sessions = run("loginctl", "list-sessions", "--json=short")
        listed = json.loads(sessions.stdout) if sessions.returncode == 0 else []
        theirs = [item for item in listed if item.get("user") == ON and item.get("class") != "manager"]
        if not theirs or time.monotonic() >= deadline:
            break
        time.sleep(1)
    check(not theirs, f"no login of {ON}'s needed for the new planner", listed)


def cycle():
    LOGS.mkdir(mode=0o755, exist_ok=True)
    answer("4", **people(persons=(ON, OFF, PC)))
    follow()
    check(state(PC) == "active", f"{PC} admitted", status(PC))
    log = LOGS / f"{PC}.log"
    log.touch(mode=0o644)
    os.chown(log, uid(PC), -1)
    start = time.time()
    restart_hold()
    start_probe(PC)
    check(
        seen_past(PC, start),
        f"{PC}'s probe going past before any hold, so the checks below can fail",
        lines(PC, start)[-6:],
    )
    lock_case(start)
    admit_case()
    emergency_beside_lock()
    directory = hold_directory(PC)
    if directory is not None:
        unwritable_case(directory)
    purge_case()
    lift_restart()
    update_case()


def down():
    """After down kept the host admin: held for the down, also a locked person only for their lock; the release
    takes the down's reason alone."""
    refused = probe("hostadmin")
    check(refused.returncode == HELD, "hostadmin's start refused after down", (refused.returncode, refused.stderr))
    check(host_reasons("hostadmin") == ["down"], "hostadmin held by the host for the down", holds("hostadmin"))
    check(host_reasons(ON) == ["lock"], f"the locked {ON} held for the lock alone, not given the down", holds(ON))
    others = [hold for hold in holds("hostadmin") if hold.get("kind") != "host"]
    released = run(HELPER, "starts", "release")
    check(released.returncode == 0, "porelo-host starts release to answer 0", released.stdout + released.stderr)
    check(
        [hold for hold in holds("hostadmin") if hold.get("kind") == "host"] == [],
        "the down's hold released",
        holds("hostadmin"),
    )
    check(
        [hold for hold in holds("hostadmin") if hold.get("kind") != "host"] == others,
        "hostadmin's other holds where they stood",
        (others, holds("hostadmin")),
    )
    check(host_reasons(ON) == ["lock"], f"the locked {ON}'s lock kept by the release", holds(ON))
    again = run(HELPER, "starts", "release")
    check(again.returncode == 0, "a second release to answer 0", again.stdout + again.stderr)


def others(login):
    return [hold for hold in holds(login) if hold.get("kind") != "host"]


def up():
    """A down's hold, as one that failed after its hold leaves it, lifted by the next up alone: the up's own release
    leaves the host admin's other holds and a locked person's lock."""
    kept = others("hostadmin")
    held = run(HELPER, "starts", "hold")
    check(held.returncode == 0, "porelo-host starts hold to answer 0", held.stdout + held.stderr)
    check(host_reasons("hostadmin") == ["down"], "hostadmin held by the host for a down", holds("hostadmin"))
    check(host_reasons(ON) == ["lock"], f"the locked {ON} held for the lock alone, not given the down", holds(ON))
    refused_while_held()
    done = subprocess.run(
        ["ansible-playbook", "-c", "local", "-i", "/root/porelo-host-inventory.yml", "porelo.host.up"],
        text=True,
        capture_output=True,
        check=False,
        env={**ENVIRON, "ANSIBLE_STDOUT_CALLBACK": "porelo.host.lines", "HOME": "/root"},
        timeout=3600,
    )
    check(done.returncode == 0, "up to answer 0", done.stdout[-2000:] + done.stderr[-2000:])
    check(host_reasons("hostadmin") == [], "up to release the down's hold", holds("hostadmin"))
    check(others("hostadmin") == kept, "hostadmin's other holds where they stood after up", (kept, holds("hostadmin")))
    check(host_reasons(ON) == ["lock"], f"the locked {ON}'s lock kept by up", holds(ON))
    again = follow_now("hostadmin")
    check(again.returncode == 0, "hostadmin's follow-now to run after up", (again.returncode, again.stderr))


APPLIED = Path("/etc/porelo-host/organization/applied.json")
FOLLOW_UNIT = "porelo-host-follow.service"


def follow_now(login):
    return run("runuser", "-u", login, "--", "sudo", "-n", HELPER, "org", "follow-now")


def applied():
    """The organization state the last follow applied, as it stands on disk, or None when there is none."""
    try:
        found = APPLIED.stat()
    except FileNotFoundError:
        return None
    return found.st_ino, found.st_mtime_ns, APPLIED.read_bytes()


def unit_result():
    shown = run("systemctl", "show", "-p", "Result", "-p", "ExecMainStatus", FOLLOW_UNIT)
    return dict(line.split("=", 1) for line in shown.stdout.splitlines() if "=" in line)


def refused_while_held():
    """While a down's hold stands, a person's follow-now takes no newer state and the follow unit ends it as a skip,
    not a failure."""
    before = applied()
    check(before is not None, f"{APPLIED} written by the follows before", before)
    # An earlier phase's failed pass would otherwise stand in for this one's result.
    run("systemctl", "reset-failed", FOLLOW_UNIT)
    asked = follow_now("hostadmin")
    said = asked.stdout + asked.stderr
    check(
        asked.returncode == HELD,
        "hostadmin's follow-now refused while the down's hold stands",
        (asked.returncode, said),
    )
    check("taken down" in said, "the refusal to say the host is being taken down", said)
    check(applied() == before, f"{APPLIED} left as it was by the refused follow-now", "it changed")
    result = unit_result()
    check(
        result.get("Result") == "success" and result.get("ExecMainStatus") == str(HELD),
        f"{FOLLOW_UNIT} to have run the refused pass and ended it as a success",
        result,
    )


PHASES = {"cycle": cycle, "up": up, "down": down}
if len(sys.argv) != 2 or sys.argv[1] not in PHASES:
    sys.exit(f"usage: starts_hold_act.py cycle|up|down, not {sys.argv[1:]}")
PHASES[sys.argv[1]]()
for wrong in WRONG:
    print("WRONG:", wrong, file=sys.stderr)
sys.exit(1 if WRONG else 0)
