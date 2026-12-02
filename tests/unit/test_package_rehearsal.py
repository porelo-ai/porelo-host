"""Prevent a rehearsal testing a stale privileged package or accepting an unclean host."""

import json
import ast
import os
import re
from pathlib import Path
import subprocess
import sys

import jinja2
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def verify_tasks():
    return yaml.safe_load((ROOT / "extensions/molecule/default/verify.yml").read_text())[0]["tasks"]


def test_verify_refuses_the_wrong_host_version():
    """Refuse a different privileged build."""
    tasks = verify_tasks()
    version = next(t for t in tasks if t.get("register") == "verify_host_program_version")
    assert version["ansible.builtin.command"]["argv"][-2:] == ["/usr/sbin/porelo-host", "--version"]
    assert version["ansible.builtin.command"]["argv"][:2] == ["env", "-i"]
    assertion = next(
        t["ansible.builtin.assert"] for t in tasks if t.get("name") == "Assert the pinned host program version"
    )
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    check = env.compile_expression(assertion["that"])
    assert check(verify_host_program_version={"stdout": "porelo-host pinned"}, verify_host_version="pinned")
    assert not check(verify_host_program_version={"stdout": "porelo-host stale"}, verify_host_version="pinned")


@pytest.fixture
def package_inputs(tmp_path):
    bins = tmp_path / "bin"
    bins.mkdir()
    reader = bins / "dpkg-deb"
    reader.write_text(
        f"#!{sys.executable}\nimport json, pathlib, sys\n"
        "assert sys.argv[1] == '--field'\n"
        "print(json.loads(pathlib.Path(sys.argv[2]).read_text())[sys.argv[3]])\n"
    )
    reader.chmod(0o755)
    packages = tmp_path / "packages"
    packages.mkdir()
    (packages / "porelo.deb").write_text(json.dumps({"Package": "porelo", "Version": "0.5.1~snapshot.1"}))
    host = tmp_path / "host package.deb"
    host.write_text(json.dumps({"Package": "porelo-host", "Version": "0.5.1~snapshot.2"}))
    environment = {
        **os.environ,
        "PATH": f"{bins}:{os.environ['PATH']}",
        "PORELO_HOST_PACKAGES": str(packages),
        "PORELO_HOST_DEB": str(host),
    }
    return host, environment


