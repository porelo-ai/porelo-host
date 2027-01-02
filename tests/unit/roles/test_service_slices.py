"""Every unit of the host's services runs in a slice that is written, so none can take the host's memory."""

import re
from pathlib import Path

import jinja2
import jinja2.nativetypes
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
VARS = yaml.safe_load((ROOT / "roles/base/vars/main.yml").read_text())
UNITS = sorted((ROOT / "roles").glob("*/templates/*.service.j2"))
# It runs once, before the network, and holds nothing afterwards.
OUTSIDE = {"porelo-host-firewall.service.j2"}
# Units the host program starts itself through systemd-run: no template of theirs could name a slice or a bound.
TRANSIENT = {
    "porelo-host-verify-0123456789abcdef.service": "judge",
    "porelo-host-org-read-key.service": "follow",
    "porelo-host-org-fetch.service": "follow",
    "porelo-host-org-signers.service": "follow",
    "porelo-host-project-file.service": "follow",
    "porelo-host-task-check.service": "judge",
}


def drop_in_of(unit):
    """The one drop-in folder of ours systemd reads for this unit: its own, or that of a prefix ending in a dash."""
    stem = unit.removesuffix(".service")
    names = {f"{stem}.service"} | {f"{stem[: at.end()]}.service" for at in re.finditer("-", stem)}
    found = names & set(VARS["__base_transient_units"])
    assert len(found) == 1, (unit, found)
    return VARS["__base_transient_units"][found.pop()]


@pytest.mark.parametrize("path", UNITS, ids=lambda path: path.name)
def test_every_service_names_a_slice_that_is_written(path):
    """Harm: systemd makes an unknown slice by itself, without any bound and without a word."""
    named = re.findall(r"(?m)^Slice=(.*)$", path.read_text())
    if path.name in OUTSIDE:
        assert named == []
        return
    assert len(named) == 1
    found = re.fullmatch(r"system-porelo-([a-z]+)\.slice", named[0])
    assert found and found[1] in VARS["__base_service_slices"]


@pytest.mark.parametrize(("unit", "slice_name"), sorted(TRANSIENT.items()))
def test_a_unit_the_host_program_starts_is_held_too(unit, slice_name):
    """Harm: one crafted push takes the host's memory from a process no unit file bounds."""
    assert drop_in_of(unit) == slice_name
    assert slice_name in VARS["__base_service_slices"]


def test_a_push_that_takes_too_much_ends_whole_and_alone():
    """Harm: half a judgement goes on, or the pushes beside it end with it."""
    judge = (ROOT / "roles/forge/templates/porelo-host-verify@.service.j2").read_text()
    drop_in = (ROOT / "roles/base/templates/porelo-host.transient.conf.j2").read_text()
    for text in (judge, drop_in):
        assert re.search(r"(?m)^MemoryMax=.+M$", text) and re.search(r"(?m)^OOMPolicy=kill$", text)


def test_a_follow_has_the_memory_git_holds_for_a_large_repository_and_waits_for_the_disk_above_it():
    """Harm: one large repository's landing stands still, or the kernel ends the follow of every project with it."""
    unit = (ROOT / "roles/porelo/templates/porelo-host-follow.service.j2").read_text()
    bounds = {name: int(mib) for name, mib in re.findall(r"(?m)^Memory(High|Max)=(\d+)M$", unit)}
    assert set(bounds) == {"High", "Max"}, bounds
    # Measured with 747,000 objects in 1 GB, git's own defaults and 4 CPUs: still at 384, through at 512.
    assert 512 <= bounds["High"] <= bounds["Max"] * 2 // 3, bounds
    assert VARS["__base_service_slices"]["follow"]["mib"] >= bounds["Max"] + VARS["__base_service_run_mib"]


def test_the_slices_stand_before_the_first_role_that_names_one_on_every_installation():
    """Harm: the telemetry's proxies or a later forge run in a slice nobody wrote."""
    rows = yaml.safe_load((ROOT / "playbooks/up.yml").read_text())[0]["tasks"]
    included = [task.get("ansible.builtin.include_role", {}) for task in rows]
    slices = included.index({"name": "porelo.host.base", "tasks_from": "service_slices"})
    assert "when" not in rows[slices]
    assert included.index({"name": "porelo.host.base", "tasks_from": "bounds"}) < slices
    assert slices < included.index({"name": "porelo.host.telemetry"})


def test_the_protection_of_an_account_is_carried_by_the_slice_above_it():
    """Harm: the forge's and the homeserver's memory is set aside in name only, and a person's work takes it."""
    text = (ROOT / "roles/base/tasks/bounds.yml").read_text()
    users = next(
        row
        for task in yaml.safe_load(text)
        if isinstance(task.get("loop"), list)
        for row in task["loop"]
        if row["name"] == "user.slice"
    )
    assert "__base_service_minimum" in users["min"] and "sum" in users["min"]
    assert set(VARS["__base_service_minimum"]) == {"forge", "matrix"}


def test_the_way_back_takes_every_slice_and_drop_in_away():
    """Harm: a machine given back keeps Porelo's units."""
    text = (ROOT / "roles/base/tasks/down.yml").read_text()
    assert "__base_service_slices" in text and "__base_transient_units" in text


def rendered(people):
    """The connections and the slices' MiB of a host for this many people, by the role's own expressions."""
    env = jinja2.nativetypes.NativeEnvironment(undefined=jinja2.StrictUndefined)
    at_once = {
        name: env.from_string(text).render(__base_people=people) for name, text in VARS["__base_connections"].items()
    }
    slices = {
        name: env.from_string(str(row["mib"])).render(__base_connections=at_once)
        for name, row in VARS["__base_service_slices"].items()
    }
    return at_once, slices


@pytest.mark.parametrize("people", [1, 10, 100])
def test_no_gate_lets_more_connections_in_than_its_slice_holds(people):
    """Harm: held connections drive the kernel round in search of memory, and the homeserver answers nobody."""
    at_once, slices = rendered(people)
    assert set(at_once) == {"web", "git", "runner", "matrix", "judge"}
    assert 6 * (at_once["web"] + at_once["git"] + at_once["runner"]) < slices["forge"]
    assert 3 * at_once["matrix"] < slices["matrix"]
    assert 50 * at_once["judge"] < slices["judge"]


@pytest.mark.parametrize("people", [1, 10])
def test_a_page_a_build_and_each_persons_clients_still_get_in(people):
    """Harm: a bound that everyday work reaches refuses the page's or a job's requests."""
    at_once = rendered(people)[0]
    assert at_once["web"] >= 64 and at_once["runner"] >= 64
    assert at_once["matrix"] >= 32 * people and at_once["git"] >= 8 * people
