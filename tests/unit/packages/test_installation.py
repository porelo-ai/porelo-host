"""Guard the fixed root command against caller input, code injection and lost run output."""

import importlib.machinery
import importlib.util
import io
import json
import os
import pwd
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).parents[3]
ENTRY = REPO / "packages/porelo-host-collection/installation"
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


# The stand-in writes its lines as the lines callback does: to stdout and, when named, to a file it makes new, 0640.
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
name = os.environ.get('PORELO_HOST_LINES_FILE')
kept = None
if name:
    kept = os.fdopen(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640), 'w')
def say(**fields):
    text = json.dumps({{'v': 1, **fields}}) + '\\n'
    sys.stdout.write(text)
    sys.stdout.flush()
    if kept:
        kept.write(text)
        kept.flush()
say(state='plan', steps=[])
if os.environ.get('PORELO_HOST_PLAN_ONLY') != '1':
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


def playbook(machine, body="    say(state='ok', play='Probe', task='echo marker', msg='')"):
    script = machine / "usr/bin/ansible-playbook"
    script.write_text(PLAYBOOK.format(root=str(machine), body=body))
    script.chmod(0o755)


@pytest.fixture
def machine(tmp_path):
    """Use real subprocesses under an imported prefix, never a privileged CLI escape hatch."""
    for name in ("usr/bin", "etc/porelo-host/features", "root", "usr/share/porelo-host/collection"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "etc/porelo-host/host.yml").write_text("installation: local\n")
    (tmp_path / "etc/porelo-host/inventory.json").write_text(
        '{"porelo_host_installation":"local","porelo_host_person":"alice"}\n'
    )
    (tmp_path / "usr/bin/dpkg").write_text(
        "#!/usr/bin/python3 -I\nimport sys\n"
        "print('Package: ' + sys.argv[-1])\nprint('Status: install ok installed')\n"
    )
    (tmp_path / "usr/bin/dpkg").chmod(0o755)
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
    return code, lines, errors.getvalue()


def observed(machine):
    return json.loads((machine / "observed.json").read_text())


def runs(machine):
    return machine / "var/lib/porelo-host/runs"


def inventory_vars(machine):
    return observed(machine)["inventory"]["all"]["vars"]


# An extra argv must never become a root playbook, flag, command or test-prefix override.
@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["echo", "marker"],
        ["install"],
        ["install", "unknown"],
        ["install", "matrix", "matrix"],
        ["install", "--check"],
        ["install", "filter", "--unsafe-confirmed"],
        ["remove"],
        ["remove", "matrix", "--unsafe-confirmed"],
        ["full"],
        ["full", "--person"],
        ["full", "--person", "root"],
        ["full", "--person", "no-such-porelo-login"],
        ["minimal", "echo marker"],
        ["--help"],
        ["--root", "/tmp"],
        ["--detach", "--detach", "minimal"],
        ["--detach", "follow", "a"],
        ["--detach", "plan", "minimal"],
        ["plan", "plan", "minimal"],
        ["plan", "follow", "a"],
        ["follow"],
        ["follow", ""],
        ["follow", "../echo-marker"],
        ["follow", "a" * 65],
        ["follow", "echo marker"],
        ["follow", "a", "extra"],
        ["minimal", "--detach"],
    ],
)
def test_invalid_argv_runs_nothing(entry, machine, argv):
    code, lines, errors = ask(entry, machine, argv)
    assert code == 64, errors
    assert not (machine / "observed.json").exists()
    assert not (machine / "var").exists()
    assert [line["state"] for line in lines] == ["refused"]


# Removing the filter lets a task's messages pass unchecked: the caller confirms it, or nothing runs.
def test_filter_removal_without_confirmation_is_refused_with_its_reason(entry, machine):
    code, lines, _unused = ask(entry, machine, ["remove", "filter"])
    assert code == 64
    assert len(lines) == 1 and lines[0]["state"] == "refused" and "unsafe" in lines[0]["msg"].lower()
    assert not (machine / "observed.json").exists()