def stage(tmp_path, environment):
    dest = tmp_path / "staged"
    done = subprocess.run(
        ["sh", str(ROOT / "build/stage-packages.sh"), str(dest)],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    return done, dest


def test_local_host_package_is_required_before_staging(tmp_path, package_inputs):
    """Refuse a run that could silently fall back to a different published host program."""
    unused, environment = package_inputs
    environment.pop("PORELO_HOST_DEB")
    done, dest = stage(tmp_path, environment)
    assert done.returncode != 0 and "PORELO_HOST_DEB" in done.stderr
    assert not dest.exists()


def test_both_local_programs_and_their_exact_versions_are_staged(tmp_path, package_inputs):
    host, environment = package_inputs
    done, dest = stage(tmp_path, environment)
    assert done.returncode == 0, done.stderr
    assert (dest / "porelo-host.deb").read_bytes() == host.read_bytes()
    assert (dest / "porelo.deb").exists()
    assert (dest / "porelo-host.version").read_text().strip() == "0.5.1~snapshot.2"
    assert (dest / "porelo.version").read_text().strip() == "0.5.1~snapshot.1"


def test_a_different_package_cannot_impersonate_the_host_program(tmp_path, package_inputs):
    """Prevent installing the wrong local artifact as the privileged host program."""
    host, environment = package_inputs
    host.write_text(json.dumps({"Package": "unrelated", "Version": "1"}))
    done, dest = stage(tmp_path, environment)
    assert done.returncode != 0 and "PORELO_HOST_DEB" in done.stderr
    assert not dest.exists()


def test_multiline_versions_never_reach_inventory(tmp_path, package_inputs):
    """Prevent package metadata from injecting additional host inventory settings."""
    host, environment = package_inputs
    host.write_text(json.dumps({"Package": "porelo-host", "Version": "1\nextra: setting"}))
    done, dest = stage(tmp_path, environment)
    assert done.returncode != 0 and "Version" in done.stderr
    assert not dest.exists()


def test_conflicting_host_artifacts_are_refused(tmp_path, package_inputs):
    """Prevent a packages directory from silently replacing the explicitly selected host build."""
    unused, environment = package_inputs
    (Path(environment["PORELO_HOST_PACKAGES"]) / "other-host.deb").write_text(
        json.dumps({"Package": "porelo-host", "Version": "0.5.1~snapshot.1"})
    )
    done, dest = stage(tmp_path, environment)
    assert done.returncode != 0 and "conflicting" in done.stderr
    assert not dest.exists()


def test_follow_act_uses_native_follow_and_json_status():
    """Prevent silent acceptance skips or a human status answer being parsed as JSON."""
    source = (ROOT / "extensions/molecule/default/files/follow_act.py").read_text()
    tree = ast.parse(source)
    commands = [
        tuple(arg.value for arg in node.args if isinstance(arg, ast.Constant))
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "helper"
    ]
    assert ("org", "follow") in commands
    assert ("org", "status", "--json") in commands
    assert not any(command[:1] == ("purge",) for command in commands)


def test_follow_act_asks_follow_now_as_a_person_and_as_nobody():
    """Prevent a person's follow-now sudo rule going unexercised, or a refusal of anyone else going unchecked."""
    tree = ast.parse((ROOT / "extensions/molecule/default/files/follow_act.py").read_text())
    commands = [
        tuple(arg.value if isinstance(arg, ast.Constant) else ast.unparse(arg) for arg in node.args)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "run"
    ]
    for login in ("fb", "nobody"):
        assert ("runuser", "-u", login, "--", "sudo", "-n", "HELPER", "org", "follow-now") in commands


def test_the_scenario_holds_no_task_that_never_runs():
    """Prevent a lack of the host program hiding as a task that is skipped in every run."""
    scenario = ROOT / "extensions/molecule/default"
    dead = []
    for path in sorted(scenario.glob("**/*.yml")):
        stack = [yaml.safe_load(path.read_text())]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if node.get("when") is False:
                    dead.append(f"{path.name}: {node.get('name')}")
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    assert not dead


def test_molecule_invokes_no_removed_program():
    """Prevent a scenario from reaching an unversioned privileged entry point."""
    removed = [
        "porelo-host-person",
        "porelo-host-project",
        "porelo-host-push",
        "porelo-host-stop",
        "porelo-host-forge-token",
        "porelo-forge-gate",
        "porelo-pool-revert",
    ]

    def walk(tasks):
        for task in tasks:
            yield task
            for key in ("block", "rescue", "always"):
                yield from walk(task.get(key, []))

    for path in (ROOT / "extensions/molecule/default").rglob("*.yml"):
        data = yaml.safe_load(path.read_text())
        if not isinstance(data, list):
            continue
        for entry in data:
            for task in walk(entry.get("tasks", [entry])):
                for module in ("ansible.builtin.command", "ansible.builtin.shell", "ansible.builtin.script"):
                    command = str(task.get(module, ""))
                    # Unit names in systemctl/journalctl remain collection configuration.
                    for name in removed:
                        assert f"/usr/local/sbin/{name}" not in command, path
                        assert f"/usr/local/libexec/{name}" not in command, path
                        assert f"/usr/local/bin/{name}" not in command, path
                    assert "porelo-host-stop --stdin" not in command, path


def packages_block(tmp_path, package_inputs):
    """The up script's local package part, run against a staged set with root's paths under tmp_path."""
    unused, environment = package_inputs
    text = (ROOT / "build/rehearse-move.sh").read_text()
    begin = text.index('if [ -n "$digest" ]; then\n')
    end = text.index("\nfi\n", begin) + 4
    root = tmp_path / "root"
    root.mkdir()
    block = text[begin:end].replace("/root/", f"{root}/")
    done, staged = stage(tmp_path, environment)
    assert done.returncode == 0, done.stderr
    staging = tmp_path / "remote-staging"
    staging.mkdir()
    subprocess.run(["tar", "-C", str(staged), "-cf", str(staging / "porelo-packages.tar"), "."], check=True)
    digest = subprocess.run(
        ["sha256sum", str(staged / "SHA256SUMS")], capture_output=True, text=True, check=True
    ).stdout.split()[0]
    script = "set -euo pipefail\nstaging=$1 digest=$2\n" + block

    def run(given_digest=digest):
        return subprocess.run(
            ["bash", "-c", script, "up", str(staging), given_digest], capture_output=True, text=True, check=False
        )

    return run, root, staging, digest


def test_rehearse_move_takes_its_vm_tool_from_build():
    """Prevent the rehearsal calling the VM tool from the role directory the collection no longer holds."""
    text = (ROOT / "build/rehearse-move.sh").read_text()
    assert "vm=$root/build/porelo-vm" in text and "roles/vm_pool/files/porelo-vm" not in text
    assert (ROOT / "build/porelo-vm").is_file()


def test_staged_packages_reach_up_as_its_local_packages_and_pins(tmp_path, package_inputs):
    """Prevent a rehearsal installing a published host program in place of the staged one."""
    run, root, staging, digest = packages_block(tmp_path, package_inputs)
    done = run()
    assert done.returncode == 0, done.stderr
    inventory = (root / "porelo-host-inventory.yml.tmp").read_text()
    assert f"    porelo_local_packages: {root}/porelo-packages-{digest}\n" in inventory
    assert '    porelo_host_version: "0.5.1~snapshot.2"\n' in inventory
    assert '    porelo_version: "0.5.1~snapshot.1"\n' in inventory
    assert not (staging / "porelo-packages.tar").exists()


def unstaged_block(tmp_path, index, answer=0):
    """The up script's package part with no local packages, its channel index served by a stand-in curl."""
    text = (ROOT / "build/rehearse-move.sh").read_text()
    begin = text.index('if [ -n "$digest" ]; then\n')
    end = text.index("\nfi\n", begin) + 4
    root = tmp_path / "root"
    root.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "index").write_text(index)
    curl = bin_dir / "curl"
    curl.write_text(f'#!/bin/sh\necho "$*" >> {tmp_path}/curl.args\ncat {tmp_path}/index\nexit {answer}\n')
    curl.chmod(0o755)
    script = "set -euo pipefail\nstaging=/nonexistent digest=\n" + text[begin:end].replace("/root/", f"{root}/")
    environment = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False, env=environment)
    inventory = root / "porelo-host-inventory.yml.tmp"
    asked = tmp_path / "curl.args"
    return done, inventory.read_text() if inventory.exists() else "", asked.read_text() if asked.exists() else ""


