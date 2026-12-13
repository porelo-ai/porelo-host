"""What a run is given and what up answers: the inventory, the packages to install and the lines contract."""

import hashlib
import http.client
import json
import re


def known_tasks(collection):
    """Only names written in the collection can become a stop reason; never a command's arbitrary text."""
    names = set()
    for path in [*collection.glob("playbooks/*.yml"), *collection.glob("roles/*/tasks/*.yml")]:
        for name in re.findall(r"^\s*- name: (.+)$", path.read_text(), re.M):
            if "{{" not in name and len(name) < 200:
                names.add(name)
                if "roles" in path.parts:
                    names.add(f"{path.parents[1].name} : {name}")
                    names.add(f"porelo.host.{path.parents[1].name} : {name}")
    return names


def outcome(code, output, tasks):
    """Read the lines contract, discarding messages and every unknown field."""
    states = []
    for line in output.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("v") != 1:
            continue
        state = row.get("state")
        if state == "failed":
            task = row.get("task")
            return None, task if isinstance(task, str) and task in tasks else "unrecognized stop task"
        if state in ("ok", "changed", "waiting"):
            states.append(state)
    if states and states[-1] == "waiting":
        return "waiting", None
    if code == 0 and states:
        return "reached", None
    return None, "up did not report reaching its end"


# The snapshots channel holds no release, so a run from it names the newest Porelo and host program it holds; apt still
# checks what it installs against the channel's signature.
CHANNEL = "https://fuinorg.jfrog.io/artifactory/porelo-dist-deb/dists/{}/main/binary-amd64/Packages"


def pinned(machine, distribution):
    """The package versions up is to install: none named for releases, the channel's newest for snapshots."""
    if distribution != "snapshots":
        return {}
    try:
        index = machine.fetch(CHANNEL.format(distribution), 120).decode("utf-8")
    except (OSError, http.client.HTTPException, UnicodeDecodeError) as error:
        raise ValueError("the snapshots channel's index could not be read") from error
    newest = {}
    for stanza in index.split("\n\n"):
        fields = dict(re.findall(r"(?m)^(Package|Version): (\S+)$", stanza))
        name, version = fields.get("Package"), fields.get("Version")
        if name in ("porelo", "porelo-host") and re.fullmatch(r"[0-9][A-Za-z0-9.+:~_-]*", version or ""):
            newest[name] = max(newest.get(name, version), version, key=debian_order)
    if set(newest) != {"porelo", "porelo-host"}:
        raise ValueError("the snapshots channel names no porelo or no porelo-host")
    return {"porelo_version": newest["porelo"], "porelo_host_version": newest["porelo-host"]}


# The packages build/stage-packages.sh stages: <package>.deb and <package>.version, SHA256SUMS over every file.
STAGED = re.compile(r"([0-9a-f]{64})  \./([a-z0-9][a-z0-9+.-]*\.(?:deb|version))")


def handed_over(machine, directory):
    """A local hand-over checked by its sums, as the channel is by its signature; its pins, its sums' digest, its stub."""
    if not directory.startswith("/"):
        raise ValueError("the handed-over packages must be an absolute directory")
    sums = machine.read(directory.rstrip("/") + "/SHA256SUMS")
    if not sums:
        raise ValueError("the handed-over packages hold no SHA256SUMS")
    listed = {}
    for line in sums.splitlines():
        found = STAGED.fullmatch(line)
        if not found:
            raise ValueError("SHA256SUMS of the handed-over packages has a line of another shape")
        listed[found[2]] = found[1]
    place = machine.path(directory)
    files = {entry.name for entry in place.iterdir() if entry.name != "SHA256SUMS"}
    if files != set(listed):
        raise ValueError("the handed-over packages and their SHA256SUMS name different files")
    for name, digest in listed.items():
        if hashlib.sha256((place / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"the handed-over {name} does not match its SHA-256")
    versions = {}
    for name in ("porelo", "porelo-host"):
        if f"{name}.deb" not in listed or f"{name}.version" not in listed:
            raise ValueError(f"the handed-over packages hold no {name}")
        versions[name] = (place / f"{name}.version").read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"[0-9][A-Za-z0-9.+:~_-]*", versions[name]):
            raise ValueError(f"the handed-over {name} has no valid version")
    pins = {
        "porelo_version": versions["porelo"],
        "porelo_host_version": versions["porelo-host"],
        "porelo_local_packages": directory.rstrip("/"),
    }
    digest = hashlib.sha256(sums.encode("utf-8")).hexdigest()
    return {"pins": pins, "sums": digest, "stub": "porelo-agent-stub.deb" in listed}


def debian_order(version):
    """Enough of Debian's order for Porelo's versions: digits as numbers, and a tilde before everything, even the end."""
    key = []
    for part in re.findall(r"[0-9]+|~|[^0-9~]+", version):
        key.append((0, 0, "") if part == "~" else (2, int(part), "") if part.isdigit() else (1, 0, part))
    return key + [(0.5, 0, "")]


def inventory_of(distribution, forge, room, pins=None):
    """This run's own inventory for one shape, and no person's."""
    return {
        "all": {
            "hosts": {
                "localhost": {
                    "ansible_connection": "local",
                    "porelo_host_inventory_version": 3,
                    "porelo_host_installation": "host",
                    "porelo_host_name": "measure",
                    "porelo_host_distribution": distribution,
                    "porelo_host_features": (["matrix"] if room else []) + (["forge"] if forge else []),
                    # A measuring host has no person who could certify a task, so it is in the host's test mode:
                    # its developers' tasks start uncertified, which up says loudly and down takes away.
                    "porelo_host_test_switches": ["start-uncertified"],
                    "porelo_host_test_why": "porelo-host-measure: a measuring host, given back after the run",
                    **(pins or {}),
                }
            }
        }
    }
