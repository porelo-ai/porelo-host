"""Hold what reaches a person's host to each file's own address: Porelo's second copies serve Porelo's builds alone."""

import json
import re
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment

ROOT = Path(__file__).resolve().parents[3]
# Every part of the collection that a host runs or that says what it runs.
SHIPPED = [
    path
    for folder in ("roles", "playbooks", "plugins")
    for path in sorted((ROOT / folder).rglob("*"))
    if path.is_file() and "__pycache__" not in path.parts
]
SECOND = re.compile(r"porelo-files|porelo-images|porelo[-_](?:host_)?fetch\b|pinned_(?:fetch|retry)|apt/porelo-mirrors")
# Porelo's own: its package repository and key, its test stub, and the host the check asks for them.
OWN = re.compile(
    r"https://fuinorg\.jfrog\.io/artifactory/(?:porelo-dist-(?:deb|test)\b|api/security/keypair/porelo-packages/public)"
    r'|"always": \["fuinorg\.jfrog\.io:443"\]'
)


def text(path):
    return path.read_text(errors="replace")


def test_nothing_that_ships_names_a_second_copy_or_the_builds_fetch_scripts():
    """Prevent a person's host falling back to Porelo's Artifactory for what is not Porelo's own."""
    assert len(SHIPPED) > 100 and ROOT / "roles/forge/tasks/runner.yml" in SHIPPED
    found = [f"{path.relative_to(ROOT)}: {hit[0]}" for path in SHIPPED for hit in SECOND.finditer(text(path))]
    assert not found, found


def test_every_artifactory_address_that_ships_is_porelos_own():
    """Prevent any address of the organization's Artifactory but the package repository, its key and the test stub."""
    own = other = 0
    for path in SHIPPED:
        own += len(OWN.findall(text(path)))
        left = OWN.sub("", text(path))
        assert "fuinorg" not in left, f"{path.relative_to(ROOT)} names another Artifactory address"
        other += left.count("jfrog.invalid")
    assert own >= 5 and other >= 1, "the search finds the addresses that are there"


def task(role, file, name):
    steps = yaml.safe_load((ROOT / "roles" / role / "tasks" / file).read_text())
    return next(step for step in steps if step["name"] == name)


FETCHES = [
    pytest.param("forge", "runner.yml", "runner | Fetch the JDK once and check its pinned digest before unpacking"),
    pytest.param("porelo", "install.yml", "install | Download Porelo's package key by its digest"),
    pytest.param("vm_pool", "main.yml", "Fetch each system's cloud image by its pinned digest"),
]


def field(value, factor):
    limits = dict.fromkeys(["services", "machines", "polling", "retries"], factor)
    return int(Environment().from_string(str(value)).render(__porelo_host_limits=limits))


@pytest.mark.parametrize(("role", "file", "name"), FETCHES)
def test_each_fetch_holds_its_digest_and_follows_the_hosts_limits(role, file, name):
    """Prevent a file taken without its pin, and a slow network that one setting cannot meet."""
    step = task(role, file, name)
    fetch = step["ansible.builtin.get_url"]
    assert fetch["checksum"].startswith("sha256:{{ ")
    assert (field(fetch["timeout"], "1.0"), field(fetch["timeout"], "2.0")) == (60, 120)
    assert (field(step["retries"], "1.0"), field(step["delay"], "1.0")) == (7, 120)
    assert (field(step["retries"], "5.0"), field(step["retries"], "0.1")) == (35, 1)


def tries_again(step, result):
    environment = Environment()
    environment.tests["succeeded"] = lambda r: not r.get("failed", False)
    environment.tests["regex"] = lambda value, pattern: re.search(pattern, value) is not None
    limits = yaml.safe_load((ROOT / "playbooks/vars/limits.yml").read_text())
    until = environment.compile_expression(step["until"])
    return not until(**{step["register"]: result, "__porelo_host_unanswered": limits["__porelo_host_unanswered"]})


@pytest.mark.parametrize(("role", "file", "name"), FETCHES)
def test_each_fetch_tries_again_only_on_what_waiting_may_mend(role, file, name):
    """Prevent one outage ending the up, and fourteen minutes of waiting for a wrong pin or a missing file."""
    step = task(role, file, name)
    for again in (
        {"failed": True, "msg": "Connection failure: The read operation timed out"},
        {"failed": True, "msg": "Request failed: <urlopen error [Errno -3] Temporary failure in name resolution>"},
        {"failed": True, "msg": "Incomplete read, (rsp.length=0, cl=10, st.st_size=4) failed to read remaining 6"},
        {"failed": True, "msg": "failed to create temporary content file: The read operation timed out"},
        {"failed": True, "msg": "failed to create temporary content file: timed out"},
        {"failed": True, "msg": "failed to create temporary content file: [Errno 104] Connection reset by peer"},
        {"failed": True, "msg": "failed to create temporary content file: IncompleteRead(4096 bytes read, 10 more)"},
        {"failed": True, "msg": "Request failed", "status_code": 504, "response": "HTTP Error 504: Gateway Timeout"},
        {"failed": True, "msg": "Request failed", "status_code": 502, "response": "HTTP Error 502: Bad Gateway"},
    ):
        assert tries_again(step, again), again
    for stop in (
        {"changed": True, "status_code": 200, "msg": "OK (10 bytes)"},
        {"failed": True, "msg": "Request failed", "status_code": 404, "response": "HTTP Error 404: Not Found"},
        {"failed": True, "msg": "Request failed", "status_code": 403, "response": "HTTP Error 403: Forbidden"},
        {"failed": True, "msg": "The checksum for /tmp/x did not match sha256:aa; it was bb."},
        {
            "failed": True,
            "msg": "Request failed: <urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed>",
        },
        {"failed": True, "msg": "Destination /opt/porelo-host is not writable"},
        {"failed": True, "msg": "failed to create temporary content file: [Errno 28] No space left on device"},
        {"failed": True, "msg": "failed to create temporary content file: [Errno 13] Permission denied: '/tmp/x'"},
    ):
        assert not tries_again(step, stop), stop


def test_the_content_the_check_calls_held_is_where_the_roles_put_it():
    """Prevent the check looking for a file the roles do not make, which would fail a host that has its content."""
    held = json.loads((ROOT / "roles/check/files/limits.json").read_text())["reach"]["held"]
    forge = yaml.safe_load((ROOT / "roles/forge/vars/main.yml").read_text())
    version = forge["__forge_runner_jdk"]["version"]
    assert held["github.com:443"] == f"/opt/porelo-host/jdk-{version}/bin/java"
    pool = yaml.safe_load((ROOT / "roles/vm_pool/vars/main.yml").read_text())
    images = {image["url"].split("/")[2] + ":443": image["url"] for image in pool["__vm_pool_images"].values()}
    assert len(images) == 2
    assert {host: f"{pool['__vm_pool_dir']}/{url.rsplit('/', 1)[1]}" for host, url in images.items()} == {
        host: path for host, path in held.items() if host != "github.com:443"
    }