def test_without_local_packages_up_takes_the_newest_snapshots(tmp_path):
    """Prevent a rehearsal asking the snapshots channel for the roles' release version, which it does not hold."""
    index = "".join(
        f"Package: {name}\nVersion: {version}\nArchitecture: amd64\n\n"
        for name, version in [
            ("porelo", "0.5.1~snapshot.99"),
            ("porelo-host", "0.5.1~snapshot.508"),
            ("porelo", "0.5.1~snapshot.508"),
            ("porelo-agent-pi", "0.5.1~snapshot.600"),
            ("porelo-host", "0.5.1~snapshot.100"),
        ]
    )
    done, inventory, asked = unstaged_block(tmp_path, index)
    assert done.returncode == 0, done.stderr
    assert "/dists/snapshots/main/binary-amd64/Packages" in asked
    assert '    porelo_version: "0.5.1~snapshot.508"\n' in inventory
    assert '    porelo_host_version: "0.5.1~snapshot.508"\n' in inventory
    assert "porelo_local_packages" not in inventory
    assert "porelo 0.5.1~snapshot.508" in done.stdout


def test_without_local_packages_a_channel_without_porelo_stops_up(tmp_path):
    """Prevent up starting on the roles' defaults when the channel's index names no Porelo."""
    done, inventory, unused = unstaged_block(tmp_path, "Package: porelo-host\nVersion: 0.5.1~snapshot.1\n\n")
    assert done.returncode != 0
    assert "holds no porelo" in done.stderr


