"""Guard the fixed root command against caller input, code injection and lost run output."""

import fcntl
import importlib.machinery
import importlib.util
import io
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

REPO = Path(__file__).parents[3]
ENTRY = REPO / "packages/porelo-host-collection/installation"
BUILD = REPO / "build/build-collection-deb.py"
LOGIN = pwd.getpwuid(os.getuid()).pw_name
ROOT = (0, True)
ADMIN = (1000, True)
STRANGER = (1000, False)


@pytest.fixture
def entry():
    loader = importlib.machinery.SourceFileLoader("installation", str(ENTRY))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def creation_mask():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


# The stand-in writes its lines as the lines callback does, a plan of its own first.
PLAYBOOK = """#!/usr/bin/python3 -I
import json, os, pathlib, sys
root = pathlib.Path({root!r})
args = sys.argv[1:]
inventory = pathlib.Path(args[args.index('-i') + 1])
(root / 'observed.json').write_text(json.dumps({{
    'args': args, 'env': dict(os.environ), 'cwd': os.getcwd(),
    'stdin': os.readlink('/proc/self/fd/0'), 'input': sys.stdin.read(),
    'inventory': json.loads(inventory.read_text()),
    'inventory_mode': inventory.stat().st_mode & 0o777,
    'directory_mode': inventory.parent.stat().st_mode & 0o777,
    'sid': os.getsid(0), 'pid': os.getpid()}}))
def say(**fields):
    text = json.dumps({{'v': 1, 'at': '2026-12-18T07:00:00.000Z', **fields}}) + '\\n'
    sys.stdout.write(text)
    sys.stdout.flush()
say(state='plan', steps=[{{'task': 'the playbook alone', 'text': 'x'}}])
if True:
{body}
"""


# apt-cache's answer for porelo installed from Porelo's snapshots channel, the default of every test machine.
POLICY = """porelo:
  Installed: 0.5.1~snapshot.80
  Candidate: 0.5.1~snapshot.80
  Version table:
 *** 0.5.1~snapshot.80 500
        500 https://fuinorg.jfrog.io/artifactory/porelo-dist-deb {suites} amd64 Packages
        100 /var/lib/dpkg/status
     0.5.1~snapshot.79 500
        500 https://fuinorg.jfrog.io/artifactory/porelo-dist-deb releases/main amd64 Packages
"""


def policy(machine, text):
    script = machine / "usr/bin/apt-cache"
    script.write_text("#!/usr/bin/python3 -I\nimport sys\nsys.stdout.write(%r)\n" % text)
    script.chmod(0o755)


# apt-get as the entry uses it: it logs each call, answers a simulation from the files beside it, and a real install of
# ansible-core puts the playbook program there, as the package does.
APT = """#!/usr/bin/python3 -I
import json, os, pathlib, shutil, sys
root = pathlib.Path({root!r})
args = sys.argv[1:]
with open(root / 'apt.log', 'a') as log:
    log.write(json.dumps(args) + '\\n')
def names(file):
    return (root / file).read_text().split() if (root / file).exists() else []
if '--simulate' in args:
    if 'autoremove' in args:
        states = next(arg.split('=', 1)[1] for arg in args if arg.startswith('Dir::State::extended_states='))
        shutil.copy(states, root / 'states')
        for name in names('spare'):
            print('Remv ' + name + ' [1]')
    elif 'purge' in args:
        for name in args[args.index('--') + 1:] + names('beyond'):
            print('Purg ' + name + ' [1]')
    else:
        print('Inst python3-yaml (6 Ubuntu [amd64])')
        print('Inst ansible-core (2.20 Ubuntu [all])')
        print('Conf ansible-core (2.20 Ubuntu [all])')
    raise SystemExit(0)
(root / 'var/log').mkdir(exist_ok=True)
with open(root / 'var/log/dpkg.log', 'a') as log:
    log.write('2026-12-18 07:00:00 ' + ('remove' if 'remove' in args else 'install') + ' ' + args[-1]
              + ':amd64 <none> 1\\n')
if args[-1] == 'ansible-core':
    shutil.copy(root / 'ansible-playbook', root / 'usr/bin/ansible-playbook')
if (root / 'apt-fails').exists() and 'update' not in args:
    sys.stderr.write((root / 'apt-fails').read_text())
    raise SystemExit(100)
"""

PROGRAM = "#!/usr/bin/python3 -I\nimport json, pathlib, sys\nroot = pathlib.Path({root!r})\n{body}"
DPKG = """if sys.argv[1] == '--print-architecture':
    print('amd64')
    raise SystemExit(0)
standing = sys.argv[-1] in (root / 'standing').read_text().split()
print('Package: ' + sys.argv[-1])
print('Status: ' + ('install ok installed' if standing else 'deinstall ok config-files'))
"""
# dpkg-query names every package, or the asked ones alone, ending 1 where it does not know one; a name with a state of its
# own stands as name=state.
QUERY = """asked = [name for name in sys.argv[3:] if not name.startswith('-')]
known = dict((text.split('=') + ['installed'])[:2] for text in (root / 'standing').read_text().split())
for name, state in known.items():
    if name in asked or not asked:
        answer = sys.argv[2].removeprefix('-f=').replace('${Package}', name).replace('${db:Status-Status}', state)
        sys.stdout.write(answer.replace('${Architecture}', 'all' if name == 'ansible-core' else 'amd64'))
raise SystemExit(0 if set(asked) <= set(known) else 1)
"""
# Who holds the filter: the file's text, or an exit without an answer where it is empty.
PORELO = """holders = root / 'holders'
text = holders.read_text() if holders.exists() else '[]'
if not text:
    raise SystemExit(69)
print(json.dumps({'version': 1, 'features': [{'feature': sys.argv[3], 'holders': json.loads(text)}]}))
"""


# gVisor's script: status answers the file's text with the file's exit, install and remove write what then stands and log
# their call; a file gvisor-fails makes them end with its exit and words.
GVISOR = """import os
state, action = root / 'gvisor.json', sys.argv[1]
assert sys.argv[2:] == ['--json']
if action == 'status':
    sys.stdout.write(state.read_text())
    raise SystemExit(int((root / 'gvisor-exit').read_text()) if (root / 'gvisor-exit').exists() else 0)
with open(root / 'gvisor.log', 'a') as log:
    log.write(action + '\\n')
if (root / 'gvisor-fails').exists():
    code, words = (root / 'gvisor-fails').read_text().split(' ', 1)
    sys.stderr.write(words)
    raise SystemExit(int(code))
if (root / 'gvisor-lies').exists():
    raise SystemExit(0)
after = {'install': {'state': 'installed', 'release': 'B', 'named': 'B', 'oldest': 'A'},
         'remove': {'state': 'absent', 'named': 'B', 'oldest': 'A'}}[action]
state.write_text(json.dumps({'v': 1, **after}))
print(json.dumps({'v': 1, 'changed': True, 'release': 'B'}))
"""


def program(machine, name, body):
    script = machine / name if "/" in name else machine / "usr/bin" / name
    script.write_text(
        body if body.startswith("#!") else PROGRAM.replace("{root!r}", repr(str(machine)), 1).replace("{body}", body)
    )
    script.chmod(0o755)


def standing(machine, *names):
    """The packages installed; porelo and its filter are there on every machine that has the entry."""
    (machine / "standing").write_text("\n".join(names))


def catalogue():
    """The steps the package carries, read from the real playbooks as its build reads them."""
    loader = importlib.machinery.SourceFileLoader("build_collection_deb", str(BUILD))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return {name: module.steps(REPO / f"playbooks/{name}.yml") for name in ("up", "remove", "down")}


def playbook(machine, body="    say(state='ok', play='Probe', task='echo marker', msg='')"):
    script = machine / "usr/bin/ansible-playbook"
    script.write_text(PLAYBOOK.format(root=str(machine), body=body))
    script.chmod(0o755)


@pytest.fixture
def machine(tmp_path):
    """Use real subprocesses under an imported prefix, never a privileged CLI escape hatch."""
    for name in (
        "usr/bin",
        "etc/porelo-host/features",
        "root",
        "usr/share/porelo-host/collection",
        "usr/share/porelo/setup",
        "var/lib/porelo-host",
    ):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "etc/porelo-host/host.yml").write_text("installation: local\n")
    (tmp_path / "etc/porelo-host/inventory.json").write_text(
        '{"porelo_host_installation":"local","porelo_host_person":"alice"}\n'
    )
    (tmp_path / "var/lib/porelo-host/set-up").write_text("complete\n")
    (tmp_path / "usr/share/porelo-host/steps.json").write_text(json.dumps(catalogue()))
    (tmp_path / "etc/group").write_text("root:x:0:\nporelo-people:x:990:alice\n")
    standing(tmp_path, "porelo", "porelo-message-sluice-filter")
    for name, body in (("dpkg", DPKG), ("dpkg-query", QUERY), ("porelo", PORELO)):
        program(tmp_path, name, body)
    program(tmp_path, "usr/share/porelo/setup/porelo-gvisor.sh", GVISOR)
    gvisor(tmp_path)
    files = tmp_path / "usr/share/porelo-host/collection/ansible_collections/porelo/host/roles/base/files"
    files.mkdir(parents=True)
    shutil.copy(REPO / "roles/base/files/porelo-host-added", files)
    (files / "porelo-host-added").chmod(0o644)
    program(tmp_path, "apt-get", APT.format(root=str(tmp_path)))
    policy(tmp_path, POLICY.format(suites="snapshots/main"))
    for directory in tmp_path.rglob("*"):
        if directory.is_dir():
            directory.chmod(0o755)
    playbook(tmp_path)
    return tmp_path


