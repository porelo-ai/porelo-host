"""The throwaway developers: made as a person's account is made, started on stub tasks, read and taken away."""

import hashlib
import http.client
import os
import re
import shutil

from .machine import COLOURED
from .readings import settled
from .report import put

# The throwaway developer: made by this run, as porelo-host-person makes a person, and removed with everything it has.
DEVELOPER = "porelo-measure"


def as_developer(machine, uid, arguments, timeout, given=None, name=DEVELOPER):
    """Run as the throwaway developer in its own session's environment, from its home."""
    return machine.command(
        [
            "runuser", "-u", name, "--", "env", "-C", f"/home/{name}", f"HOME=/home/{name}",
            f"XDG_RUNTIME_DIR=/run/user/{uid}", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus",
            *arguments,
        ],  # fmt: skip
        timeout,
        given,
    )


# Porelo's stub agent is in no package channel: each version of it in a folder of its own, its SHA-256 beside it.
STUB = "https://fuinorg.jfrog.io/artifactory/porelo-dist-test/porelo-agent-stub/{}/porelo-agent-stub"
STUB_HOME = "/home/{}/.local/lib/porelo-agent-stub/stub"


def stub_agent(machine):
    """The stub of the installed Porelo's version, as its digest names it; the bytes, or why there are none.

    None and no reason where the handed-over packages hold the stub: its package registers it for every account."""
    if getattr(machine, "local_stub", False):
        return None, None
    version = machine.packages().get("porelo")
    if not version or not re.fullmatch(r"[0-9][A-Za-z0-9.+:~_-]*", version):
        return None, "Porelo is not installed, so no stub agent version is known"
    url = STUB.format(version)
    try:
        digest = machine.fetch(url + ".sha256", 120).decode("ascii").split()[0]
        stub = machine.fetch(url, 300)
    except (OSError, http.client.HTTPException, UnicodeDecodeError, IndexError):
        return None, f"the stub agent {version} could not be fetched; its folder keeps the newest versions only"
    if hashlib.sha256(stub).hexdigest() != digest.lower():
        return None, f"the stub agent {version} does not match its SHA-256"
    return stub, None


def place_stub(machine, uid, stub, name=DEVELOPER):
    """The stub put into the developer's own home by the developer, and named in its agents.d, as Porelo finds it."""
    drop = machine.path("/run/porelo-host-measure-stub")
    shutil.rmtree(drop, ignore_errors=True)
    drop.mkdir()
    try:
        drop.chmod(0o755)
        (drop / "stub").write_bytes(stub)
        (drop / "stub").chmod(0o644)
        place = ["install", "-D", "-m", "755", "/run/porelo-host-measure-stub/stub", STUB_HOME.format(name)]
        if as_developer(machine, uid, place, 60, name=name)[0] != 0:
            return "the stub agent could not be placed"
    finally:
        shutil.rmtree(drop, ignore_errors=True)
    register = 'mkdir -p "$HOME/.local/share/porelo/agents.d" && cat > "$HOME/.local/share/porelo/agents.d/stub.yaml"'
    if as_developer(machine, uid, ["sh", "-c", register], 60, f"executable: {STUB_HOME.format(name)}\n", name)[0] != 0:
        return "the stub agent could not be registered"
    return None


def make_developer(machine, stub, name=DEVELOPER):
    """A throwaway developer as a person's account is made, with the stub, a vault and a checkout; uid and why."""
    groups = (machine.read("/etc/group") or "").splitlines()
    member = [g for g in ("porelo-people",) if any(line.startswith(g + ":") for line in groups)]
    made = ["useradd", "--create-home", "--user-group", "--shell", "/bin/bash"]
    if machine.command([*made, *(["--groups", ",".join(member)] if member else []), name], 60)[0] != 0:
        return None, "the developer's account could not be made"
    uid = machine.account(name)
    if uid is None or machine.command(["loginctl", "enable-linger", name], 60)[0] != 0:
        return uid, "the developer's session could not be kept"
    for _ in range(30):
        if machine.path(f"/run/user/{uid}/bus").exists():
            break
        machine.pause(1)
    else:
        return uid, "the developer's session did not start within 30 seconds"
    why = place_stub(machine, uid, stub, name) if stub is not None else None
    if why:
        return uid, why
    # A passphrase made for this run, on standard input only, and gone with the account.
    passphrase = os.urandom(24).hex() + "\n"
    for verb in ("init", "unlock"):
        if as_developer(machine, uid, ["porelo", "vault", verb, "--passphrase-stdin"], 120, passphrase, name)[0] != 0:
            return uid, f"the developer's vault could not {verb}"
    # Porelo starts no agent that is not signed in. The stub signs in as a person's agent does, through its own login
    # at a terminal, writing its fixture and no secret; script gives it that terminal.
    login = ["script", "-qec", "porelo vault login stub", "/dev/null"]
    if as_developer(machine, uid, login, 600, name=name)[0] != 0:
        return uid, "the developer's stub could not sign in"
    checkout = (
        'git init -q -b main "$HOME/work" && git -C "$HOME/work" -c user.name=measure'
        " -c user.email=measure@example.invalid -c commit.gpgsign=false commit -q --allow-empty -m start"
    )
    if as_developer(machine, uid, ["sh", "-c", checkout], 60, name=name)[0] != 0:
        return uid, "the developer's checkout could not be made"
    return uid, None