def test_without_local_packages_an_unreadable_channel_stops_up(tmp_path):
    """Prevent up starting on the roles' defaults when the channel's index cannot be read."""
    done, inventory, asked = unstaged_block(tmp_path, "", answer=22)
    assert done.returncode != 0
    assert "/dists/snapshots/main/binary-amd64/Packages" in asked
    assert "porelo_version" not in inventory


def test_remote_package_sets_use_separate_directories(tmp_path, package_inputs):
    """Prevent a package removed from a later handover from being installed out of an old cache."""
    run, root, unused_staging, digest = packages_block(tmp_path, package_inputs)
    (root / f"porelo-packages-{digest}").mkdir()
    (root / f"porelo-packages-{digest}/stale.deb").write_text("left from an older set")
    assert run().returncode == 0
    assert not (root / f"porelo-packages-{digest}/stale.deb").exists()
    converge = yaml.safe_load((ROOT / "extensions/molecule/default/converge.yml").read_text())[0]
    assert "hash('sha256')" in converge["vars"]["converge_remote_packages"]


def test_a_package_set_other_than_the_staged_one_is_refused(tmp_path, package_inputs):
    """Prevent up running on packages that changed on their way to the host."""
    run, root, unused_staging, digest = packages_block(tmp_path, package_inputs)
    other = ("0" if digest[0] != "0" else "1") + digest[1:]
    assert run(other).returncode != 0
    assert not (root / "porelo-host-inventory.yml.tmp").exists()


