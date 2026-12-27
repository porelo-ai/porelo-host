"""Prevent a Molecule run testing a stale privileged package or accepting an unclean host."""

import json
import re
import subprocess
import sys
from pathlib import Path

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


def test_local_host_package_is_required_before_staging(tmp_path, package_inputs, stage):
    """Refuse a run that could silently fall back to a different published host program."""
    unused, environment = package_inputs
    environment.pop("PORELO_HOST_DEB")
    done, dest = stage(environment)
    assert done.returncode != 0 and "PORELO_HOST_DEB" in done.stderr
    assert not dest.exists()


def test_both_local_programs_and_their_exact_versions_are_staged(tmp_path, package_inputs, stage):
    host, environment = package_inputs
    done, dest = stage(environment)
    assert done.returncode == 0, done.stderr
    assert (dest / "porelo-host.deb").read_bytes() == host.read_bytes()
    assert (dest / "porelo.deb").exists()
    assert (dest / "porelo-host.version").read_text().strip() == "0.5.1~snapshot.2"
    assert (dest / "porelo.version").read_text().strip() == "0.5.1~snapshot.1"


def test_a_different_package_cannot_impersonate_the_host_program(tmp_path, package_inputs, stage):
    """Prevent installing the wrong local artifact as the privileged host program."""
    host, environment = package_inputs
    host.write_text(json.dumps({"Package": "unrelated", "Version": "1"}))
    done, dest = stage(environment)
    assert done.returncode != 0 and "PORELO_HOST_DEB" in done.stderr
    assert not dest.exists()


def test_multiline_versions_never_reach_inventory(tmp_path, package_inputs, stage):
    """Prevent package metadata from injecting additional host inventory settings."""
    host, environment = package_inputs
    host.write_text(json.dumps({"Package": "porelo-host", "Version": "1\nextra: setting"}))
    done, dest = stage(environment)
    assert done.returncode != 0 and "Version" in done.stderr
    assert not dest.exists()


def test_conflicting_host_artifacts_are_refused(tmp_path, package_inputs, stage):
    """Prevent a packages directory from silently replacing the explicitly selected host build."""
    unused, environment = package_inputs
    (Path(environment["PORELO_HOST_PACKAGES"]) / "other-host.deb").write_text(
        json.dumps({"Package": "porelo-host", "Version": "0.5.1~snapshot.1"})
    )
    done, dest = stage(environment)
    assert done.returncode != 0 and "conflicting" in done.stderr
    assert not dest.exists()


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


def test_fetch_host_deb_reads_every_pin_it_needs_from_the_role():
    """The fetch takes version, repository, key and fingerprint from the role, never its own copy."""
    defaults = yaml.safe_load((ROOT / "roles/porelo/defaults/main.yml").read_text())
    script = (ROOT / "build/fetch-host-deb.sh").read_text()
    for pin in ("porelo_repository_url", "porelo_key_url", "porelo_key_fingerprint", "porelo_key_sha256"):
        assert f"pinned {pin}" in script and pin in defaults
    assert defaults["porelo_key_fingerprint"] not in script and "jfrog" not in script
    assert "--with-colons --show-keys" in script and "signed-by=" in script


def test_fetch_host_deb_reads_a_plain_version_floor():
    """Prevent CI's Molecule fetching a package named by the role's Jinja default instead of the floor's version.

    The role's porelo_host_version is a template since the snapshots channel takes the newest; the fetch needs the one
    version the collection is held to, a plain Debian version.
    """
    names = yaml.safe_load((ROOT / "roles/porelo/vars/main.yml").read_text())
    assert "pinned_var __porelo_host_floor" in (ROOT / "build/fetch-host-deb.sh").read_text()
    assert re.fullmatch(r"[0-9][A-Za-z0-9.+~-]*", names["__porelo_host_floor"])


def choose(tmp_path, floor, host, porelo=None, client=None, broken=False):
    """Run the fetch's version choice against a stand-in apt-cache holding the named versions."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    index = {
        "porelo-host": host,
        "porelo": host if porelo is None else porelo,
        "porelo-client": host if client is None else client,
    }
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


def test_fetch_skips_a_version_without_porelo_client_at_it(tmp_path):
    """Prevent a half-published version, whose porelo cannot be installed, winning over a whole older one."""
    host = ["0.5.1~snapshot.575", "0.5.1~snapshot.616", "0.5.1~snapshot.620"]
    done = choose(tmp_path, FLOOR, host, client=["0.5.1~snapshot.575", "0.5.1~snapshot.616"])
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


# The Build stages what fetch-host-deb.sh downloads and nothing else: a scenario that installs a staged package the fetch
# never takes passes only with a hand-over beside it, and is red on GitHub's runner.
def test_every_staged_package_a_scenario_installs_is_one_the_fetch_downloads():
    import re

    script = (ROOT / "build/fetch-host-deb.sh").read_text()
    fetched = set(re.findall(r"^for package in ([^;]+);", script, re.M)[0].split())
    fetched |= set(re.findall(r"download (porelo-[a-z-]+)\b", script))
    installed = {
        name
        for path in (ROOT / "extensions/molecule").glob("*/*.yml")
        for name in re.findall(r"converge_remote_packages \}\}/([a-z-]+)\.deb", path.read_text())
    }
    assert installed and installed <= fetched, f"staged but never fetched: {sorted(installed - fetched)}"