def ask(entry, machine, argv, identity=ROOT):
    output, errors = io.StringIO(), io.StringIO()
    code = entry.main(argv, root=machine, output=output, errors=errors, identity=lambda: identity)
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    # A moment is no fixed value: every line must carry one, and no other assertion reads it.
    moments = [line.pop("at", "") for line in lines]
    assert all(re.fullmatch(r"[0-9-]{10}T[0-9:]{8}\.[0-9]{3}Z", moment) for moment in moments), output.getvalue()
    return code, lines, errors.getvalue()


def apt(machine):
    """Every call of apt-get that changes something, without the options each one has."""
    log = machine / "apt.log"
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return [call[4:] for call in calls if "--simulate" not in call]


def gvisor(machine, state="absent", code=0, **fields):
    """What gVisor's script answers when asked for its status."""
    (machine / "gvisor.json").write_text(json.dumps({"v": 1, "state": state, "named": "B", "oldest": "A", **fields}))
    (machine / "gvisor-exit").write_text(str(code))


def gvisor_calls(machine):
    """Each call of gVisor's script that changes something."""
    log = machine / "gvisor.log"
    return log.read_text().split() if log.exists() else []


def fresh(machine):
    """A machine with Porelo's package alone: nothing set up, no Ansible."""
    for name in ("etc/porelo-host/host.yml", "etc/porelo-host/inventory.json", "var/lib/porelo-host/set-up"):
        (machine / name).unlink()
    (machine / "usr/bin/ansible-playbook").rename(machine / "ansible-playbook")


def feature(machine, name, state="installed"):
    (machine / f"etc/porelo-host/features/{name}.json").write_text(json.dumps({"feature": name, "state": state}) + "\n")


def added(machine, packages=(), groups=(), members=(), by="porelo-host"):
    """The record's lines, as the program and porelo's setup script write them."""
    things = [{"kind": "package", "name": name} for name in packages]
    things += [{"kind": "group", "name": name} for name in groups]
    things += [{"kind": "member", "group": "porelo-people", "account": name} for name in members]
    path = machine / "var/lib/porelo/added.jsonl"
    path.parent.mkdir(mode=0o755, exist_ok=True)
    with open(path, "a") as record:
        for thing in things:
            record.write(json.dumps({"v": 1, "by": by, **thing}, separators=(",", ":")) + "\n")
    path.chmod(0o644)


def recorded(machine):
    """The names in the record, whoever wrote them."""
    path = machine / "var/lib/porelo/added.jsonl"
    entries = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    return [entry.get("name") or entry["account"] for entry in entries]


def parts(lines):
    return [step["part"] for step in next(line for line in lines if line["state"] == "plan")["steps"]]


def observed(machine):
    return json.loads((machine / "observed.json").read_text())


def unmoment(text):
    line = json.loads(text)
    assert line.pop("at")
    return line


def runs(machine):
    return machine / "var/lib/porelo-host/runs"


def inventory_vars(machine):
    """The run's variables but its process, which is no fixed value."""
    given = observed(machine)["inventory"]["all"]["vars"]
    assert given.pop("porelo_host_run_pid") == os.getpid()
    return given


# An extra argv must never become a root playbook, flag, command or test-prefix override.
@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["echo", "marker"],
        ["full"],
        ["full", "--person", LOGIN],
        ["minimal"],
        ["install"],
        ["install", "unknown"],
        ["install", "matrix", "matrix"],
        ["install", "--check"],
        ["install", "filter", "--unsafe-confirmed"],
        ["install", "matrix", "--with-setup"],
        ["install", "--person", LOGIN],
        ["install", "matrix", "--person"],
        ["install", "matrix", "--person", "root"],
        ["install", "matrix", "--person", "no-such-porelo-login"],
        ["install", "--person", LOGIN, "matrix"],
        ["remove"],
        ["remove", "matrix", "--unsafe-confirmed"],
        ["remove", "--unsafe-confirmed"],
        ["remove", "--with-setup", "--with-setup"],
        ["remove", "matrix", "--person", LOGIN],
        ["--help"],
        ["--root", "/tmp"],
        ["--detach", "--detach", "remove", "matrix"],
        ["--detach", "follow", "a"],
        ["--detach", "plan", "remove", "matrix"],
        ["plan", "plan", "remove", "matrix"],
        ["plan", "follow", "a"],
        ["follow"],
        ["follow", ""],
        ["follow", "../echo-marker"],
        ["follow", "a" * 65],
        ["follow", "echo marker"],
        ["follow", "a", "extra"],
        ["remove", "matrix", "--detach"],
        ["features", "matrix"],
        ["plan", "features"],
        ["--detach", "features"],
    ],
)
def test_invalid_argv_runs_nothing(entry, machine, argv):
    code, lines, errors = ask(entry, machine, argv)
    assert code == 64, errors
    assert not (machine / "observed.json").exists()
    assert not runs(machine).exists() and not (machine / "apt.log").exists()
    assert [line["state"] for line in lines] == ["refused"]


# Without the filter Porelo sends nothing a task writes: the caller confirms its removal, or nothing runs.
def test_filter_removal_without_confirmation_is_refused_with_its_reason(entry, machine):
    code, lines, _unused = ask(entry, machine, ["remove", "filter"])
    assert code == 64
    assert len(lines) == 1 and lines[0]["state"] == "refused" and "--unsafe-confirmed" in lines[0]["msg"]
    assert "sends nothing a task writes" in lines[0]["msg"] and "unchecked" not in lines[0]["msg"]
    assert not (machine / "observed.json").exists()


# Only root changes the machine; plan and follow serve an administrator's own account.
@pytest.mark.parametrize(
    "argv", [["install", "matrix"], ["remove", "matrix"], ["remove", "--with-setup"], ["--detach", "install", "filter"]]
)
@pytest.mark.parametrize("identity", [ADMIN, STRANGER])
def test_a_change_by_any_account_but_root_is_refused(entry, machine, argv, identity):
    code, lines, _unused = ask(entry, machine, argv, identity)
    assert code == 77
    assert [line["state"] for line in lines] == ["refused"]
    assert not (machine / "observed.json").exists()
    assert not runs(machine).exists() and not (machine / "apt.log").exists()


def test_follow_by_an_account_outside_the_administrators_is_refused(entry, machine):
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 0
    code, refused, _unused = ask(entry, machine, ["follow", lines[0]["run"]], STRANGER)
    assert code == 77 and [line["state"] for line in refused] == ["refused"]


def test_follow_by_an_administrator_needs_no_root(entry, machine):
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 0
    code, replay, _unused = ask(entry, machine, ["follow", lines[0]["run"]], ADMIN)
    assert code == 0 and replay[0].pop("now") and replay == lines


# Caller-controlled configuration or plugin paths would run the caller's Python as root.
def test_environment_cwd_and_stdin_are_fixed(entry, machine, monkeypatch):
    for key in (
        "ANSIBLE_CONFIG",
        "ANSIBLE_COLLECTIONS_PATH",
        "PYTHONPATH",
        "LD_PRELOAD",
        "PORELO_HOST_LINES_FILE",
        "PORELO_HOST_PLAN_ONLY",
    ):
        monkeypatch.setenv(key, "/tmp/echo-marker")
    monkeypatch.setenv("PATH", "/tmp/echo-marker")
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, (lines, errors)
    child = observed(machine)
    assert child["stdin"] == "/dev/null" and child["input"] == ""
    assert child["cwd"] == str(machine / "usr/share/porelo-host/collection")
    assert child["env"]["LANG"] == "C.UTF-8"
    assert child["env"]["HOME"] == str(machine / "root")
    assert child["env"]["ANSIBLE_STDOUT_CALLBACK"] == "porelo.host.lines"
    assert child["env"]["ANSIBLE_COLLECTIONS_PATH"] == str(machine / "usr/share/porelo-host/collection")
    assert child["env"]["ANSIBLE_CONFIG"] != "/tmp/echo-marker"
    # What Python would compile beside the plugins no package manager knows: it would outlive the package.
    assert child["env"]["PYTHONDONTWRITEBYTECODE"] == "1"
    for key in ("PYTHONPATH", "LD_PRELOAD", "PORELO_HOST_PLAN_ONLY", "PORELO_HOST_LINES_FILE"):
        assert key not in child["env"]


# A set-up that stopped early kept its channel: the retry goes on with it and asks apt nothing.
def test_a_set_up_run_again_keeps_the_channel_the_first_one_named(entry, machine):
    fresh(machine)
    kept = {"porelo_host_installation": "local", "porelo_host_person": LOGIN, "porelo_host_distribution": "releases"}
    (machine / "etc/porelo-host/inventory.json").write_text(json.dumps(kept))
    policy(machine, "porelo:\n  Installed: 1\n")
    code, lines, errors = ask(entry, machine, ["install", "matrix", "--person", LOGIN])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_distribution"] == "releases"


# Dropped here, the next action would write the host's settings without it and refuse the same large repository again.
def test_a_later_action_keeps_the_bound_of_a_fetch(entry, machine):
    fresh(machine)
    kept = {"porelo_host_installation": "local", "porelo_host_person": LOGIN, "porelo_host_fetch_gigabytes": 25}
    (machine / "etc/porelo-host/inventory.json").write_text(json.dumps(kept))
    code, lines, errors = ask(entry, machine, ["install", "matrix", "--person", LOGIN])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_fetch_gigabytes"] == 25