def start_task(machine, uid, number, name=DEVELOPER):
    """One stub task started in default from the developer's checkout, uncertified in the test mode; None, or the
    last two lines Porelo said, without colours, after ": " (or "" when it said nothing) if it did not start."""
    start = ["sh", "-c", 'cd "$HOME/work" && exec porelo task start --agent stub --no-input --yes --detach "$1" 2>&1']
    code, output = as_developer(machine, uid, [*start, "sh", f"measure-{number}"], 900, name=name)
    if code == 0:
        return None
    kept = [
        "".join(c for c in COLOURED.sub("", line) if c.isprintable()).strip() for line in (output or "").splitlines()
    ]
    tail = " | ".join([line for line in kept if line][-2:])[:160]
    return f": {tail}" if tail else ""


# With no project naming the host's gate, a developer's conversation is on a homeserver of its own, a user unit; a
# real host has the one gate. So each developer's own is read as its own and stopped before the developer is read.
HOMESERVER = "porelo-matrix-homeserver.service"


def own_homeserver(machine, uid, name=DEVELOPER):
    """The memory of the developer's own homeserver, or None and why; the unit is stopped either way."""
    code, output = as_developer(machine, uid, ["systemctl", "--user", "show", "-p", "MemoryCurrent", HOMESERVER], 60,
                                name=name)  # fmt: skip
    found = re.search(r"(?m)^MemoryCurrent=([0-9]+)$", output or "") if code == 0 else None
    as_developer(machine, uid, ["systemctl", "--user", "stop", HOMESERVER], 120, name=name)
    return (int(found[1]), None) if found else (None, "the developer had no homeserver of its own running")


def developer_tasks(machine, report, sample, count):
    """One developer with a vault and a checkout starts count stub tasks in default; None, or why it could not."""
    stub, why = stub_agent(machine)
    if why:
        return why
    uid, why = make_developer(machine, stub)
    if why:
        return why
    before, disk = machine.slice_reading(uid), machine.disk("/home")
    for number in range(1, count + 1):
        start = machine.clock()
        said = start_task(machine, uid, number)
        if said is not None:
            return f"task {number} of {count} did not start{said}"
        put(report, "start.time", machine.clock() - start, "task", sample=sample, subject=f"task {number}")
    homeserver, why = own_homeserver(machine, uid)
    put(report, "memory.current", homeserver, "task", sample=sample, subject="developer's own homeserver", why=why)
    why = settled(machine)
    after = machine.slice_reading(uid)
    put(report, "work", f"{count} stub tasks in default, one developer", "task", sample=sample)
    put(report, "work.time", None, "task", sample=sample, why="a stub task does no work")
    put(report, "memory.peak", None if why else after["peak"], "task", sample=sample, subject="developer",
        why=why or "cgroup file is unavailable")  # fmt: skip
    put(report, "memory.current", None if why else after["current"], "task", sample=sample, subject="developer",
        why=why or "cgroup file is unavailable")  # fmt: skip
    put(report, "memory.anon", None if why else after["anon"], "task", sample=sample, subject="developer",
        why=why or "cgroup file is unavailable")  # fmt: skip
    cpu = None if None in (before["cpu"], after["cpu"]) else after["cpu"] - before["cpu"]
    put(report, "cpu.time", cpu, "task", sample=sample, subject="developer", why="cgroup file is unavailable")
    growth = machine.disk("/home") - disk
    put(report, "disk.growth", growth if growth >= 0 else None, "task", sample=sample, subject="/home",
        why="the disk shrank while the tasks started")  # fmt: skip
    return None


def developer_gone(machine, count, name=DEVELOPER):
    """The developer and its tasks taken away, the stub agent with its home, whatever got made; each step tried."""
    uid = machine.account(name)
    if uid is not None:
        for number in range(1, count + 1):
            for verb in ("stop", "remove"):
                as_developer(machine, uid, ["porelo", "task", verb, f"measure-{number}"], 300, name=name)
        machine.command(["loginctl", "disable-linger", name], 60)
        machine.command(["loginctl", "terminate-user", name], 60)
        machine.command(["userdel", "--remove", "--force", name], 120)
    # The host keeps each start's record in root's task records, <login>/<project>/<task>.json, which no account
    # removal reaches; an uncertified start's project is default.
    records = machine.path(f"/var/lib/porelo-host/tasks/{name}")
    shutil.rmtree(records, ignore_errors=True)
    if machine.account(name) is not None or os.path.lexists(records):
        raise ValueError("the throwaway developer could not be removed; refusing to measure over leftovers")


# How many developers a host holds: raised 1, 2, 4 and on, five stub tasks each, until a start fails or the memory's or
# the CPU's pressure stays above its line, read twice half a minute apart.
RAISE_LEVELS = (1, 2, 4, 8, 16, 32)
RAISE_TASKS = 5
PRESSURE_LINES = (("memory", 10.0), ("cpu", 80.0))


def pressure(machine):
    """The resource whose pressure stays above its line, or None; the kernel's share of time some task waited."""
    for attempt in range(2):
        if attempt:
            machine.pause(30)
        over = []
        for resource, line in PRESSURE_LINES:
            found = re.search(r"(?m)^some avg10=([0-9.]+)", machine.read(f"/proc/pressure/{resource}") or "")
            if not found:
                return f"the kernel tells no {resource} pressure"
            if float(found[1]) >= line:
                over.append(f"{resource} pressure stayed above {line:g}%")
        if not over:
            return None
    return over[0]
