"""What the tests of the roles' downloads share: a task's command as the role renders it, run against a curl that
answers from a table, so the shared rule's own scripts run for real and no network is reached."""

import os
import stat
import subprocess
import textwrap
from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined, TemplateError

ROOT = Path(__file__).resolve().parents[3]
FETCH = ROOT / ".github/actions/porelo-fetch"
MIRROR = "https://fuinorg.jfrog.io/artifactory/porelo-files/pinned"

# A curl that answers each address as the table says: `<url> <status> [<file>]`, and records what it was asked.
CURL = textwrap.dedent("""\
    #!/usr/bin/env python3
    import os, shutil, sys
    args = sys.argv[1:]
    url = args[-1]
    out = args[args.index("-o") + 1]
    with open(os.environ["FAKE_CURL_LOG"], "a") as log:
        log.write(url + "\\n")
    for line in open(os.environ["FAKE_CURL_TABLE"]).read().splitlines():
        asked, status, *file = line.split()
        if asked == url:
            if file:
                shutil.copy(file[0], out)
            print(status, end="")
            sys.exit(0)
    print("404", end="")
    """)


def environment():
    env = Environment(undefined=StrictUndefined)
    env.filters["basename"] = os.path.basename
    env.filters["dirname"] = os.path.dirname
    return env


def resolved(values):
    """Each value with its templates rendered against the others, until none changes."""
    env = environment()
    values = dict(values)
    for _step in range(8):
        values = {name: settled(env, value, values) for name, value in values.items()}
    return values


def settled(env, value, values):
    """One value rendered, or left as it is where it names what these tests do not give."""
    if not isinstance(value, str):
        return value
    try:
        return env.from_string(value).render(**values)
    except TemplateError:
        return value


def task(role, file, name):
    steps = yaml.safe_load((ROOT / "roles" / role / "tasks" / file).read_text())
    return next(step for step in steps if step["name"] == name)


def role_vars(role):
    found = {}
    for part in ("defaults", "vars"):
        found.update(yaml.safe_load((ROOT / "roles" / role / part / "main.yml").read_text()))
    return found


def render(text, values):
    return environment().from_string(text).render(**values)


class Machine:
    """A directory standing for what a role's download touches, and a curl whose table the test writes."""

    def __init__(self, tmp_path):
        self.root = tmp_path
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        curl = self.bin / "curl"
        curl.write_text(CURL)
        curl.chmod(curl.stat().st_mode | stat.S_IEXEC)
        sleep = self.bin / "sleep"
        sleep.write_text("#!/bin/sh\n")
        sleep.chmod(0o755)
        self.table = tmp_path / "table"
        self.log = tmp_path / "log"
        self.table.write_text("")
        self.log.write_text("")

    def serves(self, url, status, content=None):
        file = "-"
        if content is not None:
            file = str(self.root / f"served-{abs(hash(url))}")
            Path(file).write_bytes(content)
        with self.table.open("a") as table:
            table.write(f"{url} {status}" + ("" if content is None else f" {file}") + "\n")

    def asked(self):
        return self.log.read_text().splitlines()

    def run(self, step, values):
        """The step's command once, with the verdict its changed_when gives."""
        argv = [render(arg, values) for arg in step["ansible.builtin.command"]["argv"]]
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
            env=dict(
                os.environ,
                PATH=f"{self.bin}:{os.environ['PATH']}",
                FAKE_CURL_TABLE=str(self.table),
                FAKE_CURL_LOG=str(self.log),
            ),
        )
        verdict = environment().compile_expression(step["changed_when"])
        return done, bool(verdict(**{step["register"]: {"stderr": done.stderr, "stdout": done.stdout}}))