# apt-cache's answer where apt lists the installed porelo no longer, or never did: only dpkg's own record names it.
UNLISTED = """porelo:
  Installed: 0.5.1~snapshot.70
  Candidate: 0.5.1~snapshot.80
  Version table:
     0.5.1~snapshot.80 500
        500 https://fuinorg.jfrog.io/artifactory/porelo-dist-deb snapshots/main amd64 Packages
     0.5.1~snapshot.79 500
        500 https://fuinorg.jfrog.io/artifactory/porelo-dist-deb {older} amd64 Packages
 *** 0.5.1~snapshot.70 100
        100 /var/lib/dpkg/status
"""


# The channel lists its newest versions alone: a person some versions behind would otherwise get no feature at all.
def test_a_set_up_takes_the_channel_of_the_listed_versions_when_the_installed_one_is_gone(entry, machine):
    fresh(machine)
    policy(machine, UNLISTED.format(older="snapshots/main"))
    code, lines, errors = ask(entry, machine, ["install", "matrix", "--person", LOGIN])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_distribution"] == "snapshots"


# A porelo no channel lists, or that two channels may have brought, names none: the set-up refuses loud, running nothing.
@pytest.mark.parametrize(
    "text",
    [
        "porelo:\n  Installed: 1\n  Version table:\n *** 1 100\n        100 /var/lib/dpkg/status\n",
        POLICY.format(suites="snapshots/main").replace(
            "        100 /var/lib/dpkg/status\n",
            "        500 https://fuinorg.jfrog.io/artifactory/porelo-dist-deb releases/main amd64 Packages\n",
            1,
        ),
        POLICY.format(suites="nightly/main"),
        "",
        UNLISTED.format(older="releases/main"),
        UNLISTED.format(older="nightly/main"),
        UNLISTED.format(older="releases/main").replace("79 500\n        500", "79 -1\n        -1"),
    ],
    ids=["file", "two", "unknown", "nothing", "gone from two", "gone beside an unknown", "gone from two, one barred"],
)
def test_a_set_up_refuses_when_no_channel_of_porelo_can_be_read(entry, machine, text):
    fresh(machine)
    policy(machine, text)
    code, lines, _unused = ask(entry, machine, ["install", "matrix", "--person", LOGIN])
    assert code == 1 and lines[-1]["state"] == "failed" and "channel" in lines[-1]["msg"], lines
    assert not (machine / "observed.json").exists()


def test_missing_porelo_package_refuses_before_ansible(entry, machine):
    standing(machine)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and "porelo" in lines[-1]["msg"]
    assert not (machine / "observed.json").exists()


# An executable, inventory or configuration planted by another account must not reach root execution.
def test_writable_binary_is_refused(entry, machine):
    (machine / "usr/bin/ansible-playbook").chmod(0o777)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and [line["state"] for line in lines] == ["run", "plan", "failed", "end"]
    assert not (machine / "observed.json").exists()


# A safe parent alone does not make a writable nested callback safe to import as root.
@pytest.mark.parametrize("mode", [0o666, 0o664])
def test_writable_packaged_plugin_is_refused(entry, machine, mode):
    plugin = machine / "usr/share/porelo-host/collection/ansible_collections/porelo/host/plugins/callback/lines.py"
    plugin.parent.mkdir(parents=True, mode=0o755)
    for directory in machine.rglob("*"):
        if directory.is_dir():
            directory.chmod(0o755)
    plugin.write_text("# echo marker\n")
    plugin.chmod(mode)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and "Untrusted" in lines[-1]["msg"]
    assert not (machine / "observed.json").exists()


