"""Hold the Molecule check of the forge job's JDK to a JDK 25 at 25.0.5.1 or later, read as Ansible reads it."""

from pathlib import Path

import yaml
from ansible.plugins.filter.core import FilterModule
from ansible.plugins.test.core import TestModule
from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "extensions/molecule/default/tasks/resources.yml"
NAME = "Assert the JDK mounted into jobs is a JDK 25 at 25.0.5.1 or later"


def holds(stderr):
    """Whether the assertion passes for a java -version that printed this on standard error."""
    task = next(t for t in yaml.safe_load(TASKS.read_text()) if t.get("name") == NAME)
    environment = Environment(undefined=StrictUndefined)
    environment.filters.update(FilterModule().filters())
    environment.tests.update(TestModule().tests())
    variables = {"verify_job_java": {"stderr": stderr}}
    variables["verify_job_java_pattern"] = task["vars"]["verify_job_java_pattern"]
    variables["verify_job_java_version"] = environment.from_string(task["vars"]["verify_job_java_version"]).render(
        **variables
    )
    return all(environment.compile_expression(that)(**variables) for that in task["ansible.builtin.assert"]["that"])


def test_a_fixed_jdk_25_passes():
    """Keep the pinned Temurin, and every later JDK 25 update, passing."""
    assert holds('openjdk version "25.0.5.1" 2026-11-18 LTS\nOpenJDK Runtime Environment Temurin-25.0.5.1+2')
    assert holds('openjdk version "25.0.10" 2027-04-20 LTS')


def test_a_jdk_open_to_the_base64_overflow_fails():
    """Prevent a job JDK below 25.0.5.1, open to CVE-2026-114938, passing the check."""
    assert not holds('openjdk version "25.0.5" 2026-10-21 LTS')
    assert not holds('openjdk version "25.0.4.1" 2026-08-19 LTS')


def test_only_the_first_line_counts():
    """Prevent a later line naming a fixed version passing an early-access build."""
    assert not holds('openjdk version "25.0.5-ea" 2026-10-20\nOpenJDK Runtime Environment (version "25.0.5.1")')
    assert not holds('openjdk version "25.0.5.1-ea" 2026-11-24')
    assert not holds("")


def test_another_major_fails():
    """Prevent a JDK 26 passing for the JDK 25 jobs are promised."""
    assert not holds('openjdk version "26.0.1" 2027-03-17')
