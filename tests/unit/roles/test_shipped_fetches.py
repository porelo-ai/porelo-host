"""Hold what reaches a person's host to each file's own address: Porelo's second copies serve Porelo's builds alone."""

import json
import re
import subprocess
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
    # Porelo's own setup script, which the build brings by its digest, is no text of this repository.
    if path.is_file() and "__pycache__" not in path.parts and path.name != "porelo-setup.sh"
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
    assert len(SHIPPED) > 100 and ROOT / "roles/forge/tasks/jdk.yml" in SHIPPED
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
    assert own >= 3 and other >= 1, "the search finds the addresses that are there"


def task(role, file, name):
    steps = yaml.safe_load((ROOT / "roles" / role / "tasks" / file).read_text())
    return next(step for step in steps if step["name"] == name)


FETCHES = [
    pytest.param("forge", "jdk.yml", "jdk | Fetch the JDK once and check its pinned digest before unpacking"),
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


LIMITS = yaml.safe_load((ROOT / "playbooks/vars/limits.yml").read_text())


def environment():
    result = Environment()
    result.tests["succeeded"] = lambda r: not r.get("failed", False)
    result.tests["regex"] = lambda value, pattern: re.search(pattern, value) is not None
    return result


def tries_again(step, result):
    """Whether Ansible asks again after this result, the until read as Ansible reads it: a variable is its template."""
    until = step["until"].strip()
    if until in LIMITS:
        settled = environment().from_string(LIMITS[until]).render(**{step["register"]: result}, **LIMITS)
        return settled.strip() != "True"
    names = ("__porelo_host_unanswered",)
    return not environment().compile_expression(until)(**{step["register"]: result, **{n: LIMITS[n] for n in names}})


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


def test_each_processor_gets_the_jdk_of_the_one_version():
    """Prevent a job's Java being another processor's, and one of the two archives raised alone."""
    pin = yaml.safe_load((ROOT / "roles/forge/vars/main.yml").read_text())["__forge_runner_jdk"]
    fetch = task("forge", "jdk.yml", "jdk | Fetch the JDK once and check its pinned digest before unpacking")
    fetch = fetch["ansible.builtin.get_url"]
    for processor, word in (("x86_64", "x64"), ("aarch64", "aarch64")):
        names = {"__forge_runner_jdk": pin, "__forge_processor": {"stdout": processor}}
        url, checksum = (Environment().from_string(fetch[key]).render(**names) for key in ("url", "checksum"))
        number, build = pin["version"].split("+")
        assert url.endswith(f"/jdk-{number}%2B{build}/OpenJDK25U-jdk_{word}_linux_hotspot_{number}_{build}.tar.gz")
        assert checksum == f"sha256:{pin[processor]['sha256']}" and re.fullmatch("sha256:[0-9a-f]{64}", checksum)
    assert pin["x86_64"]["sha256"] != pin["aarch64"]["sha256"]


@pytest.mark.parametrize(
    ("release", "processor", "removed"),
    [
        ('JAVA_VERSION="25.0.5.1"\nOS_ARCH="x86_64"\n', "aarch64", True),
        ('OS_ARCH="x86_64"\n', "x86_64", False),
        ('OS_ARCH="aarch64"\n', "aarch64", False),
        ("", "aarch64", False),
    ],
)
def test_a_jdk_of_another_processor_is_replaced_and_the_right_one_kept(tmp_path, release, processor, removed):
    """Prevent a machine set up by an earlier version keeping a Java it cannot start, and one refetching a good one."""
    (tmp_path / "release").write_text(release)
    argv = task("forge", "jdk.yml", "jdk | Read the processor the JDK that is there was built for")
    argv = [
        word.replace("{{ __forge_runner_jdk_dir }}", str(tmp_path)) for word in argv["ansible.builtin.command"]["argv"]
    ]
    built = subprocess.run(argv, capture_output=True, text=True, check=True).stdout.strip()
    step = task("forge", "jdk.yml", "jdk | Remove a JDK built for another processor")
    assert step["ansible.builtin.file"] == {"path": "{{ __forge_runner_jdk_dir }}", "state": "absent"}
    names = {"__forge_runner_jdk_built_for": {"stdout": built}, "__forge_processor": {"stdout": processor}}
    assert Environment().compile_expression(step["when"])(**names) is removed
    env = Environment()
    env.tests["changed"] = lambda result: result.get("changed", False)
    for name in (
        "Fetch the JDK once and check its pinned digest before unpacking",
        "Unpack the checked JDK into its versioned directory",
    ):
        when = env.compile_expression(task("forge", "jdk.yml", f"jdk | {name}")["when"])
        there = {"__forge_runner_jdk_before": {"stat": {"exists": True}}}
        assert when(**there, __forge_runner_jdk_removed={"changed": removed}) is removed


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


def reaching():
    """Every task of the roles that reaches the network by apt, apt-get, podman pull or get_url, with its kind."""
    found = []
    for path in sorted((ROOT / "roles").glob("*/tasks/*.yml")):
        for step in yaml.safe_load(path.read_text()):
            command = step.get("ansible.builtin.command")
            argv = command.get("argv") if isinstance(command, dict) else command
            words = " ".join(map(str, argv)) if isinstance(argv, list) else str(argv)
            if "ansible.builtin.apt" in step:
                kind = "apt"
            elif "ansible.builtin.get_url" in step:
                kind = "get_url"
            elif "apt-get" in words and ("install" in words or "update" in words):
                kind = "apt"
            elif words.startswith("podman pull"):
                kind = "pull"
            else:
                continue
            found.append(pytest.param(step, kind, id=f"{path.parent.parent.name}/{path.name}: {step['name']}"))
    return found


REACHING = reaching()


def test_the_search_for_tasks_that_reach_the_network_finds_the_known_ones():
    """Prevent the checks below passing on nothing: the apt tasks, the apt-get command, the pulls and the fetches."""
    kinds = [param.values[1] for param in REACHING]
    assert kinds.count("get_url") == 2 and kinds.count("pull") == 1 and kinds.count("apt") >= 10


@pytest.mark.parametrize(("step", "kind"), REACHING)
def test_every_task_that_reaches_the_network_has_a_time_limit_and_tries_again(step, kind):
    """Prevent a hung mirror or registry stopping an up for good, and a task added later without the same care."""
    # get_url bounds itself by its own parameter; apt, the apt-get command and the pulls by the task keyword.
    modules = [value for value in step.values() if isinstance(value, dict)]
    limit = step.get("timeout") or next((module["timeout"] for module in modules if "timeout" in module), None)
    assert limit, "no timeout"
    assert field(limit, "1.0") > 0 and field(limit, "2.0") == 2 * field(limit, "1.0")
    assert all(step.get(key) for key in ("register", "retries", "delay", "until")), "no retries, delay and until"
    assert field(step["retries"], "0.1") == 1 and field(step["retries"], "1.0") > 1
    assert field(step["delay"], "1.0") > 0
    named = {"apt": "apt", "pull": "pull"}.get(kind)
    if named:
        # One register and one condition for all of a kind, so no task writes the expression out itself.
        assert step["until"].strip() == f"__porelo_host_{named}_settled", "tries again by the one named condition"
        assert step["register"] == f"__porelo_host_{named}_tried"


@pytest.mark.parametrize(("step", "kind"), [param for param in REACHING if param.values[1] == "apt"])
def test_apt_tries_again_on_the_network_failing_and_not_on_what_waiting_cannot_mend(step, kind):
    """Prevent minutes of waiting for a missing package or a held dpkg lock, and one dropped fetch ending an up."""
    for again in (
        {"failed": True, "msg": "apt-get update failed: E: Failed to fetch http://x/y  Could not resolve 'x'"},
        {"failed": True, "msg": "Could not fetch updated apt files: Err:1 http://x Connection timed out"},
        {"failed": True, "msg": "non-zero return code", "stderr": "E: Failed to fetch http://x/y  Unable to connect"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch http://x/y  503  Service Unavailable"},
        {"failed": True, "msg": "x", "stderr": "W: Temporary failure resolving 'archive.example'"},
    ):
        assert tries_again(step, again), again
    for stop in (
        {"changed": True, "msg": ""},
        {"failed": True, "msg": "No package matching 'nosuch' is available"},
        {"failed": True, "msg": "x", "stderr": "E: Unable to locate package nosuch"},
        {"failed": True, "msg": "x", "stderr": "E: Version '9.9' for 'porelo' was not found"},
        {"failed": True, "msg": "Failed to lock apt for exclusive operation: could not get lock"},
        {"failed": True, "msg": "x", "stderr": "E: Could not get lock /var/lib/dpkg/lock-frontend. Held by process 7"},
        {"failed": True, "msg": "x", "stderr": "E: Unable to correct problems, you have held broken packages."},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch http://x/y  404  Not Found [IP: 192.0.2.1 80]"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch http://x/y  401  Unauthorized [IP: 192.0.2.1 80]"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch http://x/y  407  Proxy Authentication Required"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch https://x/y  410  Gone [IP: 192.0.2.1 443]"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch https://x/y  429  Too Many Requests [IP: ::1 443]"},
        # apt's own lines for a 4xx whose reason is empty, and for a reason in lower case.
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch http://x/y  418   [IP: 127.0.0.1 18431]"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch http://x/y  418  [IP: 127.0.0.1 18431]"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch http://x/y  404  not found [IP: 192.0.2.1 80]"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch http://x/y  418"},
        {
            "failed": True,
            "msg": "x",
            "stderr": "E: Failed to fetch https://x/y  Certificate verification failed: The certificate is NOT "
            "trusted. [IP: 192.0.2.1 443]",
        },
    ):
        assert not tries_again(step, stop), stop


@pytest.mark.parametrize(("step", "kind"), [param for param in REACHING if param.values[1] == "apt"][:1])
def test_apt_tries_again_on_a_5xx_whose_address_names_port_443_and_on_a_held_lists_lock(step, kind):
    """Prevent a status read from the port, and an up ended by apt's daily refresh holding the package lists."""
    for again in (
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch https://x/y  503  Unavailable [IP: 1.2.3.4 443]"},
        {"failed": True, "msg": "x", "stderr": "E: Failed to fetch https://x/y  Connection failed [IP: 1.2.3.4 443]"},
        {"failed": True, "msg": "x", "stderr": "E: Could not get lock /var/lib/apt/lists/lock. Held by 7"},
        {
            "failed": True,
            "msg": "x",
            "stderr": "E: Failed to fetch http://x/y  Operation too slow. Less than 10 bytes/sec transferred the last "
            "400 seconds [IP: 192.0.2.1 80]",
        },
    ):
        assert tries_again(step, again), again
    assert not tries_again(
        step, {"failed": True, "msg": "x", "stderr": "E: Could not get lock /var/lib/dpkg/lock-frontend"}
    ), "the dpkg lock is waited for by its own timeout"


PULLS = [param for param in REACHING if param.values[1] == "pull"]


@pytest.mark.parametrize(("step", "kind"), PULLS)
def test_a_pull_tries_again_on_a_5xx_or_no_answer_and_stops_on_what_waiting_cannot_mend(step, kind):
    """Prevent minutes of retries for a wrong digest, a refused certificate or a 4xx, and an outage ending an up."""
    host = "dial tcp 192.0.2.1:443: "
    for again in (
        {"failed": True, "stderr": "Error: copying image: received unexpected HTTP status: 503 Service Unavailable"},
        {"failed": True, "stderr": "Error: ... received unexpected HTTP status: 502 Bad Gateway"},
        {"failed": True, "stderr": "Error: ... received unexpected HTTP status: 504 Gateway Timeout"},
        {"failed": True, "stderr": f"Error: pinging container registry x: Get https://x/v2/: {host}connection refused"},
        {"failed": True, "stderr": f"Error: initializing source docker://x: {host}i/o timeout"},
        {"failed": True, "stderr": "Error: ... net/http: TLS handshake timeout"},
        {"failed": True, "stderr": "Error: ... read tcp 10.0.0.2:5000->192.0.2.1:443: read: connection reset by peer"},
        {"failed": True, "stderr": "Error: ... dial tcp: lookup x on 10.0.0.1:53: no such host"},
        {"failed": True, "stderr": "Error: copying blob: unexpected EOF"},
        {"failed": True, "stderr": "Error: blob: invalid status code from registry 500 (Internal Server Error)"},
        {"failed": True, "stderr": 'Error: reading blob: StatusCode: 503, ""'},
    ):
        assert tries_again(step, again), again
    for stop in (
        {"changed": True, "rc": 0, "stdout": "sha256:abc"},
        {"failed": True, "stderr": "Error: ... received unexpected HTTP status: 404 Not Found"},
        {"failed": True, "stderr": "Error: copying blob: invalid status code from registry 404 (Not Found)"},
        {"failed": True, "stderr": "Error: ... received unexpected HTTP status: 429 Too Many Requests"},
        {"failed": True, "stderr": f"Error: reading manifest sha256:aa in x/y: manifest unknown, via {host}"},
        {"failed": True, "stderr": "Error: ... unauthorized: authentication required"},
        {"failed": True, "stderr": "Error: ... denied: requested access to the resource is denied"},
        {"failed": True, "stderr": f"Error: ... Get https://x/v2/: {host}x509: certificate signed by unknown"},
        {"failed": True, "stderr": "Error: ... Digest did not match, expected sha256:aa, got sha256:bb"},
        {"failed": True, "stderr": "Error: ... manifest digest sha256:aa does not match the requested sha256:bb"},
    ):
        assert not tries_again(step, stop), stop


def test_the_pre_receive_hook_keeps_its_bound_and_is_never_retried():
    """Prevent a judgment being repeated until it passes: the hook asks once, within its bound."""
    hook = text(ROOT / "roles/forge/templates/porelo-forge-pre-receive.j2")
    assert "--max-time {{ (300 * __porelo_host_limits.services" in hook
    assert "--retry" not in hook and "retries" not in hook