def test_a_link_inside_the_collection_is_refused(entry, machine, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    (machine / "usr/share/porelo-host/collection/planted").symlink_to(elsewhere, target_is_directory=True)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and "Untrusted" in lines[-1]["msg"]
    assert not (machine / "observed.json").exists()


@pytest.mark.parametrize(
    "record",
    [
        '{"feature":"matrix","state":"unknown"}',
        '{"feature":"matrix","state":"installed","extra":1}',
        '{"feature":"forge","state":"installed"}',
    ],
)
def test_unknown_feature_record_is_refused_by_name(entry, machine, record):
    (machine / "etc/porelo-host/features/matrix.json").write_text(record + "\n")
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and "matrix" in lines[-1]["msg"]
    assert not (machine / "observed.json").exists()


# The actual privileged entry must reject test prefixes; importing a function is the sole test seam.
def test_cli_has_no_test_prefix():
    done = subprocess.run(
        [sys.executable, "-I", str(ENTRY), "--root", "/tmp"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 64, done.stderr
    assert json.loads(done.stdout)["state"] == "refused"


# A disconnected window must be able to recover every line and the original outcome.
def test_lines_are_kept_and_follow_replays_them(entry, machine):
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, errors
    first, *middle, last = lines
    assert re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}", first["run"])
    assert first == {
        "v": 1,
        "state": "run",
        "run": first["run"],
        "pid": os.getpid(),
        "start": first["start"],
        "action": ["install", "matrix"],
    }
    assert isinstance(first["start"], int) and first["start"] > 0
    assert [line["state"] for line in middle] == ["plan", "ok"]
    assert last == {"v": 1, "state": "end", "run": first["run"], "exit": 0}
    directory = runs(machine)
    status = directory.stat()
    assert stat.S_IMODE(status.st_mode) == 0o2750 and status.st_gid == os.getegid()
    kept = directory / f"{first['run']}.lines"
    assert [unmoment(line) for line in kept.read_text().splitlines()] == middle + [last]
    assert stat.S_IMODE(kept.stat().st_mode) == 0o640
    assert not list(directory.glob("*.jsonl"))
    followed, replay, errors = ask(entry, machine, ["follow", first["run"]])
    # The machine's own time, by which a reader with another clock reckons how long the run has gone.
    assert re.fullmatch(r"[0-9-]{10}T[0-9:.]{12}Z", replay[0].pop("now"))
    assert followed == 0 and replay == lines, errors


# Every run gets its own lines: an earlier run's file is never written over.
def test_two_runs_have_two_names(entry, machine):
    one = ask(entry, machine, ["install", "matrix"])[1][0]["run"]
    (machine / "observed.json").unlink()
    two = ask(entry, machine, ["install", "matrix"])[1][0]["run"]
    assert one != two


# A runs directory others may read or write would show or let them plant a run's lines.
@pytest.mark.parametrize("mode", [0o755, 0o2770, 0o700])
def test_a_runs_directory_with_another_mode_is_refused(entry, machine, mode):
    directory = runs(machine)
    directory.mkdir(parents=True)
    directory.parent.chmod(0o755)
    directory.parent.parent.chmod(0o755)
    directory.parent.parent.parent.chmod(0o755)
    directory.chmod(mode)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and [line["state"] for line in lines] == ["failed"]
    assert str(directory) in lines[0]["msg"]
    assert not (machine / "observed.json").exists()


# A nested symlink must not redirect a privileged run or its lines into another tree.
def test_a_link_in_the_runs_path_is_refused(entry, machine):
    alternate = machine / "alternate"
    (machine / "var/lib/porelo-host").rename(alternate)
    (machine / "var/lib/porelo-host").symlink_to(alternate, target_is_directory=True)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and lines[-1]["state"] == "failed"
    assert [path.name for path in alternate.iterdir()] == ["set-up"]
    assert not (machine / "observed.json").exists()


# The interface tells a held or unchecked removal from a failure only by the exit code and its lines.
@pytest.mark.parametrize(
    "body, expected",
    [
        ("    say(state='held', feature='kvm', holders=[])\n    raise SystemExit(2)", 75),
        ("    say(state='unchecked', feature='kvm', msg='echo marker')\n    raise SystemExit(2)", 69),
        ("    say(state='waiting', needs=['keys'])\n    raise SystemExit(2)", 1),
        ("    say(state='failed', play='Probe', task='echo marker', msg='')\n    raise SystemExit(2)", 1),
        (
            "    say(state='held', feature='kvm', holders=[])\n"
            "    say(state='failed', play='Probe', task='echo marker', msg='')\n    raise SystemExit(2)",
            1,
        ),
        (
            "    say(state='failed', play='Probe', task='echo marker', msg='')\n"
            "    say(state='held', feature='kvm', holders=[])\n    raise SystemExit(2)",
            75,
        ),
    ],
)
def test_the_exit_code_follows_the_last_stop_line(entry, machine, body, expected):
    playbook(machine, body)
    feature(machine, "kvm")
    code, lines, _unused = ask(entry, machine, ["remove", "kvm"])
    assert code == expected
    assert lines[-1] == {"v": 1, "state": "end", "run": lines[0]["run"], "exit": expected}
    assert ask(entry, machine, ["follow", lines[0]["run"]])[0] == expected


# A program failing before its callback starts must still name the failed step, and the run must still end.
def test_a_failure_without_a_line_is_named_and_kept(entry, machine):
    script = machine / "usr/bin/ansible-playbook"
    script.write_text("#!/usr/bin/python3 -I\nraise SystemExit(4)\n")
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1
    assert [line["state"] for line in lines] == ["run", "plan", "failed", "end"]
    assert "ansible-playbook" in lines[2]["msg"] and lines[3]["exit"] == 1
    kept = runs(machine) / f"{lines[0]['run']}.lines"
    assert stat.S_IMODE(kept.stat().st_mode) == 0o640
    replay = ask(entry, machine, ["follow", lines[0]["run"]])[1]
    assert replay[0].pop("now") and replay == lines


# Public lines must not carry text or invalid protocol output from the child.
def test_invalid_child_output_is_not_forwarded(entry, machine):
    script = machine / "usr/bin/ansible-playbook"
    script.write_text("#!/usr/bin/python3 -I\nprint('echo marker')\n")
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert [line["state"] for line in lines] == ["run", "plan", "end"] and code == 0


# Detach must survive closure of its initiating connection and expose only a durable run name.
def test_detach_uses_its_own_session_and_follow_waits_for_the_end(entry, machine):
    slow = "    import time\n    time.sleep(0.5)\n    say(state='ok', play='Probe', task='echo marker', msg='')"
    playbook(machine, slow)
    code, first, errors = ask(entry, machine, ["--detach", "install", "matrix"])
    assert code == 0 and len(first) == 1 and first[0]["state"] == "run", errors
    assert first[0]["pid"] != os.getpid()
    code, lines, errors = ask(entry, machine, ["follow", first[0]["run"]])
    assert code == 0, (lines, errors)
    assert lines[0].pop("now") and lines[0] == first[0]
    assert [line["state"] for line in lines[1:]] == ["plan", "ok", "end"]
    assert observed(machine)["sid"] != os.getsid(0)


# A run whose process is gone without an end line was cut off, by a restart for one; it must not hang a window.
@pytest.mark.parametrize("tail", ["", '{"v": 1, "state": "o'])
def test_follow_of_a_run_whose_process_is_gone_says_lost(entry, machine, tail):
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 0
    run = lines[0]["run"]
    record = runs(machine) / f"{run}.run"
    record.write_text(json.dumps({**lines[0], "at": entry.now(), "start": lines[0]["start"] + 1}) + "\n")
    kept = runs(machine) / f"{run}.lines"
    kept.write_text("".join(json.dumps({**line, "at": entry.now()}) + "\n" for line in lines[1:-1]) + tail)
    started = time.monotonic()
    code, replay, _unused = ask(entry, machine, ["follow", run])
    assert code == 1
    assert replay[0].pop("now")
    assert replay[:-1] == [{**lines[0], "start": lines[0]["start"] + 1}] + lines[1:-1]
    assert replay[-1] == {"v": 1, "state": "lost", "run": run}
    assert time.monotonic() - started < 1


def test_follow_of_an_unknown_run_fails(entry, machine):
    code, lines, _unused = ask(entry, machine, ["follow", "20261213T080600Z-3f9a1c0b"])
    assert code == 1 and [line["state"] for line in lines] == ["failed"]


def keep(machine, settings):
    (machine / "etc/porelo-host/inventory.json").write_text(json.dumps(settings) + "\n")
    (machine / "etc/porelo-host/inventory.json").chmod(0o644)


def test_a_host_action_starts_from_the_settings_up_kept(entry, machine):
    (machine / "etc/porelo-host/host.yml").write_text("installation: host\n")
    pool = {"systems": ["ubuntu"], "accounts": 2}
    keep(
        machine,
        {
            "porelo_host_installation": "host",
            "porelo_host_name": "spare",
            "porelo_host_vm_pool": pool,
            "forge_runner_capacity": 3,
            "porelo_host_limits_polling": 2.5,
        },
    )
    code, lines, errors = ask(entry, machine, ["install", "forge", "kvm", "vm-pool"])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine) == {
        "porelo_host_inventory_version": 3,
        "porelo_host_installation": "host",
        "porelo_host_name": "spare",
        "porelo_host_vm_pool": pool,
        "forge_runner_capacity": 3,
        "porelo_host_limits_polling": 2.5,
        "porelo_host_features": ["forge", "kvm", "vm-pool", "filter"],
        "porelo_host_changing": ["forge", "kvm", "vm-pool"],
        "porelo_host_set_up": False,
    }
    # The host's summary is written last, as a step of the last feature.
    assert parts(lines) == ["kvm", "forge", "vm-pool", "vm-pool"]


# The pool's settings without vm-pool among the features would stop up, so they stay behind until it is asked.
def test_a_kept_pool_is_left_out_when_the_pool_is_not_installed(entry, machine):
    keep(
        machine,
        {
            "porelo_host_installation": "local",
            "porelo_host_person": "alice",
            "porelo_host_vm_pool": {"systems": ["ubuntu"], "accounts": 1},
        },
    )
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, (lines, errors)
    assert "porelo_host_vm_pool" not in inventory_vars(machine)


@pytest.mark.parametrize(
    "settings, word",
    [
        ({"porelo_host_person": "alice", "porelo_host_secret": "echo marker"}, "unknown key: porelo_host_secret"),
        ({"porelo_host_installation": "host", "porelo_host_person": "alice"}, "names installation host"),
        ([], "holds no object"),
    ],
)
def test_kept_settings_it_cannot_trust_are_refused(entry, machine, settings, word):
    keep(machine, settings)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and word in lines[-1]["msg"], lines
    assert not (machine / "observed.json").exists()


def test_kept_settings_another_account_may_write_are_refused(entry, machine):
    keep(machine, {"porelo_host_installation": "local", "porelo_host_person": "alice"})
    (machine / "etc/porelo-host/inventory.json").chmod(0o666)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and not (machine / "observed.json").exists()


# The playbooks and the Matrix gate take lower-case logins alone: refused here, before ansible-core comes for nothing.
def test_a_login_the_playbooks_refuse_is_refused_before_anything_changes(entry, machine, monkeypatch):
    import types

    monkeypatch.setattr(
        entry.pwd, "getpwnam", lambda name: types.SimpleNamespace(pw_uid=1000, pw_dir="/home/echo-marker")
    )
    fresh(machine)
    code, lines, _unused = ask(entry, machine, ["install", "matrix", "--person", "Example.Person"])
    assert code == 64 and [line["state"] for line in lines] == ["refused"]
    assert apt(machine) == []


# Two changes started together would each read the installation before the other changed it: the second waits.
def test_a_second_change_waits_for_the_first_before_it_reads_the_installation(entry, machine):
    import fcntl
    import threading

    (machine / "run/porelo-host").mkdir(parents=True, mode=0o755)
    lock = machine / "run/porelo-host/installation.lock"
    held = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX)
    records = machine / "etc/porelo-host/features"

    def first_change_ends():
        time.sleep(0.5)
        (records / "forge.json").write_text('{"feature":"forge","state":"installed"}\n')
        os.close(held)

    threading.Thread(target=first_change_ends).start()
    code, lines, errors = ask(entry, machine, ["install", "kvm"])
    assert code == 0, (lines, errors)
    assert lines[0] == {
        "v": 1,
        "state": "note",
        "msg": "waiting for another change of this machine's installation to end",
    }
    assert inventory_vars(machine)["porelo_host_features"] == ["forge", "kvm", "filter"]


# The caller's mask never reaches what root makes.
def test_the_entry_makes_its_files_with_its_own_mask(entry, machine):
    os.umask(0)
    code, lines, errors = ask(entry, machine, ["install", "kvm"])
    assert code == 0, (lines, errors)
    mask = os.umask(0o022)
    assert mask == 0o022


@pytest.mark.parametrize("value", [True, 0.0, "0"])
def test_follow_takes_only_a_whole_number_for_the_run_s_exit(entry, machine, value):
    code, lines, errors = ask(entry, machine, ["install", "kvm"])
    run = next(item["run"] for item in lines if item.get("state") == "run")
    kept = runs(machine) / f"{run}.lines"
    text = kept.read_text().splitlines()
    end = json.loads(text[-1])
    assert end["state"] == "end"
    kept.write_text("\n".join(text[:-1] + [json.dumps(end | {"exit": value})]) + "\n")
    code, lines, errors = ask(entry, machine, ["follow", run])
    assert code == 1 and not isinstance(code, bool), (lines, errors)


def test_a_collection_folder_it_cannot_read_is_refused(entry, machine):
    hidden = machine / "usr/share/porelo-host/collection/hidden"
    hidden.mkdir()
    hidden.chmod(0o000)
    try:
        code, lines, errors = ask(entry, machine, ["install", "kvm"])
    finally:
        hidden.chmod(0o755)
    assert code == 1 and "hidden" in lines[-1]["msg"], (lines, errors)
    assert not (machine / "observed.json").exists()


# Each step the set-up takes again on a machine set up already could change what the person has set since.
def test_an_install_on_a_set_up_machine_changes_the_asked_feature_alone(entry, machine):
    feature(machine, "matrix")
    code, lines, errors = ask(entry, machine, ["install", "forge"])
    assert code == 0, (lines, errors)
    assert parts(lines) == ["forge"]
    child = observed(machine)
    assert child["inventory_mode"] == 0o600 and child["directory_mode"] == 0o700
    assert child["args"][:3] == ["-c", "local", "-i"] and child["args"][-1] == "porelo.host.up"
    assert "--extra-vars" not in child["args"] and "-e" not in child["args"]
    assert inventory_vars(machine) == {
        "porelo_host_inventory_version": 3,
        "porelo_host_installation": "local",
        "porelo_host_person": "alice",
        "porelo_host_features": ["matrix", "forge", "filter"],
        "porelo_host_changing": ["forge"],
        "porelo_host_set_up": False,
    }
    assert apt(machine) == []


