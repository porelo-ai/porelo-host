"""What an idle host is: settled memory, its readings, its hardware, its packages and what a run changed."""

import json
import re

from .machine import SERVICES, UNITS
from .report import put

PATHS = ("/", "/var/lib", "/var/cache", "/home", "/var/lib/containers", "/var/lib/porelo-host")


def settled(machine):
    """Pause, then require three close readings within 24 seconds, in addition to the first pause."""
    machine.pause(5)
    window = []
    for _ in range(12):
        groups = machine.groups()
        values = {key: value["current"] for key, value in groups.items() if key in UNITS or key == "host"}
        if not values or any(v is None for v in values.values()):
            return "cgroup memory is unavailable"
        # What is in use as well: a service starting takes over the cache under a still total.
        values.update(
            {
                (key, "anon"): value["anon"]
                for key, value in groups.items()
                if (key in UNITS or key == "host") and value.get("anon") is not None
            }
        )
        window = [earlier for earlier in window if earlier.keys() == values.keys()][-2:] + [values]
        if len(window) == 3 and all(
            max(reading[key] for reading in window) - min(reading[key] for reading in window)
            <= max(1024**2, value // 100)
            for key, value in values.items()
        ):
            return None
        machine.pause(2)
    return "memory did not settle within 24 seconds"


def readings(machine, report, step, sample, why=None):
    """Keep each observation, including absent peaks and paths, with its own step and unit."""
    why = why or settled(machine)
    groups = machine.groups()
    for subject, values in (groups or {"host": {"current": None, "peak": None}}).items():
        for name, value in values.items():
            put(
                report,
                f"memory.{name}",
                None if why else value,
                step,
                sample=sample,
                subject=subject,
                why=why or "cgroup file is unavailable",
            )
    for path in PATHS:
        try:
            value = machine.disk(path)
        except OSError:
            value = None
        put(
            report,
            "disk.used",
            None if why else value,
            step,
            sample=sample,
            subject=path,
            why=why or "path is unavailable",
        )


def facts(machine, report, given):
    """Select hardware fields from kernel files, without reading host or network identities."""
    cpu = machine.read("/proc/cpuinfo") or ""
    model = re.search(r"(?m)^model name\s*:\s*(.+)$", cpu)
    flags = set(" ".join(re.findall(r"(?m)^flags\s*:\s*(.+)$", cpu)).split())
    memory = re.search(r"(?m)^MemTotal:\s+([0-9]+) kB$", machine.read("/proc/meminfo") or "")
    system = dict(re.findall(r"^([A-Z_]+)=(.*)$", machine.read("/etc/os-release") or "", re.M))
    values = {
        "cpu.model": model[1] if model else None,
        "cpu.count": len(re.findall(r"(?m)^processor\s*:", cpu)) or None,
        "cpu.virtualization": (" ".join(sorted(flags & {"vmx", "svm"})) or "none") if cpu else None,
        "memory.total": int(memory[1]) * 1024 if memory else None,
        "kernel": (machine.read("/proc/sys/kernel/osrelease") or "").strip() or None,
        "system": " ".join(system.get(k, "").strip('"') for k in ("ID", "VERSION_ID")).strip() or None,
        "kvm": machine.kvm(),
        "provider": given.get("provider"),
        "offer": given.get("offer"),
    }
    manifest = machine.collection / "MANIFEST.json"
    galaxy = machine.collection / "galaxy.yml"
    if manifest.exists():
        values["collection.version"] = json.loads(manifest.read_text())["collection_info"]["version"]
    else:
        version = re.search(r"(?m)^version:\s*(\S+)", galaxy.read_text())
        values["collection.version"] = version[1].strip("\"'") if version else None
    for field, value in values.items():
        put(report, field, value, "machine", why="not available" if value is None else None)
    disks = [
        p for p in sorted(machine.path("/sys/block").glob("*")) if not re.fullmatch(r"(?:loop|ram|zram)[0-9]+", p.name)
    ]
    for disk in disks:
        for field, path, factor in (("disk.size", "size", 512), ("disk.rotational", "queue/rotational", 1)):
            text = machine.read(f"/sys/block/{disk.name}/{path}") or ""
            value = int(text.strip()) * factor if re.fullmatch(r"[0-9]+\s*", text) else None
            if field == "disk.rotational" and value is not None:
                value = bool(value) if value in (0, 1) else None
            put(report, field, value, "machine", subject=disk.name, why="not available")
    if not disks:
        for field in ("disk.size", "disk.rotational"):
            put(report, field, None, "machine", why="no block device reported")


def versions(machine, report, step):
    """Keep installed podman and Porelo package versions, including their absence."""
    packages = machine.packages()
    selected = {name: version for name, version in packages.items() if name == "podman" or name.startswith("porelo")}
    selected.setdefault("podman", None)
    selected.setdefault("porelo", None)
    for name, version in sorted(selected.items()):
        put(report, "package.version", version, step, subject=name, why="not installed")


def differences(report, before, after):
    """Name residual changes; existing account names never enter the result."""
    for kind in before:
        for way, names in (("added", after[kind] - before[kind]), ("removed", before[kind] - after[kind])):
            private = kind == "directories" and any(p.startswith("/home/") and p[6:] not in SERVICES for p in names)
            put(
                report,
                f"changes.{kind}.{way}",
                None if private else sorted(names),
                "after",
                why="change includes a person's directory",
            )
