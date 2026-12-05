"""Measure a disposable local host; write only selected, typed facts, never command messages."""

import argparse
import json
import os
import re
import signal
import sys
import tempfile
from pathlib import Path

from .machine import PROBLEMS
from .report import write_result
from .steps import run

STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def stopper(machine):
    """The handler of a run: one stop, at once outside a down and after it inside one, and any later one is the same stop."""

    def stop(_signum, _frame):
        if machine.stopping:
            return
        machine.stopping = True
        if not machine.holding:
            raise KeyboardInterrupt

    return stop


def main(arguments, machine):
    """Exit 1 on a refusal, 2 when the run cannot complete, 0 only after publishing the result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--given", required=True)
    parser.add_argument("--steps", choices=("idle", "task", "agent", "job"), nargs="+", default=["idle"])
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--distribution", choices=("releases", "snapshots"), default="releases")
    parser.add_argument("--tasks", type=int, choices=range(1, 13), default=2, metavar="1-12")
    parser.add_argument("--raise", dest="raised", action="store_true")
    parser.add_argument("--packages", help="a directory of handed-over packages as build/stage-packages.sh stages them")
    options = parser.parse_args(arguments)
    if options.raised and "task" not in options.steps:
        parser.error("--raise raises developers in the task step; give --steps task with it")
    return measure(options, machine)


def measure(options, machine):
    """One run on the machine, guarded and published as main maps it: 1 a refusal, 2 incomplete, 0 published."""
    lock = None
    try:
        given = json.loads(options.given)
        if not isinstance(given, dict) or set(given) - {"provider", "offer"}:
            raise ValueError("given must contain only provider and offer")
        for value in given.values():
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+()-]{0,79}", value):
                raise ValueError("provider and offer must be short labels")
        obstruction = machine.obstruction(options.fresh)
        if obstruction:
            print(obstruction, file=sys.stderr)
            return 1
        destination = Path(options.out)
        if destination.exists() or destination.is_symlink():
            print("the result file already exists", file=sys.stderr)
            return 1
        # A machine-wide exclusive file prevents two destructive runs; leftovers require inspection.
        if not os.access(destination.parent, os.W_OK):
            raise ValueError("the result file's directory cannot be written")
        previous = {number: signal.signal(number, stopper(machine)) for number in STOPS}
        lock = machine.path("/run/porelo-host-measure.lock")
        finished = False
        try:
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            except FileExistsError:
                lock = None
                print("a measuring lock remains; inspect the machine for leftovers", file=sys.stderr)
                return 1
            with tempfile.NamedTemporaryFile(mode="w", dir=destination.parent, encoding="utf-8") as stream:
                report = run(
                    machine, given, options.steps, options.distribution, options.tasks, options.raised, options.packages
                )
                write_result(stream, report, destination)
                finished = True
        finally:
            for number, handler in previous.items():
                signal.signal(number, handler)
            if lock and (finished or not machine.dirty):
                lock.unlink()
    except (KeyboardInterrupt, *PROBLEMS) as error:
        reason = str(error) if isinstance(error, ValueError) else type(error).__name__
        left = (
            "; inspect the retained /run/porelo-host-measure.lock and unfinished setup"
            if lock and lock.exists()
            else ""
        )
        print(f"measurement could not complete: {reason}{left}", file=sys.stderr)
        return 2
    return 0