# Without its first step no playbook could run; without its record the way back would leave it standing.
def test_the_first_feature_brings_ansible_and_the_set_up_for_the_person(entry, machine):
    fresh(machine)
    policy(machine, POLICY.format(suites="releases/main"))
    code, lines, errors = ask(entry, machine, ["install", "matrix", "--person", LOGIN])
    assert code == 0, (lines, errors)
    plan = next(line for line in lines if line["state"] == "plan")["steps"]
    assert plan[0]["task"] == "Install ansible-core" and parts(lines)[:-1] == ["setup"] * (len(plan) - 1)
    assert parts(lines)[-1] == "matrix" and len({step["task"] for step in plan}) == len(plan)
    assert [call[0] for call in apt(machine)] == ["update", "--no-install-recommends"]
    assert sorted(recorded(machine)) == ["ansible-core", "python3-yaml"]
    assert {"state": "output", "task": "Install ansible-core", "text": "install ansible-core", "v": 1} in lines
    assert {"state": "step", "task": "Install ansible-core", "result": "done", "v": 1} in lines
    assert inventory_vars(machine) == {
        "porelo_host_inventory_version": 3,
        "porelo_host_installation": "local",
        "porelo_host_person": LOGIN,
        "porelo_host_features": ["matrix", "filter"],
        "porelo_host_changing": ["matrix"],
        "porelo_host_set_up": True,
        "porelo_host_distribution": "releases",
    }


# A plan is asked without rights and before anything stands: it needs no Ansible and leaves nothing behind.
@pytest.mark.parametrize("identity", [ADMIN, STRANGER, ROOT])
def test_plan_needs_no_ansible_and_changes_nothing(entry, machine, identity):
    fresh(machine)
    code, lines, errors = ask(entry, machine, ["plan", "install", "matrix", "--person", LOGIN], identity)
    assert code == 0, (lines, errors)
    assert [line["state"] for line in lines] == ["plan"] and parts(lines)[-1] == "matrix"
    assert not runs(machine).exists() and not (machine / "run").exists() and not (machine / "apt.log").exists()


# A set-up that stopped halfway has the host's file but not its mark: taken for complete, the rest would never come.
def test_a_set_up_that_stopped_halfway_is_run_again(entry, machine):
    (machine / "var/lib/porelo-host/set-up").unlink()
    assert ask(entry, machine, ["install", "matrix"])[0] == 64
    keep(machine, {"porelo_host_installation": "local", "porelo_host_person": LOGIN})
    code, lines, errors = ask(entry, machine, ["install", "matrix", "--person", LOGIN])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_set_up"] is True and "setup" in parts(lines)


# The installation is one person's: another login would put a second one into the gate's group.
def test_another_person_is_refused_and_a_host_takes_none(entry, machine):
    code, lines, _unused = ask(entry, machine, ["install", "matrix", "--person", LOGIN])
    assert code == 1 and [line["state"] for line in lines] == ["failed"] and "alice" in lines[0]["msg"]
    (machine / "etc/porelo-host/host.yml").write_text("installation: host\n")
    keep(machine, {"porelo_host_installation": "host", "porelo_host_name": "spare"})
    code, lines, _unused = ask(entry, machine, ["plan", "install", "matrix", "--person", LOGIN])
    assert code == 64 and [line["state"] for line in lines] == ["refused"]
    assert not (machine / "observed.json").exists()


def test_a_host_without_its_kept_name_is_refused_by_name(entry, machine):
    (machine / "etc/porelo-host/host.yml").write_text("installation: host\n")
    keep(machine, {"porelo_host_installation": "host"})
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and "porelo_host_name" in lines[-1]["msg"], lines
    assert not (machine / "observed.json").exists()


def test_the_pool_brings_what_it_needs_and_says_the_size_it_takes(entry, machine):
    feature(machine, "forge")
    code, lines, errors = ask(entry, machine, ["install", "vm-pool"])
    assert code == 0, (lines, errors)
    assert parts(lines) == ["kvm", "vm-pool"]
    assert inventory_vars(machine)["porelo_host_vm_pool"] == {"systems": ["ubuntu"], "accounts": 1}
    assert inventory_vars(machine)["porelo_host_changing"] == ["kvm", "vm-pool"]
    assert [line for line in lines if line["state"] == "note" and "one Ubuntu virtual machine" in line["msg"]]


# A partial vm-pool still has virtual machines on KVM and the forge: what it stands on must not go beneath it.
@pytest.mark.parametrize("state", ["installed", "installing", "removing"])
@pytest.mark.parametrize("argv", [["forge"], ["kvm"], ["forge", "--with-setup"], ["--with-setup"]])
def test_what_another_feature_needs_is_not_taken_out(entry, machine, argv, state):
    for name in ("forge", "kvm"):
        feature(machine, name)
    feature(machine, "vm-pool", state)
    for call in (["plan", "remove"], ["remove"]):
        code, lines, _unused = ask(entry, machine, [*call, *argv])
        assert code == 1 and [line["state"] for line in lines] == ["failed"] and "vm-pool" in lines[0]["msg"]
    assert not (machine / "observed.json").exists()


def test_a_host_s_set_up_never_goes_with_a_feature(entry, machine):
    (machine / "etc/porelo-host/host.yml").write_text("installation: host\n")
    keep(machine, {"porelo_host_installation": "host", "porelo_host_name": "spare"})
    feature(machine, "matrix")
    added(machine, packages=["podman"])
    (machine / "spare").write_text("podman")
    for call in (["plan", "remove"], ["remove"]):
        code, lines, _unused = ask(entry, machine, [*call, "matrix", "--with-setup"])
        assert code == 64 and lines == [{"v": 1, "state": "refused", "msg": entry.HOST_SETUP}]
    code, lines, _unused = ask(entry, machine, ["plan", "remove", "matrix"])
    assert code == 0 and [line["state"] for line in lines] == ["plan"]


# What the person's own packages need meanwhile, and what stood before Porelo, must never be offered or taken out.
def test_the_last_feature_s_plan_names_only_what_porelo_added_and_nothing_needs(entry, machine, monkeypatch):
    import types

    feature(machine, "matrix")
    feature(machine, "kvm")
    standing(machine, "porelo", "podman", "jq", "ansible-core", "porelo-message-sluice-filter")
    added(machine, packages=["podman", "jq", "ansible-core", "porelo"], groups=["porelo-people"], members=["alice"])
    # apt names jq for nobody: a package of the person's needs it. orphan stood unneeded before Porelo came.
    (machine / "spare").write_text("podman ansible-core orphan")
    monkeypatch.setattr(entry.grp, "getgrnam", lambda name: types.SimpleNamespace(gr_mem=["alice", "bob"]))
    code, lines, errors = ask(entry, machine, ["plan", "remove", "matrix"], ADMIN)
    assert code == 0 and [line["state"] for line in lines] == ["plan"], (lines, errors)
    code, lines, errors = ask(entry, machine, ["plan", "remove", "matrix", "kvm"], ADMIN)
    assert code == 0 and [line["state"] for line in lines] == ["plan", "unneeded"], (lines, errors)
    found = lines[1]
    assert found.pop("msg") and found == {
        "v": 1,
        "state": "unneeded",
        "packages": ["ansible-core", "podman"],
        "groups": ["porelo-people"],
        "people": ["alice"],
    }
    states = (machine / "states").read_text()
    assert re.findall(r"Package: (\S+)\nArchitecture: (\S+)", states) == [
        ("podman", "amd64"),
        ("jq", "amd64"),
        ("ansible-core", "amd64"),
    ]


# The packages go after the playbook, which Ansible, one of them, runs; what is left then is forgotten last.
def test_the_set_up_goes_after_its_last_feature_and_takes_its_packages_last(entry, machine):
    feature(machine, "matrix")
    standing(machine, "porelo", "podman", "ansible-core")
    added(machine, packages=["podman", "ansible-core"])
    (machine / "spare").write_text("podman ansible-core")
    code, lines, errors = ask(entry, machine, ["remove", "matrix", "--with-setup"])
    assert code == 0, (lines, errors)
    assert parts(lines) == ["matrix", "matrix", "setup", "setup"]
    variables = inventory_vars(machine)
    assert variables["porelo_host_features"] == ["matrix"] and variables["porelo_host_take_set_up"] is True
    assert apt(machine) == [["-o", "APT::Get::AutomaticRemove=false", "purge", "--", "ansible-core", "podman"]]
    assert not (machine / "var/lib/porelo-host/set-up").exists()


def test_taking_the_packages_out_stops_when_apt_would_take_another_one_too(entry, machine):
    standing(machine, "porelo", "podman")
    added(machine, packages=["podman"])
    (machine / "spare").write_text("podman")
    (machine / "beyond").write_text("distrobox")
    code, lines, _unused = ask(entry, machine, ["remove", "--with-setup"])
    assert code == 1 and "distrobox" in "".join(line.get("msg", "") for line in lines), lines
    assert apt(machine) == [] and recorded(machine) == ["podman"]


# A set-up cut off after Ansible came has nothing a playbook could take, and names no person yet.
def test_a_set_up_that_only_brought_ansible_is_taken_back_without_a_playbook(entry, machine):
    fresh(machine)
    standing(machine, "porelo", "ansible-core")
    added(machine, packages=["ansible-core"])
    (machine / "spare").write_text("ansible-core")
    code, lines, errors = ask(entry, machine, ["remove", "--with-setup"])
    assert code == 0 and parts(lines) == ["setup"], (lines, errors)
    assert apt(machine)[-1][-1] == "ansible-core" and not (machine / "observed.json").exists()


# A name read from a record reaches apt as an argument.
def test_a_record_with_a_name_that_is_no_package_is_refused(entry, machine):
    added(machine, packages=["--allow-echo-marker"])
    code, lines, _unused = ask(entry, machine, ["remove", "--with-setup"])
    assert code == 1 and "no name of one" in "".join(line.get("msg", "") for line in lines), lines
    assert apt(machine) == []