def test_confirmed_filter_removal_passes_its_confirmation(entry, machine):
    code, lines, errors = ask(entry, machine, ["remove", "filter", "matrix", "--unsafe-confirmed"])
    assert code == 0, (lines, errors)
    assert observed(machine)["args"][-1] == "porelo.host.remove"
    variables = inventory_vars(machine)
    assert variables["porelo_host_features"] == ["matrix", "filter"]
    assert variables["porelo_host_filter_unsafe_confirmed"] is True


# Only root changes the machine; plan and follow serve an administrator's own account.
@pytest.mark.parametrize("argv", [["install", "matrix"], ["remove", "matrix"], ["minimal"], ["--detach", "minimal"]])
@pytest.mark.parametrize("identity", [ADMIN, STRANGER])
def test_a_change_by_any_account_but_root_is_refused(entry, machine, argv, identity):
    code, lines, _unused = ask(entry, machine, argv, identity)
    assert code == 77
    assert [line["state"] for line in lines] == ["refused"]
    assert not (machine / "observed.json").exists()
    assert not (machine / "var").exists()


def test_follow_by_an_account_outside_the_administrators_is_refused(entry, machine):
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 0
    code, refused, _unused = ask(entry, machine, ["follow", lines[0]["run"]], STRANGER)
    assert code == 77 and [line["state"] for line in refused] == ["refused"]


def test_follow_by_an_administrator_needs_no_root(entry, machine):
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 0
    assert ask(entry, machine, ["follow", lines[0]["run"]], ADMIN)[:2] == (0, lines)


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
    assert child["env"]["PORELO_HOST_LINES_FILE"] == str(runs(machine) / f"{lines[0]['run']}.lines")
    for key in ("PYTHONPATH", "LD_PRELOAD", "PORELO_HOST_PLAN_ONLY"):
        assert key not in child["env"]


# Omitting installed features would leave up to take them for absent; partial ones are not installed.
def test_install_runs_up_with_the_installed_features_and_the_asked_ones(entry, machine):
    records = machine / "etc/porelo-host/features"
    (records / "forge.json").write_text('{"feature":"forge","state":"installed"}\n')
    (records / "matrix.json").write_text('{"feature":"matrix","state":"removing"}\n')
    code, lines, errors = ask(entry, machine, ["install", "kvm"])
    assert code == 0, (lines, errors)
    child = observed(machine)
    assert child["inventory"] == {
        "all": {
            "hosts": {"localhost": {}},
            "vars": {
                "porelo_host_inventory_version": 3,
                "porelo_host_installation": "local",
                "porelo_host_person": "alice",
                "porelo_host_features": ["forge", "kvm", "filter"],
            },
        }
    }
    assert child["inventory_mode"] == 0o600 and child["directory_mode"] == 0o700
    assert child["args"][-1] == "porelo.host.up"
    assert "--extra-vars" not in child["args"] and "-e" not in child["args"]
    assert child["args"][:3] == ["-c", "local", "-i"]


# The filter's package is its record: a package removed with its configuration kept is not installed.
def test_a_filter_package_not_installed_is_no_installed_feature(entry, machine):
    (machine / "usr/bin/dpkg").write_text(
        "#!/usr/bin/python3 -I\nimport sys\nprint('Package: ' + sys.argv[-1])\n"
        "print('Status: ' + ('install ok installed' if sys.argv[-1] == 'porelo' else 'deinstall ok config-files'))\n"
    )
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_features"] == ["matrix"]


def test_remove_runs_remove_with_the_asked_features_alone(entry, machine):
    (machine / "etc/porelo-host/features/forge.json").write_text('{"feature":"forge","state":"installed"}\n')
    code, lines, errors = ask(entry, machine, ["remove", "kvm", "matrix"])
    assert code == 0, (lines, errors)
    assert observed(machine)["args"][-1] == "porelo.host.remove"
    variables = inventory_vars(machine)
    assert variables["porelo_host_features"] == ["matrix", "kvm"]
    assert "porelo_host_filter_unsafe_confirmed" not in variables


