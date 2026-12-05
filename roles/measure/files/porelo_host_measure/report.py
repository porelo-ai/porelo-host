"""The result: its fields and their types, and the file that holds it."""

import json
import math
import os

VERSION = 1
SHAPES = {"none": (False, False), "room": (False, True), "forge": (True, False), "both": (True, True)}
SAMPLES = ("first", "second", "third")
FIELDS = {
    "cpu.model": "text",
    "cpu.count": "count",
    "cpu.virtualization": "text",
    "memory.total": "bytes",
    "disk.size": "bytes",
    "disk.rotational": "boolean",
    "kernel": "text",
    "system": "text",
    "kvm": "boolean",
    "provider": "text",
    "offer": "text",
    "collection.version": "text",
    "distribution": "text",
    "packages": "text",
    "package.version": "text",
    "memory.current": "bytes",
    "memory.peak": "bytes",
    "memory.anon": "bytes",
    "disk.used": "bytes",
    "up.time": "seconds",
    "up.state": "text",
    "work": "text",
    "disk.growth": "bytes",
    "start.time": "seconds",
    "work.time": "seconds",
    "cpu.time": "seconds",
    "developers": "count",
    **{
        f"changes.{kind}.{way}": "names"
        for kind in ("packages", "units", "accounts", "directories")
        for way in ("added", "removed")
    },
}


def put(report, field, value, step, *, sample=None, subject=None, why=None):
    """The only route into the result: refuse unknown fields and values of the wrong type."""
    unit = FIELDS[field]
    if step not in {"machine", "before", "after", "task", "agent", "job", *(f"idle.{s}" for s in SHAPES)}:
        raise ValueError("unknown step")
    if value is None:
        if not why:
            raise ValueError("an absent value needs a reason")
    elif unit in ("bytes", "count", "seconds"):
        if type(value) not in (int, float) or value < 0 or not math.isfinite(value):
            raise ValueError("invalid number")
    elif unit == "boolean":
        if type(value) is not bool:
            raise ValueError("invalid boolean")
    elif unit == "names":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError("invalid names")
    elif not isinstance(value, str) or len(value) > 240 or any(ord(c) < 32 for c in value):
        raise ValueError("invalid text")
    row = {"field": field, "value": value, "unit": unit, "step": step}
    if sample is not None:
        if sample not in SAMPLES:
            raise ValueError("unknown sample")
        row["sample"] = sample
    if subject is not None:
        row["subject"] = subject
    if value is None:
        row["why"] = why
    report["facts"].append(row)


def write_result(stream, report, destination):
    """Write the finished result as typed JSON, private to its owner, and link it to its name only when it is whole."""
    os.chmod(stream.name, 0o600)
    json.dump(report, stream, indent=2, allow_nan=False)
    stream.write("\n")
    stream.flush()
    os.fsync(stream.fileno())
    os.link(stream.name, destination)