def test_removing_an_absent_feature_says_so_and_runs_nothing(entry, machine):
    code, lines, errors = ask(entry, machine, ["remove", "kvm"])
    assert code == 0, (lines, errors)
    assert [line["state"] for line in lines] == ["run", "note", "plan", "end"] and parts(lines) == []
    assert not (machine / "observed.json").exists()


# The filter needs neither the set-up nor Ansible, and leaves neither behind.
def test_the_filter_comes_and_goes_on_a_machine_that_is_not_set_up(entry, machine):
    fresh(machine)
    standing(machine, "porelo")
    code, lines, errors = ask(entry, machine, ["install", "filter"])
    assert code == 0 and parts(lines) == ["filter"], (lines, errors)
    assert apt(machine) == [
        ["update", "-o", "APT::Update::Error-Mode=any"],
        ["install", "porelo-message-sluice-filter"],
    ]
    standing(machine, "porelo", "porelo-message-sluice-filter")
    code, lines, errors = ask(entry, machine, ["remove", "filter", "--unsafe-confirmed"])
    assert code == 0 and parts(lines) == ["filter"], (lines, errors)
    assert apt(machine)[-1] == ["remove", "porelo-message-sluice-filter"]
    assert not (machine / "observed.json").exists() and recorded(machine) == []


# Porelo would send no more of a task's messages the moment its filter goes: nothing changes while one holds it.
def test_a_held_filter_stops_the_removal_before_any_feature_goes(entry, machine):
    feature(machine, "matrix")
    (machine / "holders").write_text('[{"holder":"porelod","pid":4242}]')
    code, lines, _unused = ask(entry, machine, ["remove", "filter", "matrix", "--unsafe-confirmed"])
    assert code == 75
    assert lines[-2] == {
        "v": 1,
        "state": "held",
        "feature": "filter",
        "holders": [{"holder": "porelod", "pid": 4242}],
    }
    assert apt(machine) == [] and not (machine / "observed.json").exists()


def test_a_filter_whose_hook_cannot_tell_its_holders_is_unchecked(entry, machine):
    (machine / "apt-fails").write_text("subprocess returned error exit status 69\n")
    code, lines, _unused = ask(entry, machine, ["remove", "filter", "--unsafe-confirmed"])
    assert code == 69 and [line["state"] for line in lines][-3:] == ["unchecked", "step", "end"], lines
    assert lines[-2]["result"] == "failed"


# apt's own words are all the person has to go by when the first step fails.
def test_a_failed_apt_says_why_and_no_playbook_runs(entry, machine):
    fresh(machine)
    (machine / "apt-fails").write_text("E: echo marker\n")
    code, lines, _unused = ask(entry, machine, ["install", "matrix", "--person", LOGIN])
    assert code == 1 and "E: echo marker" in "".join(line.get("msg", "") for line in lines), lines
    assert not (machine / "observed.json").exists()


# The window goes by the plan it was given: a playbook's own plan beside it would name another number of steps.
@pytest.mark.parametrize("pause", ["0.5", "0"])
def test_a_run_has_one_plan_and_shows_dpkg_s_work_as_the_running_step_s(entry, machine, pause):
    log = machine / "var/log/dpkg.log"
    log.parent.mkdir(mode=0o755)
    log.write_text("2026-12-18 06:00:00 install before:amd64 <none> 1\n")
    step = next(step for step in catalogue()["up"] if step["part"] == "matrix")
    playbook(
        machine,
        "    say(state='started', play='p', msg='', task='another part', text='x', seconds=1, part='kvm')\n"
        "    say(state='step', task='another part', result='skipped')\n"
        f"    say(state='started', play='p', msg='', **{step!r})\n"
        f"    open({str(log)!r}, 'a').write('2026-12-18 07:00:00 configure podman:amd64 5 <none>\\n')\n"
        "    import time\n    time.sleep(" + pause + ")\n"
        f"    say(state='step', task={step['task']!r}, result='done')",
    )
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, (lines, errors)
    assert [line["state"] for line in lines] == ["run", "plan", "started", "started", "output", "step", "end"], lines
    # A step of another part, which Ansible only skips, is none of this run's.
    assert "text" not in lines[2] and lines[3]["text"] == step["text"]
    assert lines[4] == {"v": 1, "state": "output", "task": step["task"], "text": "configure podman"}


# The playbook has ended before the entry reads anything, as on a loaded machine; log_first has dpkg's log read before the
# playbook's lines.
@pytest.mark.parametrize("log_first", [False, True])
def test_a_step_read_from_start_to_end_at_once_keeps_its_output(entry, machine, monkeypatch, log_first):
    log = machine / "var/log/dpkg.log"
    log.parent.mkdir(mode=0o755)
    log.write_text("")
    step = next(step for step in catalogue()["up"] if step["part"] == "matrix")
    playbook(
        machine,
        f"    say(state='started', play='p', msg='', **{step!r})\n"
        f"    open({str(log)!r}, 'a').write('2026-12-18 07:00:00 configure podman:amd64 5 <none>\\n')\n"
        f"    say(state='step', task={step['task']!r}, result='done')",
    )
    follow, ready = entry.Installation.follow_child, entry.select.select
    unread = [log_first]

    def after_its_end(self, child, *rest):
        if str(child.args[0]).endswith("ansible-playbook"):
            os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
            monkeypatch.setattr(
                entry.select, "select", lambda *wanted: ([], [], []) if unread and unread.pop() else ready(*wanted)
            )
        return follow(self, child, *rest)

    monkeypatch.setattr(entry.Installation, "follow_child", after_its_end)
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, (lines, errors)
    assert [line["state"] for line in lines] == ["run", "plan", "started", "output", "step", "end"], lines
    assert lines[3] == {"v": 1, "state": "output", "task": step["task"], "text": "configure podman"}


# What cannot be checked is never taken out, and neither is anything named beside it.
def test_a_filter_whose_holders_cannot_be_read_keeps_the_features_named_beside_it(entry, machine):
    feature(machine, "matrix")
    (machine / "holders").write_text("")
    code, lines, _unused = ask(entry, machine, ["remove", "matrix", "filter", "--unsafe-confirmed"])
    assert code == 69 and "unchecked" in [line["state"] for line in lines], lines
    assert not (machine / "observed.json").exists() and apt(machine) == []


# A package run cut off leaves the filter half there: called absent, it would stay so for ever.
def test_a_filter_left_half_installed_is_taken_out(entry, machine):
    standing(machine, "porelo", "porelo-message-sluice-filter=half-configured")
    code, lines, errors = ask(entry, machine, ["remove", "filter", "--unsafe-confirmed"])
    assert code == 0, (lines, errors)
    assert apt(machine)[-1][-2:] == ["remove", "porelo-message-sluice-filter"]


# With the features gone and the packages refused, half of the set-up would stand: refused before the first change.
def test_packages_that_cannot_go_alone_stop_the_way_back_before_its_first_change(entry, machine):
    feature(machine, "matrix")
    added(machine, packages=["podman"])
    (machine / "spare").write_text("podman")
    standing(machine, "porelo", "podman")
    (machine / "beyond").write_text("distrobox")
    code, lines, _unused = ask(entry, machine, ["remove", "matrix", "--with-setup"])
    assert code == 1 and any("distrobox" in line.get("msg", "") for line in lines)
    assert not (machine / "observed.json").exists()


def test_a_record_cut_short_or_of_another_form_stops_the_entry_and_names_the_line(entry, machine):
    added(machine, packages=["podman"])
    path = machine / "var/lib/porelo/added.jsonl"
    good = path.read_text()
    for text, words in ((good + '{"v":1', "cut short"), (good + '{"v":2}\n', "line 2")):
        path.write_text(text)
        code, lines, _unused = ask(entry, machine, ["remove", "--with-setup"])
        assert code == 1 and any(words in line.get("msg", "") for line in lines), lines
        assert apt(machine) == [] and path.read_text() == text


# What a package of the person's needs meanwhile stays, and so does its line: taking Porelo off names it then.
def test_the_way_back_forgets_only_what_is_gone_and_leaves_the_script_s_lines(entry, machine):
    standing(machine, "porelo", "jq")
    added(machine, packages=["podman", "jq"])
    added(machine, packages=["podman"], by="porelo-setup")
    code, lines, errors = ask(entry, machine, ["remove", "--with-setup"])
    assert code == 0, (lines, errors)
    assert recorded(machine) == ["jq", "podman"]
    (machine / "etc/porelo-host/host.yml").unlink()
    (machine / "etc/porelo-host/inventory.json").unlink()
    code, lines, errors = ask(entry, machine, ["remove", "--with-setup"])
    assert code == 0 and any("Nothing of the set-up stands" in line.get("msg", "") for line in lines), (lines, errors)


# A host up between two steps of the entry would change what the entry has read: one lock covers the whole run, and the
# playbook it starts holds the same one.
def test_a_playbook_inherits_the_lock_its_run_holds(entry, machine):
    playbook(
        machine,
        """    import fcntl
    held = os.fstat(int(os.environ['PORELO_HOST_LOCK']))
    path = root / 'run/porelo-host/installation.lock'
    other = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        free = True
    except BlockingIOError:
        free = False
    (root / 'lock.json').write_text(json.dumps([os.path.samestat(held, path.stat()), free]))""",
    )
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, (lines, errors)
    assert json.loads((machine / "lock.json").read_text()) == [True, False]
    assert inventory_vars(machine)["porelo_host_changing"] == ["matrix"]


def test_the_steps_of_one_feature_stand_together_in_the_plan(entry, machine):
    for name in ("matrix", "forge"):
        feature(machine, name)
    _unused, lines, _errors = ask(entry, machine, ["plan", "remove", "matrix", "forge"])
    assert parts(lines) == ["forge", "forge", "matrix"]


