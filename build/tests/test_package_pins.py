"""The Ubuntu packages the Build installs before Molecule are one pinned list, resolved from the roots beside it."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LIST = "packages/ubuntu-26.04.list"
# What the Molecule job needs by name; package-list.sh pins these and everything apt installs with them.
NAMED = (ROOT / "packages/ubuntu-26.04.roots").read_text().splitlines()
PIN = re.compile(r"[a-z0-9][a-z0-9+.-]*(:[a-z0-9]+)?=[0-9A-Za-z][A-Za-z0-9.+~:^_-]*")


def workflow(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text())


def steps(document):
    for job_name, job in document["jobs"].items():
        for step in job.get("steps", []):
            yield job_name, job, step


def test_the_list_holds_the_named_packages_and_only_pins():
    lines = (ROOT / LIST).read_text().splitlines()
    assert lines == sorted(set(lines)), "package-list.sh writes the pins sorted, once each"
    assert all(PIN.fullmatch(line) for line in lines), [line for line in lines if not PIN.fullmatch(line)]
    names = {line.split("=", 1)[0] for line in lines}
    assert NAMED and set(NAMED) <= names
    assert "virtinst" not in names, "the transitional package left virt-install unpinned"
    assert "  - packages\n" in (ROOT / "galaxy.yml").read_text(), "the collection does not ship the Build's list"


def test_the_build_installs_what_the_runner_lacks_of_the_list_and_names_no_pin_itself():
    build = workflow("build.yml")
    calls = [(job, step) for job, unused, step in steps(build) if "porelo-fetch/packages" in str(step.get("uses", ""))]
    assert calls, "the Molecule job installs its packages through porelo-fetch/packages"
    for job, step in calls:
        packages = str(step["with"]["packages"])
        found = re.fullmatch(r"\$\{\{ steps\.([a-z-]+)\.outputs\.missing \}\}", packages.strip())
        assert found, (job, packages)
        assert str(step.get("if", "")).strip() == f"steps.{found[1]}.outputs.missing != ''", job
        # The step that names the missing part is the one that reads the list.
        named = [s for j, unused, s in steps(build) if j == job and s.get("id") == found[1]]
        assert len(named) == 1 and f"done < {LIST}" in str(named[0].get("run", "")), job
    text = (ROOT / ".github/workflows/build.yml").read_text()
    assert LIST in text
    assert not re.search(r"\b(libvirt-daemon-system|qemu-system-x86|virtinst|virt-install|xorriso)=", text)
