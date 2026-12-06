"""A job's load: a Maven build in parallel jobs on the host's own forge, once cold and once with the cache."""

import base64
import json
import re
import tempfile
from pathlib import Path

from . import forge_client
from .forge_client import JOB_REPOSITORY, JOB_TAG
from .machine import COLOURED, PROBLEMS
from .plan import inventory_of, outcome
from .readings import settled
from .report import put

# A job's load: porelo-buildtools at a pinned tag, built with Maven in N parallel jobs on the host's own forge, once
# cold and once with the cache, at 1, 2 and 4 jobs and past the half of the host.
JOB_COUNTS = (("1 job", 1, None), ("2 jobs", 2, None), ("4 jobs", 4, None), ("4 jobs past the half", 4, 90))
JOB_RUNS = ("cold", "with the cache")
JOB_FIELDS = ("work", "work.time", "memory.peak", "cpu.time")
JOB_WAIT = 40 * 60


def job_workflow(count, label, run):
    """N copies of one build; the cache key is the count's own, so its first run is cold and its second is not."""
    key = re.sub(r"[^a-z0-9]+", "-", label)
    parts = ", ".join(str(n) for n in range(1, count + 1))
    return (
        f"# {run}\non: push\njobs:\n  build:\n    runs-on: ubuntu-24.04\n"
        f"    strategy:\n      matrix:\n        part: [{parts}]\n    steps:\n"
        "      - uses: actions/cache@v4\n        with:\n          path: ~/.m2/repository\n"
        f"          key: measure-{key}\n"
        "      - shell: bash\n        env:\n          FORGE_TOKEN: ${{ github.token }}\n        run: |\n"
        "          set -euo pipefail\n          mkdir -p /tmp/tree\n"
        '          printf \'header = "Authorization: token %s"\\n\' "$FORGE_TOKEN" | curl -fsS -K - \\\n'
        '              "$GITHUB_SERVER_URL/api/v1/repos/$GITHUB_REPOSITORY/archive/$GITHUB_SHA.tar.gz" \\\n'
        "              | tar -xz -C /tmp/tree --strip-components=1\n"
        "          cd /tmp/tree && JAVA_HOME=$JAVA_HOME_25_X64 ./mvnw -B -s settings.xml -DskipTests package\n"
    )


# Where the host's forge keeps its data, under its account's home: the rootless volume its container mounts.
FORGE_DATA = ".local/share/containers/storage/volumes/forgejo-data/_data"
TIMED = re.compile(r"^\S+Z ")


def job_log_tail(machine, ids, lines=2):
    """The last lines of the first failed job's log the forge kept, without times or colours; "" if none is kept.

    Forgejo writes each job's log as actions_log/<repository>/<id % 256 in hex>/<id>.log and compresses a finished
    one to .log.zst; read as root from the forge's volume before the repository goes."""
    home = next(
        (line.split(":")[5] for line in (machine.read("/etc/passwd") or "").splitlines()
         if line.startswith("porelo-forge:")),
        None,
    )  # fmt: skip
    if not home:
        return ""
    for task in ids:
        if not isinstance(task, int) or isinstance(task, bool):
            continue
        base = machine.path(f"{home}/{FORGE_DATA}/actions_log/{JOB_REPOSITORY}/{task % 256:02x}/{task}.log")
        text = None
        try:
            if base.is_file() and not base.is_symlink():
                text = base.read_text(encoding="utf-8", errors="replace")
            elif base.with_name(base.name + ".zst").is_file():
                code, output = machine.command(["zstd", "-dcq", str(base) + ".zst"], 60)
                text = output if code == 0 else None
        except OSError:
            text = None
        if not text:
            continue
        kept = [COLOURED.sub("", TIMED.sub("", line)).strip() for line in text.splitlines()]
        kept = ["".join(c for c in line if c.isprintable())[:200] for line in kept if line.strip()]
        if kept:
            return " | ".join(kept[-lines:])
    return ""


