"""Prevent a rehearsal installing a stale package or accepting an unclean host; run by hand, never by the Build."""

import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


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
    stand_in = bin_dir / "curl"
    stand_in.write_text(f'#!/bin/sh\necho "$*" >> {tmp_path}/curl.args\ncat {tmp_path}/index\nexit {answer}\n')
    stand_in.chmod(0o755)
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