KVM = ("qemu-system-x86", "libvirt-daemon-system", "libvirt-clients")


def kvm(machine, *packages):
    """KVM's packages as a person installed them, with libvirt on at every boot and the processor's virtualization."""
    standing(machine, "porelo", "porelo-message-sluice-filter", *packages)
    put(machine, "etc/systemd/system/multi-user.target.wants/libvirtd.service")
    put(machine, "dev/kvm")


def put(machine, name, text=""):
    path = machine / name
    for directory in reversed([path.parent, *path.parent.parents]):
        if machine in directory.parents and not directory.exists():
            directory.mkdir(mode=0o755)
    path.write_text(text)
    return path


def person(machine):
    """The installation is the login's that runs the tests, whose home lies under the machine's root."""
    (machine / "etc/porelo-host/inventory.json").write_text(
        json.dumps({"porelo_host_installation": "local", "porelo_host_person": LOGIN})
    )
    return machine / pwd.getpwnam(LOGIN).pw_dir.lstrip("/")


def server(machine):
    """A homeserver of Porelo's package in the person's own account, with its database."""
    home = person(machine).relative_to(machine)
    put(machine, f"{home}/.local/share/containers/storage/volumes/porelo-matrix-homeserver/_data/echo-marker")


def state(entry, machine, name):
    code, lines, errors = ask(entry, machine, ["features"], STRANGER)
    assert code == 0 and len(lines) == 1, (lines, errors)
    assert [item["feature"] for item in lines[0]["features"]] == [
        "matrix",
        "forge",
        "kvm",
        "vm-pool",
        "filter",
        "gvisor",
    ]
    return next(item for item in lines[0]["features"] if item["feature"] == name)


def notes(lines):
    return [line["msg"] for line in lines if line["state"] == "note"]


def stood(machine, name):
    path = machine / f"var/lib/porelo-host/before/{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


# A window that offers to install what stands, or to take out what Porelo did not bring, harms the person's machine.
def test_kvm_that_stands_without_porelo_reads_installed_and_before(entry, machine):
    assert state(entry, machine, "kvm") == {"feature": "kvm", "state": "absent", "before": False, "missing": []}
    kvm(machine, *KVM)
    assert state(entry, machine, "kvm") == {"feature": "kvm", "state": "installed", "before": True, "missing": []}


def test_kvm_in_part_names_what_is_missing(entry, machine):
    standing(machine, "porelo", "qemu-system-x86")
    item = state(entry, machine, "kvm")
    assert item["state"] == "partial" and item["before"] is False and "stopped" not in item
    assert len(item["missing"]) == 4 and not any("qemu" in words for words in item["missing"])


# The processor's virtualization is on nearly every machine: alone it is no KVM.
def test_the_kvm_device_alone_is_no_feature(entry, machine):
    put(machine, "dev/kvm")
    assert state(entry, machine, "kvm")["state"] == "absent"


# KVM taken out leaves its packages until the set-up goes: the set-up's own are no part that stood before.
def test_packages_the_set_up_added_are_no_sign_of_a_feature(entry, machine):
    standing(machine, "porelo", *KVM)
    added(machine, packages=KVM)
    assert state(entry, machine, "kvm")["state"] == "absent"


def test_features_needs_no_set_up_and_no_ansible(entry, machine):
    fresh(machine)
    code, lines, _unused = ask(entry, machine, ["features"], STRANGER)
    assert code == 0 and lines[0]["kind"] == "minimal" and lines[0]["setup"] == "absent"
    assert [item["state"] for item in lines[0]["features"]] == ["absent"] * 4 + ["installed", "absent"]
    assert not (machine / "observed.json").exists() and not runs(machine).exists()


# An absent feature is installed over; one that cannot be read must never look absent.
def test_a_record_that_cannot_be_read_gives_unread_for_its_feature_alone(entry, machine):
    feature(machine, "forge")
    (machine / "etc/porelo-host/features/matrix.json").write_text("echo marker")
    item = state(entry, machine, "matrix")
    assert item["state"] == "unread" and item["msg"]
    assert state(entry, machine, "forge")["state"] == "installed"