# Full must use the explicitly selected unprivileged database account, without shell expansion.
def test_full_runs_up_locally_for_the_person_with_matrix(entry, machine):
    (machine / "etc/porelo-host/host.yml").unlink()
    login = pwd.getpwuid(os.getuid()).pw_name
    assert pwd.getpwnam(login).pw_uid >= 1000
    code, lines, errors = ask(entry, machine, ["full", "--person", login])
    assert code == 0, (lines, errors)
    assert observed(machine)["args"][-1] == "porelo.host.up"
    assert inventory_vars(machine) == {
        "porelo_host_inventory_version": 3,
        "porelo_host_installation": "local",
        "porelo_host_person": login,
        "porelo_host_features": ["matrix"],
        "porelo_host_distribution": "snapshots",
    }


# A fresh minimal installation kept nothing: full installs from the channel porelo itself came from.
def test_full_on_a_minimal_installation_takes_the_channel_porelo_came_from(entry, machine):
    (machine / "etc/porelo-host/host.yml").unlink()
    (machine / "etc/porelo-host/inventory.json").unlink()
    policy(machine, POLICY.format(suites="releases/main"))
    code, lines, errors = ask(entry, machine, ["full", "--person", pwd.getpwuid(os.getuid()).pw_name])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_distribution"] == "releases"


# A porelo installed from a file, or from two channels at once, names no channel: full refuses loud, running nothing.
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
    ],
    ids=["file", "two", "unknown", "nothing"],
)
def test_full_refuses_when_no_channel_of_porelo_can_be_read(entry, machine, text):
    (machine / "etc/porelo-host/host.yml").unlink()
    (machine / "etc/porelo-host/inventory.json").unlink()
    policy(machine, text)
    code, lines, _unused = ask(entry, machine, ["full", "--person", pwd.getpwuid(os.getuid()).pw_name])
    assert code == 1 and lines[-1]["state"] == "failed" and "channel" in lines[-1]["msg"], lines
    assert not (machine / "observed.json").exists()


def test_minimal_runs_down(entry, machine):
    code, lines, errors = ask(entry, machine, ["minimal"])
    assert code == 0, (lines, errors)
    assert observed(machine)["args"][-1] == "porelo.host.down"


# A host is no laptop: neither conversion may take the local action there.
@pytest.mark.parametrize("argv", [["full", "--person", pwd.getpwuid(os.getuid()).pw_name], ["minimal"]])
def test_local_conversion_is_refused_on_host(entry, machine, argv):
    (machine / "etc/porelo-host/host.yml").write_text("installation: host\n")
    code, lines, _unused = ask(entry, machine, argv)
    assert code == 1 and [line["state"] for line in lines] == ["failed"]
    assert not (machine / "observed.json").exists()


def test_missing_porelo_package_refuses_before_ansible(entry, machine):
    (machine / "usr/bin/dpkg").write_text("#!/usr/bin/python3 -I\nraise SystemExit(1)\n")
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and "porelo" in lines[-1]["msg"]
    assert not (machine / "observed.json").exists()


# An executable, inventory or configuration planted by another account must not reach root execution.
def test_writable_binary_is_refused(entry, machine):
    (machine / "usr/bin/ansible-playbook").chmod(0o777)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and lines[-1]["state"] == "failed"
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


# Planning runs as the caller's account: no run, no kept lines, no root-owned directory, and no task.
@pytest.mark.parametrize("identity", [ADMIN, ROOT])
def test_plan_runs_nothing_and_keeps_nothing(entry, machine, identity):
    code, lines, errors = ask(entry, machine, ["plan", "install", "matrix"], identity)
    assert code == 0, (lines, errors)
    assert [line["state"] for line in lines] == ["plan"]
    child = observed(machine)
    assert "--check" in child["args"] and "all,always" in child["args"]
    assert child["env"]["PORELO_HOST_PLAN_ONLY"] == "1"
    assert "PORELO_HOST_LINES_FILE" not in child["env"]
    assert child["env"]["HOME"] != str(machine / "root")
    assert not (machine / "var").exists() and not (machine / "run").exists()


