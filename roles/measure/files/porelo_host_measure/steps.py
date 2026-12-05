"""The run: before, the idle shapes, the developers' tasks, the jobs and after."""

import json
import tempfile
from pathlib import Path

from .developers import (
    DEVELOPER,
    RAISE_LEVELS,
    RAISE_TASKS,
    developer_gone,
    developer_tasks,
    make_developer,
    own_homeserver,
    pressure,
    start_task,
    stub_agent,
)
from .jobs import job_step
from .machine import PROBLEMS
from .plan import handed_over, inventory_of, known_tasks, outcome, pinned
from .readings import differences, facts, readings, settled, versions
from .report import SAMPLES, SHAPES, VERSION, put

TASK_FIELDS = ("work", "memory.peak", "disk.growth", "start.time", "work.time", "cpu.time")


def run(machine, given, steps, distribution="releases", count=2, raised=False, packages=None):
    """Measure before and each requested shape, always taking down even a failed up."""
    report = {"v": VERSION, "facts": []}
    local = handed_over(machine, packages) if packages else None
    pins = local["pins"] if local else pinned(machine, distribution)
    machine.local_stub = bool(local and local["stub"])
    before = machine.snapshot()
    facts(machine, report, given)
    put(report, "distribution", distribution, "machine")
    if local:
        put(report, "packages", local["sums"], "machine")
    versions(machine, report, "before")
    tasks = known_tasks(machine.collection)
    for sample in SAMPLES:
        readings(machine, report, "before", sample)
    if "idle" in steps:
        with tempfile.TemporaryDirectory(prefix="porelo-measure-") as directory:
            inventory = Path(directory) / "inventory.json"
            for shape, (forge, room) in SHAPES.items():
                inventory.write_text(json.dumps(inventory_of(distribution, forge, room, pins)))
                stopped = None
                for sample in SAMPLES:
                    step = f"idle.{shape}"
                    if stopped:
                        put(report, "up.state", None, step, sample=sample, why=stopped)
                        put(report, "up.time", None, step, sample=sample, why=stopped)
                        readings(machine, report, step, sample, stopped)
                        continue
                    state, why, elapsed = None, None, None
                    machine.dirty = True
                    try:
                        try:
                            why = settled(machine)
                            if not why:
                                machine.stand_in_organization()
                                start = machine.clock()
                                code, output = machine.play(inventory, "up")
                                elapsed = machine.clock() - start
                                state, why = outcome(code, output, tasks)
                        except PROBLEMS:
                            why = "up could not run"
                        put(report, "up.state", state, step, sample=sample, why=why)
                        put(report, "up.time", elapsed if state else None, step, sample=sample, why=why)
                        readings(machine, report, step, sample, why)
                        stopped = why
                    finally:
                        # A signal now only asks: a down cut in two would leave what no later one reads.
                        machine.holding = True
                        code, output = machine.play(inventory, "down")
                        state, unused = outcome(code, output, tasks)
                        if code != 0 or state != "reached":
                            raise ValueError("down failed; refusing to measure over leftovers")
                        machine.dirty = False
                        machine.holding = False
                        if machine.stopping:
                            raise KeyboardInterrupt
    if "task" in steps:
        with tempfile.TemporaryDirectory(prefix="porelo-measure-") as directory:
            inventory = Path(directory) / "inventory.json"
            inventory.write_text(json.dumps(inventory_of(distribution, False, True, pins)))
            task_step(machine, report, inventory, tasks, count)
            if raised:
                raise_step(machine, report, inventory, tasks)
    if "job" in steps:
        job_step(machine, report, tasks, distribution, pins)
    for step in ("task", "agent", "job"):
        if step in ("task", "job") and step in steps:
            continue
        why = "not measured"
        if step == "agent":
            why += ": real work needs a token and a model's answer varies"
        for sample in SAMPLES:
            for field in ("work", "memory.peak", "disk.growth", "start.time", "work.time", "cpu.time"):
                put(report, field, None, step, sample=sample, why=why)
    versions(machine, report, "after")
    differences(report, before, machine.snapshot())
    return report


def raise_step(machine, report, inventory, tasks):
    """One up in the room's shape, developers added a level at a time; the count held is a fact, then all go."""
    made, held, why = [], 0, None
    machine.dirty = True
    try:
        try:
            why = settled(machine)
            if not why:
                machine.stand_in_organization()
                code, output = machine.play(inventory, "up")
                state, why = outcome(code, output, tasks)
                stub = None
                if state:
                    stub, why = stub_agent(machine)
                for level in RAISE_LEVELS if not why else ():
                    while len(made) < level and not why:
                        name = f"{DEVELOPER}-{len(made) + 1}"
                        made.append(name)
                        uid, why = make_developer(machine, stub, name)
                        for number in range(1, RAISE_TASKS + 1) if not why else ():
                            said = start_task(machine, uid, number, name)
                            if said is not None:
                                why = f"task {number} of developer {len(made)} did not start{said}"
                                break
                        if not why:
                            own_homeserver(machine, uid, name)
                    why = why or settled(machine) or pressure(machine)
                    if why:
                        break
                    held = level
                else:
                    why = why or f"the last level, {RAISE_LEVELS[-1]} developers, held"
        except PROBLEMS:
            why = "the raising could not run"
        put(report, "developers", held or None, "task", subject="raised", why=f"no level held: {why}")
        text = f"developers raised 1, 2, 4 and on, {RAISE_TASKS} stub tasks each, until {why}"
        put(report, "work", text[:240], "task", subject="raised")
    finally:
        machine.holding = True
        # Each developer is tried and down runs whatever one of them left; a leftover still ends the run after it.
        left = []
        for name in made:
            try:
                developer_gone(machine, RAISE_TASKS, name)
            except PROBLEMS:
                left.append(name)
        code, output = machine.play(inventory, "down")
        state, unused = outcome(code, output, tasks)
        if code != 0 or state != "reached":
            raise ValueError("down failed; refusing to measure over leftovers")
        if left:
            raise ValueError("a throwaway developer could not be removed; refusing to measure over leftovers")
        machine.dirty = False
        machine.holding = False
        if machine.stopping:
            raise KeyboardInterrupt


def task_step(machine, report, inventory, tasks, count):
    """Up in the room's shape, one developer's stub tasks in each sample, and down, as the idle shapes are."""
    stopped = None
    for sample in SAMPLES:
        why = stopped
        machine.dirty = True
        try:
            if not why:
                try:
                    why = settled(machine)
                    if not why:
                        machine.stand_in_organization()
                        code, output = machine.play(inventory, "up")
                        state, why = outcome(code, output, tasks)
                        if state:
                            why = developer_tasks(machine, report, sample, count)
                            stopped = why
                        else:
                            stopped = why
                except PROBLEMS:
                    why = stopped = "the task step could not run"
            if why:
                for field in TASK_FIELDS:
                    if not any(r["step"] == "task" and r.get("sample") == sample and r["field"] == field
                               for r in report["facts"]):  # fmt: skip
                        put(report, field, None, "task", sample=sample, why=why)
        finally:
            machine.holding = True
            developer_gone(machine, count)
            code, output = machine.play(inventory, "down")
            state, unused = outcome(code, output, tasks)
            if code != 0 or state != "reached":
                raise ValueError("down failed; refusing to measure over leftovers")
            machine.dirty = False
            machine.holding = False
            if machine.stopping:
                raise KeyboardInterrupt
