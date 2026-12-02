"""Every download of a role goes through the shared rule: its own address, then porelo-files by the digest."""

import hashlib
from pathlib import Path

import pytest
import yaml
from fetching import FETCH, MIRROR, ROOT, Machine, resolved, role_vars, task

CONTENT = b"what the pin names"
DIGEST = hashlib.sha256(CONTENT).hexdigest()


def jdk(tmp_path):
    values = role_vars("forge") | {"__porelo_host_fetch": str(FETCH)}
    values["__forge_runner_jdk"] = dict(values["__forge_runner_jdk"], sha256=DIGEST)
    values["__forge_runner_jdk_dir"] = str(tmp_path / "jdk")
    values = resolved(values)
    step = task("forge", "runner.yml", "runner | Fetch the JDK once and check its pinned digest before unpacking")
    return step, values, values["__forge_runner_jdk"]["url"], Path(f"{values['__forge_runner_jdk_dir']}.tar.gz")


def pool_image(tmp_path):
    values = role_vars("vm_pool") | {"__porelo_host_fetch": str(FETCH), "item": "ubuntu"}
    values["__vm_pool_images"] = {"ubuntu": dict(values["__vm_pool_images"]["ubuntu"], sha256=DIGEST)}
    values["__vm_pool_dir"] = str(tmp_path / "pool")
    values = resolved(values)
    step = task("vm_pool", "main.yml", "Fetch each system's cloud image by its pinned digest")
    url = values["__vm_pool_images"]["ubuntu"]["url"]
    return step, values, url, Path(values["__vm_pool_dir"]) / url.rsplit("/", 1)[1]


def porelo_key(tmp_path):
    values = role_vars("porelo") | {"__porelo_host_fetch": str(FETCH), "porelo_key_sha256": DIGEST}
    values = resolved(values)
    step = task(
        "porelo",
        "install.yml",
        "install | Download Porelo's package key by its digest, from porelo-files when its own address fails",
    )
    where = tmp_path / "porelo-packages.asc"
    step = yaml.safe_load(yaml.safe_dump(step).replace("/var/cache/porelo-host/porelo-packages.asc", str(where)))
    return step, values, values["porelo_key_url"], where


CASES = [
    pytest.param(jdk, id="the runner's JDK"),
    pytest.param(pool_image, id="a pool VM's cloud image"),
    pytest.param(porelo_key, id="Porelo's key"),
]


@pytest.mark.parametrize("case", CASES)
def test_the_first_source_serves_it_once_and_a_second_run_asks_nobody(tmp_path, case):
    """Prevent a download that is made again, or reported changed, when the pinned file is already there."""
    step, values, url, dest = case(tmp_path)
    machine = Machine(tmp_path)
    machine.serves(url, 200, CONTENT)
    done, changed = machine.run(step, values)
    assert done.returncode == 0, done.stderr
    assert dest.read_bytes() == CONTENT and changed
    assert machine.asked() == [url]
    done, changed = machine.run(step, values)
    assert done.returncode == 0, done.stderr
    assert not changed and machine.asked() == [url]


@pytest.mark.parametrize("case", CASES)
def test_an_address_that_refuses_gives_way_to_the_file_in_porelo_files_by_its_digest(tmp_path, case):
    """Prevent an up stopping on a host that is down while porelo-files holds the same file."""
    step, values, url, dest = case(tmp_path)
    machine = Machine(tmp_path)
    machine.serves(url, 403)
    second = f"{MIRROR}/{DIGEST}/{url.rsplit('/', 1)[1]}"
    machine.serves(second, 200, CONTENT)
    done, changed = machine.run(step, values)
    assert done.returncode == 0, done.stderr
    assert dest.read_bytes() == CONTENT and changed
    assert machine.asked() == [url, second]


@pytest.mark.parametrize("case", CASES)
def test_a_file_of_another_digest_is_taken_from_neither_source(tmp_path, case):
    """Prevent a wrong file standing in the pin's place, from the first source or the second."""
    step, values, url, dest = case(tmp_path)
    machine = Machine(tmp_path)
    machine.serves(url, 200, b"something else")
    machine.serves(f"{MIRROR}/{DIGEST}/{url.rsplit('/', 1)[1]}", 200, b"something else too")
    done, _values = machine.run(step, values)
    assert done.returncode != 0
    assert not dest.exists()


@pytest.mark.parametrize("case", CASES)
def test_both_sources_failing_stops_the_task_and_leaves_no_file(tmp_path, case):
    """Prevent an up going on without a file it was to install."""
    step, values, url, dest = case(tmp_path)
    machine = Machine(tmp_path)
    done, _values = machine.run(step, values)
    assert done.returncode != 0 and not dest.exists()
    assert len(machine.asked()) == 2


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def test_no_role_or_playbook_downloads_by_any_other_way():
    """Prevent a fetch that has no cache, no second source and no stall limit from coming back."""
    found = []
    for path in [*(ROOT / "roles").glob("*/tasks/*.yml"), *(ROOT / "playbooks").rglob("*.yml")]:
        for step in walk(yaml.safe_load(path.read_text())):
            for module in ("ansible.builtin.get_url", "ansible.builtin.uri"):
                if module in step:
                    found.append(f"{path.relative_to(ROOT)}: {module}")
            for module in ("ansible.builtin.command", "ansible.builtin.shell"):
                body = step.get(module)
                text = " ".join(body["argv"]) if isinstance(body, dict) and "argv" in body else str(body)
                if isinstance(body, dict) and "cmd" in body:
                    text = body["cmd"]
                # A request to this machine's own forge is no download.
                if any(word in text.split() for word in ("curl", "wget")) and "https://" in text:
                    found.append(f"{path.relative_to(ROOT)}: {module} calls curl or wget")
    assert not found, found


def test_a_check_run_fetches_nothing_and_the_key_is_read_only_where_it_is_there():
    """Prevent a check run reporting a download as changed, or reading a key it never fetched."""
    for role, file, name in (
        ("vm_pool", "main.yml", "Fetch each system's cloud image by its pinned digest"),
        (
            "porelo",
            "install.yml",
            "install | Download Porelo's package key by its digest, from porelo-files when its own address fails",
        ),
    ):
        assert task(role, file, name)["when"] == "not ansible_check_mode"
    for name in ("install | Read the key's fingerprint", "install | Stop on a key without the pinned fingerprint"):
        assert task("porelo", "install.yml", name)["when"] == "__porelo_key_file.stat.exists"


def test_the_handed_over_package_install_is_given_the_time_a_slow_dpkg_needs():
    """Prevent a retry that kills dpkg in the middle of configuring a package."""
    step = task("porelo", "install.yml", "install | Install local Porelo packages together with their dependencies")
    assert "pinned_retry --attempt 1800 " in step["ansible.builtin.command"]["argv"]