# A callback omitted or broken by a dependency update must not make an empty plan appear successful.
def test_a_missing_plan_is_failure(entry, machine):
    script = machine / "usr/bin/ansible-playbook"
    script.write_text(script.read_text().replace("say(state='plan', steps=[])", "say(state='note', msg='')"))
    code, lines, _unused = ask(entry, machine, ["plan", "install", "matrix"], ADMIN)
    assert code == 1 and lines[-1]["state"] == "failed"


# A disconnected window must be able to recover every line and the original outcome.
def test_lines_are_kept_and_follow_replays_them(entry, machine):
    code, lines, errors = ask(entry, machine, ["install", "matrix"])
    assert code == 0, errors
    first, *middle, last = lines
    assert re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}", first["run"])
    assert first == {"v": 1, "state": "run", "run": first["run"], "pid": os.getpid(), "start": first["start"]}
    assert isinstance(first["start"], int) and first["start"] > 0
    assert [line["state"] for line in middle] == ["plan", "ok"]
    assert last == {"v": 1, "state": "end", "run": first["run"], "exit": 0}
    directory = runs(machine)
    status = directory.stat()
    assert stat.S_IMODE(status.st_mode) == 0o2750 and status.st_gid == os.getegid()
    kept = directory / f"{first['run']}.lines"
    assert [json.loads(line) for line in kept.read_text().splitlines()] == middle + [last]
    assert stat.S_IMODE(kept.stat().st_mode) == 0o640
    assert not list(directory.glob("*.jsonl"))
    followed, replay, errors = ask(entry, machine, ["follow", first["run"]])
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
    alternate.mkdir(mode=0o755)
    (machine / "var").mkdir(mode=0o755)
    (machine / "var/lib").symlink_to(alternate, target_is_directory=True)
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 1 and lines[-1]["state"] == "failed"
    assert not list(alternate.iterdir())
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
    assert [line["state"] for line in lines] == ["run", "failed", "end"]
    assert "ansible-playbook" in lines[1]["msg"] and lines[2]["exit"] == 1
    kept = runs(machine) / f"{lines[0]['run']}.lines"
    assert stat.S_IMODE(kept.stat().st_mode) == 0o640
    assert ask(entry, machine, ["follow", lines[0]["run"]])[1] == lines


# Public lines must not carry text or invalid protocol output from the child.
def test_invalid_child_output_is_not_forwarded(entry, machine):
    script = machine / "usr/bin/ansible-playbook"
    script.write_text("#!/usr/bin/python3 -I\nprint('echo marker')\n")
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert [line["state"] for line in lines] == ["run", "end"] and code == 0


# Detach must survive closure of its initiating connection and expose only a durable run name.
def test_detach_uses_its_own_session_and_follow_waits_for_the_end(entry, machine):
    slow = "    import time\n    time.sleep(0.5)\n    say(state='ok', play='Probe', task='echo marker', msg='')"
    playbook(machine, slow)
    code, first, errors = ask(entry, machine, ["--detach", "install", "matrix"])
    assert code == 0 and len(first) == 1 and first[0]["state"] == "run", errors
    assert first[0]["pid"] != os.getpid()
    code, lines, errors = ask(entry, machine, ["follow", first[0]["run"]])
    assert code == 0, (lines, errors)
    assert lines[0] == first[0]
    assert [line["state"] for line in lines[1:]] == ["plan", "ok", "end"]
    assert observed(machine)["sid"] != os.getsid(0)


