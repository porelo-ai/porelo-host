"""As root on the VM: the memory of a server without an organization, as the kernel holds it, not as a file names it.

usage: memory.py second|refused|repeated|lifted <person>
Every check prints OK or BAD; one BAD ends it with 1."""

import json
import os
import pathlib
import pwd
import subprocess
import sys

COLLECTION = "/usr/share/porelo-host/collection"
CHECK = f"{COLLECTION}/ansible_collections/porelo/host/roles/check/files/porelo-host-check"
UNITS = pathlib.Path("/etc/systemd/system")
KEPT = pathlib.Path("/etc/porelo-host/inventory.json")
CONF = pathlib.Path("/etc/porelo-host/forge.conf")
SECOND = "molsecond"
PEOPLE = 2
# What bounds writes for a unit of its own; the units the host program starts are bounded on every machine.
SHARED = ("user", "machine.slice", "system.slice", "ssh.service")
bad = []


def ok(what, holds, got=""):
    print("OK  " if holds else "BAD ", what, "" if holds else f"got {got}")
    if not holds:
        bad.append(what)


def ran(*argv, **more):
    done = subprocess.run(argv, capture_output=True, text=True, check=False, **more)
    if done.returncode != 0:
        sys.exit(f"BAD  {argv} ended with {done.returncode}: {done.stdout[-2000:]} {done.stderr[-2000:]}")
    return done.stdout


def bound(login):
    """What the kernel lets this login take, in bytes, or max."""
    uid = pwd.getpwnam(login).pw_uid
    return pathlib.Path(f"/sys/fs/cgroup/user.slice/user-{uid}.slice/memory.max").read_text().strip()


def share(forge):
    """What the check's formula gives each of two people here; the kernel keeps whole pages."""
    services = ["porelo-forge", "porelo-runner", "porelo-matrix", "porelo-telemetry"]
    choices = {"installation": "local", "matrix": True, "forge": forge, "people": PEOPLE, "service_accounts": services}
    answer = json.loads(ran("python3", CHECK, "--bounds", "--choices", json.dumps(choices)))
    return str(answer["person_kib"] // 4 * 4096)


def drop_ins():
    """Every drop-in a bound of a person, a service's account or the system stands in, with its text."""
    found = UNITS.glob("*.d/50-porelo-host.conf")
    return {str(path): path.read_text() for path in found if path.parent.name.startswith(SHARED)}


def written():
    """What a refused up must leave as it was."""
    files = {str(path): path.read_text() for path in (KEPT, CONF) if path.exists()}
    return drop_ins() | files


def up(people, features):
    """The collection's own up with the settings the last one kept, but for the number of people."""
    settings = {key: value for key, value in json.loads(KEPT.read_text()).items() if key != "porelo_host_people"}
    settings |= {"porelo_host_inventory_version": 3, "porelo_host_features": features}
    if people is not None:
        settings["porelo_host_people"] = people
    inventory = pathlib.Path("/root/local-up.json")
    inventory.write_text(json.dumps({"all": {"hosts": {"localhost": {}}, "vars": settings}}))
    names = {
        "ANSIBLE_STDOUT_CALLBACK": "porelo.host.lines",
        "ANSIBLE_COLLECTIONS_PATH": COLLECTION,
        # As the root entry does: nothing compiled stays beside the packaged collection.
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    done = subprocess.run(
        ["ansible-playbook", "-c", "local", "-i", str(inventory), "porelo.host.up"],
        env=dict(os.environ, LC_ALL="C.UTF-8", **names),
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    return done, [line["task"] for line in lines if line["state"] == "changed"]


def whole_up(people):
    done, changed = up(people, ["matrix", "forge"])
    if done.returncode != 0:
        said = f"{done.stdout[-4000:]} {done.stderr[-2000:]}"
        sys.exit(f"BAD  up for {people} people ended with {done.returncode}: {said}")
    return changed


def second(person):
    """An account made after up has the bound of the first."""
    ran("useradd", "--create-home", "--shell", "/bin/bash", SECOND)
    for login in (person, SECOND):
        # What Porelo leaves in the home of a person it runs for.
        ran("runuser", "-u", login, "--", "mkdir", "-p", f"{pwd.getpwnam(login).pw_dir}/.config/porelo")
    ran("loginctl", "enable-linger", SECOND)
    ran("systemctl", "start", f"user@{pwd.getpwnam(SECOND).pw_uid}.service")
    wanted = share(forge=False)
    ok("the first account has the share of two people", bound(person) == wanted, (bound(person), wanted))
    ok("the account made after up has the same", bound(SECOND) == wanted, (bound(SECOND), wanted))
    own = bound("porelo-matrix")
    ok("the homeserver's account has a bound of its own", own not in ("max", wanted), own)


def refused(_person):
    """A number below the accounts that are here changes nothing."""
    before = written()
    done, changed = up(1, ["matrix"])
    ok("a number below the accounts is refused", done.returncode != 0 and "porelo_host_people" in done.stdout, done)
    ok("the refused up changed nothing", not changed and written() == before, changed)


def repeated(person):
    """Without a number every bound goes; with it again they come back, and one more up changes nothing."""
    whole_up(None)
    ok("without a number no bound is left", not drop_ins(), sorted(drop_ins()))
    ok("neither person is held", {bound(person), bound(SECOND)} == {"max"}, (bound(person), bound(SECOND)))
    ok("the helpers have no number of people", "people=" not in CONF.read_text(), CONF.read_text())
    whole_up(PEOPLE)
    wanted = share(forge=True)
    ok("with a number both have their share", {bound(person), bound(SECOND)} == {wanted}, (bound(person), wanted))
    ok("the helpers have the number", f"people={PEOPLE}" in CONF.read_text().splitlines(), CONF.read_text())
    changed = whole_up(PEOPLE)
    ok("a second up changes nothing", not changed, changed)
    name = pathlib.Path("/root/local-name-before").read_text().strip()
    ok("the machine's name is as before", ran("hostname").strip() == name, name)


def lifted(person):
    """After the way back no bound is left, in no file and not in the kernel."""
    ok("no bound is left in a file", not drop_ins(), sorted(drop_ins()))
    ok("neither person is held", {bound(person), bound(SECOND)} == {"max"}, (bound(person), bound(SECOND)))
    ran("loginctl", "disable-linger", SECOND)
    ran("systemctl", "stop", f"user@{pwd.getpwnam(SECOND).pw_uid}.service")
    ran("userdel", "--remove", SECOND)


{"second": second, "refused": refused, "repeated": repeated, "lifted": lifted}[sys.argv[1]](sys.argv[2])
sys.exit(1 if bad else 0)