def job_runs(machine, report, label, count, runner):
    """The pinned tree carried onto the forge, its build run cold and then cached; None, or why it stopped."""
    why = forge_client.carry_tree(machine)
    if why:
        return why
    for run in JOB_RUNS:
        subject = f"{label}, {run}"
        content = base64.b64encode(job_workflow(count, label, run).encode()).decode()
        commit, why = forge_client.commit_workflow(machine, content, subject, run != JOB_RUNS[0])
        if why:
            return why
        # The build's time and CPU both start once its commit stands, so a commit, or one tried again, is not
        # measured as the build; the runner takes the job no sooner than its next poll, after these two readings.
        before = machine.slice_reading(runner) if runner is not None else {"cpu": None}
        start = machine.clock()
        status, rows = None, []
        while machine.clock() - start < JOB_WAIT:
            machine.pause(15)
            rows = forge_client.workflow_runs(machine, commit)
            mine = [r.get("status") for r in rows]
            # A job has a row only once the runner took it, so a run is done when all its parts have one and ended.
            if len(mine) >= count and all(state in ("success", "failure", "cancelled", "skipped") for state in mine):
                status = "success" if all(state == "success" for state in mine) else "failure"
                break
        if status != "success":
            failed = [r.get("id") for r in rows if r.get("status") != "success"] if status else []
            tail = job_log_tail(machine, failed)
            return f"the build ended in {status or 'no answer'} within {JOB_WAIT // 60} minutes" + (
                f": {tail}" if tail else ""
            )
        after = machine.slice_reading(runner) if runner is not None else {"peak": None, "cpu": None}
        put(report, "work", f"porelo-buildtools {JOB_TAG} in {count} parallel Maven jobs", "job", subject=subject)
        put(report, "work.time", machine.clock() - start, "job", subject=subject)
        # A slice's peak cannot be set back for all readers, so after the cold run it would still be the cold run's.
        peak, why = (
            (after.get("peak"), "cgroup file is unavailable")
            if run == JOB_RUNS[0]
            else (None, "the runner's peak is still the cold run's")
        )
        put(report, "memory.peak", peak, "job", subject=subject, why=why)
        cpu = None if None in (before.get("cpu"), after.get("cpu")) else after["cpu"] - before["cpu"]
        put(report, "cpu.time", cpu, "job", subject=subject, why="cgroup file is unavailable")
    return None


def job_step(machine, report, tasks, distribution, pins):
    """Each count on a host up in the forge's shape alone, its repository gone and the host down after it."""
    for label, count, share in JOB_COUNTS:
        with tempfile.TemporaryDirectory(prefix="porelo-measure-") as directory:
            inventory = Path(directory) / "inventory.json"
            shape = inventory_of(distribution, True, False, pins)
            host = shape["all"]["hosts"]["localhost"]
            host["forge_runner_capacity"] = count
            if share is not None:
                host["porelo_host_work_share"] = share
            inventory.write_text(json.dumps(shape))
            machine.dirty = True
            made = False
            try:
                try:
                    why = settled(machine)
                    if not why:
                        machine.stand_in_organization()
                        code, output = machine.play(inventory, "up")
                        state, why = outcome(code, output, tasks)
                        if state:
                            made = True
                            why = job_runs(machine, report, label, count, machine.account("porelo-runner"))
                except PROBLEMS:
                    why = "the job step could not run"
                if why:
                    for run in JOB_RUNS:
                        subject = f"{label}, {run}"
                        for field in JOB_FIELDS:
                            if not any(r["step"] == "job" and r.get("subject") == subject and r["field"] == field
                                       for r in report["facts"]):  # fmt: skip
                                put(report, field, None, "job", subject=subject, why=why)
            finally:
                machine.holding = True
                if made:
                    try:
                        forge_client.drop_repository(machine)
                    except PROBLEMS:
                        pass
                code, output = machine.play(inventory, "down")
                state, unused = outcome(code, output, tasks)
                if code != 0 or state != "reached":
                    raise ValueError("down failed; refusing to measure over leftovers")
                machine.dirty = False
                machine.holding = False
                if machine.stopping:
                    raise KeyboardInterrupt