# A run whose process is gone without an end line was cut off, by a restart for one; it must not hang a window.
@pytest.mark.parametrize("tail", ["", '{"v": 1, "state": "o'])
def test_follow_of_a_run_whose_process_is_gone_says_lost(entry, machine, tail):
    code, lines, _unused = ask(entry, machine, ["install", "matrix"])
    assert code == 0
    run = lines[0]["run"]
    record = runs(machine) / f"{run}.run"
    record.write_text(json.dumps({**lines[0], "start": lines[0]["start"] + 1}) + "\n")
    kept = runs(machine) / f"{run}.lines"
    kept.write_text("".join(json.dumps(line) + "\n" for line in lines[1:-1]) + tail)
    started = time.monotonic()
    code, replay, _unused = ask(entry, machine, ["follow", run])
    assert code == 1
    assert replay[:-1] == [{**lines[0], "start": lines[0]["start"] + 1}] + lines[1:-1]
    assert replay[-1] == {"v": 1, "state": "lost", "run": run}
    assert time.monotonic() - started < 1


def test_follow_of_an_unknown_run_fails(entry, machine):
    code, lines, _unused = ask(entry, machine, ["follow", "20261213T080600Z-3f9a1c0b"])
    assert code == 1 and [line["state"] for line in lines] == ["failed"]


def keep(machine, settings):
    (machine / "etc/porelo-host/inventory.json").write_text(json.dumps(settings) + "\n")
    (machine / "etc/porelo-host/inventory.json").chmod(0o644)


# A host's name, its pool and a local installation's person come from what up kept, never guessed.
@pytest.mark.parametrize(
    "kind, feature, word", [("host", "matrix", "porelo_host_name"), ("local", "vm-pool", "porelo_host_vm_pool")]
)
def test_a_setting_up_never_kept_is_refused_by_name(entry, machine, kind, feature, word):
    (machine / "etc/porelo-host/host.yml").write_text(f"installation: {kind}\n")
    keep(machine, {"porelo_host_installation": kind} | ({"porelo_host_person": "alice"} if kind == "local" else {}))
    code, lines, _unused = ask(entry, machine, ["install", feature])
    assert code == 1 and word in lines[-1]["msg"], lines
    assert not (machine / "observed.json").exists()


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
    }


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


def test_minimal_takes_the_person_up_kept(entry, machine):
    keep(machine, {"porelo_host_installation": "local", "porelo_host_person": "alice"})
    code, lines, errors = ask(entry, machine, ["minimal"])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_person"] == "alice"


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


# Account validity comes from the user database, not an invented spelling restriction.
def test_database_login_is_not_restricted_to_a_subset_of_valid_logins(entry, machine, monkeypatch):
    import types

    monkeypatch.setattr(entry.pwd, "getpwnam", lambda name: types.SimpleNamespace(pw_uid=1000))
    code, lines, errors = ask(entry, machine, ["full", "--person", "Example.Person"])
    assert code == 0, (lines, errors)


# Two changes started together would each read the installation before the other changed it: the second waits.
def test_a_second_change_waits_for_the_first_before_it_reads_the_installation(entry, machine):
    import fcntl
    import threading

    (machine / "run/porelo-host").mkdir(parents=True, mode=0o755)
    lock = machine / "run/porelo-host/entry.lock"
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


# Only full installs Porelo's programs: no other action asks which channel porelo came from.
def test_minimal_without_a_local_installation_reads_no_channel(entry, machine):
    (machine / "etc/porelo-host/host.yml").unlink()
    (machine / "etc/porelo-host/inventory.json").unlink()
    policy(machine, "")
    code, lines, _unused = ask(entry, machine, ["minimal"])
    assert not any("channel" in line.get("msg", "") for line in lines), lines


# A full that stopped before porelo's install wrote host.yml has kept its settings already: minimal takes it back.
def test_minimal_takes_back_a_full_that_stopped_before_host_yml(entry, machine):
    (machine / "etc/porelo-host/host.yml").unlink()
    keep(machine, {"porelo_host_installation": "local", "porelo_host_person": "alice"})
    code, lines, errors = ask(entry, machine, ["minimal"])
    assert code == 0, (lines, errors)
    assert inventory_vars(machine)["porelo_host_person"] == "alice"
    assert inventory_vars(machine)["porelo_host_installation"] == "local"