def test_local_installation_refreshes_its_new_repository_before_dependencies():
    """Prevent fresh hosts from failing to resolve dependencies of the supplied local packages."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    refresh = next(
        i
        for i, t in enumerate(tasks)
        if t.get("ansible.builtin.apt", {}).get("update_cache")
        and t.get("when") == "porelo_local_packages | length > 0"
    )
    install = next(i for i, t in enumerate(tasks) if t.get("register") == "__porelo_local_installed")
    assert refresh < install


def test_fetch_host_deb_reads_every_pin_it_needs_from_the_role():
    """The fetch takes version, repository, key and fingerprint from the role, never its own copy."""
    defaults = yaml.safe_load((ROOT / "roles/porelo/defaults/main.yml").read_text())
    script = (ROOT / "build/fetch-host-deb.sh").read_text()
    for pin in ("porelo_repository_url", "porelo_key_url", "porelo_key_fingerprint"):
        assert f"pinned {pin}" in script and pin in defaults
    assert defaults["porelo_key_fingerprint"] not in script and "jfrog" not in script
    assert "--with-colons --show-keys" in script and "signed-by=" in script


def test_fetch_host_deb_reads_a_plain_version_and_goes_on_to_the_key(tmp_path):
    """Prevent CI's Molecule fetching a package named by the role's Jinja default instead of the floor's version.

    The role's porelo_host_version is a template since the snapshots channel takes the newest; the fetch needs the one
    version the collection is held to, a plain Debian version, and must get past reading its pins to the key.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "curl-arguments"
    curl = bin_dir / "curl"
    curl.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {calls}\nexit 22\n")
    curl.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)}
    done = subprocess.run(
        ["sh", str(ROOT / "build/fetch-host-deb.sh"), str(tmp_path / "packages")],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert done.returncode != 0
    assert "cannot fetch Porelo's key" in done.stderr, done.stderr
    assert calls.exists(), "the pins were read, so the key was asked for"
    names = yaml.safe_load((ROOT / "roles/porelo/vars/main.yml").read_text())
    assert "pinned_var __porelo_host_floor" in (ROOT / "build/fetch-host-deb.sh").read_text()
    assert re.fullmatch(r"[0-9][A-Za-z0-9.+~-]*", names["__porelo_host_floor"])


def choose(tmp_path, floor, host, porelo=None, broken=False):
    """Run the fetch's version choice against a stand-in apt-cache holding the named versions."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    index = {"porelo-host": host, "porelo": host if porelo is None else porelo}
    rows = "\n".join(
        f'[ "$last" = {name} ] && {{'
        + "".join(f" echo ' {name} | {v} | https://x snapshots/main amd64 Packages';" for v in versions)
        + " :; }"
        for name, versions in index.items()
    )
    stub = bin_dir / "apt-cache"
    stub.write_text(f"#!/bin/sh\nfor last; do :; done\n{rows}\nexit {100 if broken else 0}\n")
    stub.chmod(0o755)
    # The tools image has no dpkg; the stand-in orders the snapshot numbers the fixtures use, never real Debian rules.
    compare = bin_dir / "dpkg"
    compare.write_text(
        f"#!{sys.executable}\nimport operator, sys\n"
        "assert sys.argv[1] == '--compare-versions'\n"
        "def key(v):\n"
        "    # As dpkg, which only warns of a malformed version and lets it win.\n"
        "    parts = v.replace('~snapshot.', '.').split('.')\n"
        "    return tuple(int(p) for p in parts) if all(p.isdigit() for p in parts) else (999,)\n"
        "ops = {'ge': operator.ge, 'gt': operator.gt}\n"
        "sys.exit(0 if ops[sys.argv[3]](key(sys.argv[2]), key(sys.argv[4])) else 1)\n"
    )
    compare.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "FETCH_HOST_DEB_FUNCTIONS_ONLY": "1"}
    script = ROOT / "build/fetch-host-deb.sh"
    return subprocess.run(
        ["sh", "-c", '. "$1"; newest_version "$2" -q', "sh", str(script), floor],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


FLOOR = "0.5.1~snapshot.575"


def test_fetch_takes_the_newest_version_not_below_the_floor(tmp_path):
    """Prevent the Molecule run testing the floor while hosts install the newest host program."""
    done = choose(tmp_path, FLOOR, ["0.5.1~snapshot.575", "0.5.1~snapshot.616", "0.5.1~snapshot.600"])
    assert done.stdout == "0.5.1~snapshot.616\n", done


def test_fetch_takes_the_floor_itself_when_nothing_newer_is_there(tmp_path):
    """Prevent a red run while the floor is the newest version published."""
    assert choose(tmp_path, FLOOR, [FLOOR]).stdout == FLOOR + "\n"


def test_fetch_fails_when_the_index_cannot_be_listed(tmp_path):
    """Prevent a broken apt-cache passing for an index that holds nothing."""
    done = choose(tmp_path, FLOOR, [FLOOR], broken=True)
    assert done.returncode != 0 and done.stdout == ""
    assert "apt-cache cannot list" in done.stderr, done


def test_fetch_skips_a_host_version_without_porelo_at_it(tmp_path):
    """Prevent pairing the newest host program with a porelo that was never published beside it."""
    host = ["0.5.1~snapshot.575", "0.5.1~snapshot.616", "0.5.1~snapshot.620"]
    done = choose(tmp_path, FLOOR, host, porelo=["0.5.1~snapshot.575", "0.5.1~snapshot.616"])
    assert done.stdout == "0.5.1~snapshot.616\n", done


def test_fetch_ignores_index_lines_that_are_no_plain_version(tmp_path):
    """Prevent an index answer reaching apt's download as an option or a command."""
    done = choose(tmp_path, FLOOR, ["--print-uris", "9;echo", "0.5.1~snapshot.616"])
    assert done.stdout == "0.5.1~snapshot.616\n", done


@pytest.mark.parametrize("host", [[], ["0.5.1~snapshot.574", "0.4.0~snapshot.900"]])
def test_fetch_fails_naming_the_floor_when_nothing_reaches_it(tmp_path, host):
    """Prevent a run that silently tests nothing newer than a floor the index no longer reaches."""
    done = choose(tmp_path, FLOOR, host)
    assert done.returncode != 0 and done.stdout == ""
    assert FLOOR in done.stderr, done