@pytest.mark.parametrize("record", ["installing", "removing"])
def test_a_begun_change_reads_running_under_the_lock_and_stopped_without_it(entry, machine, record):
    feature(machine, "matrix", record)
    item = state(entry, machine, "matrix")
    assert item["state"] == "partial" and item["stopped"] == record
    with put(machine, "run/porelo-host/installation.lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert state(entry, machine, "matrix")["state"] == record


def test_installing_and_removing_kvm_that_stood_before_changes_nothing(entry, machine):
    kvm(machine, *KVM)
    for action in ("install", "remove"):
        code, lines, errors = ask(entry, machine, [action, "kvm"])
        assert code == 0, (lines, errors)
        assert len(notes(lines)) == 1 and "before Porelo" in notes(lines)[0]
        assert parts(lines) == [] and lines[-1]["state"] == "end"
    assert not (machine / "observed.json").exists() and apt(machine) == []


# The VM pool needs KVM's lock: it gets a record for that time alone, and KVM stays when the pool goes.
def test_the_pool_takes_kvm_that_stood_before_and_leaves_it(entry, machine):
    kvm(machine, *KVM)
    feature(machine, "forge")
    code, lines, errors = ask(entry, machine, ["install", "vm-pool"])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_changing"] == ["kvm", "vm-pool"]
    assert stood(machine, "kvm")["whole"] is True
    feature(machine, "kvm")
    feature(machine, "vm-pool")
    assert state(entry, machine, "kvm") == {"feature": "kvm", "state": "installed", "before": True, "missing": []}
    code, lines, errors = ask(entry, machine, ["remove", "kvm"])
    assert code == 0 and parts(lines) == [] and "before Porelo" in notes(lines)[0], (lines, errors)
    code, lines, errors = ask(entry, machine, ["remove", "vm-pool"])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_features"] == ["kvm", "vm-pool"]
    assert set(parts(lines)) == {"vm-pool"}
    assert stood(machine, "kvm") is None


def test_the_forge_removed_beside_the_pool_is_still_refused(entry, machine):
    for name in ("forge", "kvm", "vm-pool"):
        feature(machine, name)
    code, lines, _unused = ask(entry, machine, ["remove", "forge"])
    assert code == 1 and "vm-pool" in lines[-1]["msg"]


# A run that stopped halfway brought parts itself: read again, they would look as if they had stood before.
def test_what_stood_is_kept_once_and_not_read_again_by_a_second_try(entry, machine):
    standing(machine, "porelo", "qemu-system-x86")
    playbook(machine, "    raise SystemExit(2)")
    assert ask(entry, machine, ["install", "kvm"])[0] == 1
    first = stood(machine, "kvm")
    assert first["whole"] is False and first["parts"] == ["the package qemu-system-x86"]
    feature(machine, "kvm", "installing")
    kvm(machine, *KVM)
    playbook(machine)
    assert ask(entry, machine, ["install", "kvm"])[0] == 0
    assert stood(machine, "kvm") == first


def test_a_removal_names_what_stays_and_forgets_it(entry, machine):
    standing(machine, "porelo", "qemu-system-x86")
    assert ask(entry, machine, ["install", "kvm"])[0] == 0
    feature(machine, "kvm")
    code, lines, _unused = ask(entry, machine, ["remove", "kvm"])
    assert code == 0 and "qemu-system-x86" in notes(lines)[0]
    assert stood(machine, "kvm") is None


# The host's one homeserver behind its gate takes no person's own: an install over one refuses before anything changes,
# and says which account holds it and what to take out there.
def test_an_install_over_a_persons_own_homeserver_refuses_before_anything_changes(entry, machine):
    server(machine)
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and [line["state"] for line in lines] == ["failed"], (lines, errors)
    said = lines[-1]["msg"]
    assert LOGIN in said and "porelo-matrix-homeserver.service" in said and "volume porelo-matrix-homeserver" in said
    assert "\n" not in said, "one line"
    assert not (machine / "observed.json").exists(), "no playbook ran"
    assert stood(machine, "matrix") is None, "nothing kept of it"
    assert not (machine / "etc/porelo-host/features/matrix.json").exists()
    code, lines, errors = ask(entry, machine, ["plan", "install", "matrix"])
    assert code == 1 and lines[-1]["msg"] == said, (lines, errors)


# A Matrix of Porelo's own goes on: a homeserver that came in the person's account later is no reason to stop its install.
def test_a_matrix_with_its_record_is_not_refused_over_a_later_homeserver(entry, machine):
    feature(machine, "matrix", "installing")
    server(machine)
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, (lines, errors)


# A feature beside it is no install over it: the refusal is Matrix's alone.
def test_a_persons_own_homeserver_refuses_only_matrix(entry, machine):
    server(machine)
    code, lines, errors = ask(entry, machine, ["install", "forge"])
    assert code == 0, (lines, errors)
    assert not any(name.startswith("matrix_") for name in inventory_vars(machine))


# What an earlier forge left is Porelo's own: said to stay, the person would take the removal for failed.
def test_a_rest_of_porelos_own_is_not_kept_as_the_persons(entry, machine):
    put(machine, "etc/systemd/system/porelo-forge-web.socket")
    assert ask(entry, machine, ["install", "forge"])[0] == 0
    assert stood(machine, "forge") is None


# porelo's reader asks every few seconds: settings it cannot read must not look like a machine with no feature.
def test_settings_that_cannot_be_read_give_unread_for_every_feature(entry, machine):
    (machine / "etc/porelo-host/inventory.json").write_text('{"echo marker": 1}')
    code, lines, errors = ask(entry, machine, ["features"], STRANGER)
    assert code == 0, (lines, errors)
    assert {item["state"] for item in lines[0]["features"]} == {"unread"}
    assert all("echo marker" in item["msg"] for item in lines[0]["features"])


def test_a_filter_left_half_installed_reads_partial(entry, machine):
    standing(machine, "porelo", "porelo-message-sluice-filter=half-configured")
    item = state(entry, machine, "filter")
    assert item["state"] == "partial" and item["missing"]


def test_a_homeserver_only_partly_there_is_not_taken_out(entry, machine):
    server(machine)
    code, lines, _unused = ask(entry, machine, ["remove", "matrix"])
    assert code == 0 and "stays" in notes(lines)[0]
    assert not (machine / "observed.json").exists()


# A host's homeserver is its own account's: a person's private one there is never taken over.
def test_a_host_leaves_a_persons_homeserver_alone(entry, machine):
    server(machine)
    (machine / "etc/porelo-host/host.yml").write_text("installation: host\n")
    (machine / "etc/porelo-host/inventory.json").write_text(
        '{"porelo_host_installation":"host","porelo_host_name":"echo-marker"}'
    )
    assert state(entry, machine, "matrix")["state"] == "absent"
    assert ask(entry, machine, ["install", "matrix"])[0] == 0
    assert "matrix_account" not in inventory_vars(machine)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every directory")
def test_a_home_that_cannot_be_read_gives_unread_and_never_absent(entry, machine):
    server(machine)
    home = machine / pwd.getpwnam(LOGIN).pw_dir.lstrip("/")
    home.chmod(0)
    try:
        assert state(entry, machine, "matrix")["state"] == "unread"
    finally:
        home.chmod(0o755)


# gVisor needs no set-up, no login and no Ansible, and is believed installed only as its own script reads it.
def test_gvisor_comes_and_goes_on_a_machine_that_is_not_set_up(entry, machine):
    fresh(machine)
    code, lines, errors = ask(entry, machine, ["install", "gvisor"])
    assert code == 0 and parts(lines) == ["gvisor"], (lines, errors)
    assert state(entry, machine, "gvisor")["state"] == "installed"
    code, lines, errors = ask(entry, machine, ["remove", "gvisor"])
    assert code == 0 and parts(lines) == ["gvisor"], (lines, errors)
    assert gvisor_calls(machine) == ["install", "remove"] and apt(machine) == []
    assert not (machine / "observed.json").exists() and recorded(machine) == []
    code, lines, errors = ask(entry, machine, ["remove", "gvisor"])
    assert code == 0 and "not installed" in notes(lines)[0] and gvisor_calls(machine) == ["install", "remove"], lines


# up would do nothing with it, and its check would refuse the forge for an address and room only gVisor needs.
def test_a_later_feature_leaves_gvisor_out_of_what_up_is_asked(entry, machine):
    gvisor(machine, "installed", release="B")
    code, lines, errors = ask(entry, machine, ["install", "forge"])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_features"] == ["forge", "filter"] and gvisor_calls(machine) == []


# A task would lose the kernel it runs on: nothing at all changes while one holds gVisor.
def test_held_gvisor_stops_the_removal_before_any_feature_goes(entry, machine):
    feature(machine, "matrix")
    gvisor(machine, "installed", release="B")
    (machine / "holders").write_text('[{"holder":"porelod","pid":4242}]')
    code, lines, _unused = ask(entry, machine, ["remove", "gvisor", "matrix"])
    assert code == 75
    assert lines[-2] == {
        "v": 1,
        "state": "held",
        "feature": "gvisor",
        "holders": [{"holder": "porelod", "pid": 4242}],
    }
    assert gvisor_calls(machine) == [] and not (machine / "observed.json").exists()


def test_a_failed_install_of_gvisor_says_why(entry, machine):
    (machine / "gvisor-fails").write_text("5 echo marker\n")
    code, lines, _unused = ask(entry, machine, ["install", "gvisor"])
    assert code == 1 and any("echo marker" in line.get("msg", "") for line in lines), lines


# A task would start under another release than the one this Porelo was tested with.
def test_an_install_that_leaves_another_release_in_use_fails(entry, machine):
    gvisor(machine, "installed", release="A")
    (machine / "gvisor-lies").write_text("")
    code, lines, _unused = ask(entry, machine, ["install", "gvisor"])
    assert code == 1 and any("not the release" in line.get("msg", "") for line in lines), lines


@pytest.mark.parametrize(
    "answer, expected",
    [
        ({"state": "installed", "release": "B"}, ("installed", [])),
        ({"state": "installed", "release": "A"}, ("installed", [])),
        ({"state": "partial", "release": "0", "missing": ["the release B"]}, ("partial", ["the release B"])),
        ({"state": "absent"}, ("absent", [])),
    ],
)
def test_gvisor_reads_as_its_script_says(entry, machine, answer, expected):
    gvisor(machine, **answer)
    item = state(entry, machine, "gvisor")
    assert (item["state"], item["missing"], item["before"]) == (*expected, False)


# Taken for absent, gVisor that stands would be offered for installing and never taken out.
@pytest.mark.parametrize(
    "answer",
    [
        {"state": "unread", "msg": "echo marker", "code": 69},
        {"state": "absent", "code": 69},
        {"state": "absent", "code": 5},
        {"state": "installed"},
        {"state": "partial"},
        {"state": "gone"},
        {"state": "absent", "v": 2},
        {"state": "absent", "v": True},
        {"state": "absent", "echo": "marker"},
        {"state": "partial", "missing": "echo marker"},
    ],
)
def test_an_answer_about_gvisor_it_cannot_take_is_unread_and_never_absent(entry, machine, answer):
    gvisor(machine, **answer)
    item = state(entry, machine, "gvisor")
    assert item["state"] == "unread" and item["msg"], item
    code, lines, _unused = ask(entry, machine, ["remove", "gvisor"])
    assert code == 69 and gvisor_calls(machine) == [], lines


def test_a_porelo_without_gvisor_s_script_reads_unread_for_it_alone(entry, machine):
    (machine / "usr/share/porelo/setup/porelo-gvisor.sh").unlink()
    item = state(entry, machine, "gvisor")
    assert item["state"] == "unread" and "update porelo" in item["msg"]
    assert state(entry, machine, "filter")["state"] == "installed"


# The filter and gVisor have no record: one under their name is somebody else's, never a state.
@pytest.mark.parametrize("name", ["filter", "gvisor"])
def test_a_record_of_what_stands_on_porelo_alone_is_refused(entry, machine, name):
    feature(machine, name)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and "Unknown feature record" in lines[-1]["msg"], lines


# A task runs on the release in use: raising it says held with who holds it, and never held by nobody.
@pytest.mark.parametrize("action", ["install", "remove"])
@pytest.mark.parametrize(
    "exit_code, holders, expected, said",
    [
        (75, '[{"holder":"porelod","pid":4242}]', 75, "held"),
        (75, "[]", 69, "unchecked"),
        (69, "[]", 69, "unchecked"),
        (5, "[]", 1, "failed"),
    ],
)
def test_gvisor_s_script_refusing_ends_the_run_with_its_reason(
    entry, machine, monkeypatch, action, exit_code, holders, expected, said
):
    gvisor(machine, "installed", release="A")
    (machine / "gvisor-fails").write_text(f"{exit_code} echo marker\n")
    (machine / "holders").write_text(holders)
    # Taken between the check before the first change and the script's own lock.
    monkeypatch.setattr(entry.Installation, "free", lambda *_unused: 0)
    code, lines, _unused = ask(entry, machine, [action, "gvisor"])
    assert code == expected and said in [line["state"] for line in lines], lines
    assert all(line["holders"] for line in lines if line["state"] == "held"), lines


# "No such file" tells a person nothing; that porelo is too old tells them what to do.
def test_an_install_of_gvisor_beside_a_porelo_without_its_script_says_to_update_porelo(entry, machine):
    (machine / "usr/share/porelo/setup/porelo-gvisor.sh").unlink()
    code, lines, _unused = ask(entry, machine, ["install", "gvisor"])
    assert code == 1 and any("update porelo" in line.get("msg", "") for line in lines), lines


@pytest.mark.parametrize("asked", [["gvisor"], ["filter", "gvisor"], ["forge", "kvm"], ["vm-pool"]])
@pytest.mark.parametrize("plan", [[], ["plan"]])
def test_an_arm_machine_is_told_what_is_for_x86_alone_before_anything_goes_in(entry, machine, monkeypatch, asked, plan):
    """Prevent the filter, Ansible or the forge being installed before gVisor or KVM beside it is refused."""
    fresh(machine)
    monkeypatch.setattr(entry.os, "uname", lambda: types.SimpleNamespace(machine="aarch64"))
    code, lines, errors = ask(entry, machine, [*plan, "install", *asked, "--person", LOGIN])
    said = json.dumps(lines) + errors
    named = ", ".join(entry.WORDS[name] for name in asked if name in ("kvm", "vm-pool", "gvisor"))
    assert code == 1 and f"For x86-64 alone, and this machine's processor is aarch64: {named}." in said, said
    assert apt(machine) == [] and gvisor_calls(machine) == []
    assert not list((machine / "etc/porelo-host/features").iterdir())
    code, lines, errors = ask(entry, machine, ["plan", "install", "matrix", "forge", "filter", "--person", LOGIN])
    assert code == 0, (lines, errors)
