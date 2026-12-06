"""The Ubuntu packages the Build installs before Molecule are one pinned list, and a weekly job proposes its moves."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LIST = "packages/ubuntu-26.04.list"
# What the Molecule job needs by name; package-list.sh pins these and everything apt installs with them.
NAMED = ["libvirt-daemon-system", "qemu-system-x86", "qemu-utils", "dnsmasq-base", "virt-install", "xorriso"]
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
    assert set(NAMED) <= names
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


def test_a_weekly_job_proposes_the_list_the_archive_offers_now():
    update = workflow("update.yml")
    # PyYAML reads the key on as True.
    triggers = update.get("on", update.get(True))
    crons = [entry["cron"] for entry in triggers["schedule"]]
    assert len(crons) == 1 and crons[0].split()[2:4] == ["*", "*"] and crons[0].split()[4] != "*", "weekly"
    assert "workflow_dispatch" in triggers
    job = update["jobs"]["packages"]
    assert job["runs-on"] == "ubuntu-26.04"
    assert job["permissions"] == {"contents": "write", "pull-requests": "write"}
    # A line continued by a backslash is read as one.
    run = re.sub(r"\\\n\s*", "", "\n".join(str(step.get("run", "")) for step in job["steps"]))
    assert f"bash .github/scripts/package-list.sh ubuntu-26.04 {' '.join(NAMED)} >" in run
    assert LIST in run
    assert "update/packages-ubuntu-26.04" in run
    assert (ROOT / ".github/scripts/package-list.sh").is_file()
    exempt = [e["file"] for e in yaml.safe_load((ROOT / "downloads.yml").read_text())["exempt"]]
    assert ".github/scripts/package-list.sh" in exempt, "its apt-get install only simulates"
