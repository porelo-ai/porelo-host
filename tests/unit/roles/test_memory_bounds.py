"""The memory bounds of a host's people and services: together they never exceed the host, or the answer says so."""

import json
import subprocess

import pytest
import yaml
from test_porelo_host_check import LIMITS, ROLE, SCRIPT, ask, machine

GIB = 1024**2
ROLES = ROLE.parents[1]
KEPT_SERVICES = {"forge", "runner", "matrix", "telemetry"}
POOL = {"systems": ["ubuntu"], "accounts": 1, "memory": 1536}


def host(root, gib, people=(), gone=(), more=None):
    """A machine of this many GiB and 16 processors, with the records of these people; gone ones have no account."""
    passwd = "root:x:0:0:root:/root:/bin/bash\n" + "".join(
        f"{login}:x:{uid}:{uid}::/home/{login}:/bin/bash\n" for uid, login in enumerate(people, 1001)
    )
    files = {
        "proc/meminfo": f"MemTotal: {int(gib * GIB)} kB\n",
        "proc/cpuinfo": "".join(f"processor : {n}\n" for n in range(16)) + "flags : fpu vmx\n",
        "etc/passwd": passwd,
        "etc/porelo-host/people/purged": "left\n",
    }
    files |= {f"etc/porelo-host/people/{login}.conf": "" for login in (*people, *gone)}
    return machine(root, files | (more or {}))


def bounds(root, code=0, **choices):
    """The answer of --bounds for these choices, a host with its telemetry and a homeserver unless said otherwise."""
    done = subprocess.run(
        ["python3", str(SCRIPT), "--root", str(root), "--bounds"]
        + ["--choices", json.dumps({"installation": "host", "telemetry": True, "matrix": True} | choices)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == code, done.stdout + done.stderr
    return json.loads(done.stdout)


def together(answer):
    """Every bound of the host in KiB, with what is left to the system."""
    return (
        LIMITS["bounds"]["system_mib"] * 1024
        + answer["people"] * answer["person_kib"]
        + answer["machine_kib"]
        + sum(answer["services"].values())
    )


@pytest.mark.parametrize("people", [None, 1, 7])
@pytest.mark.parametrize("telemetry", [True, False])
@pytest.mark.parametrize("features", [{}, {"forge": True}, {"kvm": True}, {"forge": True, "kvm": True, "pool": POOL}])
@pytest.mark.parametrize("gib", [4, 16, 32, 128])
def test_the_bounds_together_never_exceed_the_host_or_the_answer_says_so(tmp_path, gib, features, telemetry, people):
    """Harm: one person's work ends another's, or the forge, while the host says it cannot happen."""
    answer = bounds(host(tmp_path, gib), people=people, telemetry=telemetry, **features)
    assert answer["holds"] == (together(answer) <= gib * GIB), answer
    assert answer["person_kib"] >= LIMITS["bounds"]["least_person_mib"] * 1024
    # What everybody holds leaves room for root's own login below user.slice, and for the system above it.
    everybody = answer["people"] * answer["person_kib"] + sum(answer["services"].values())
    spare = LIMITS["bounds"]["system_mib"] * 1024 // 2
    assert not answer["holds"] or everybody + spare <= answer["user_kib"] <= gib * GIB - answer["machine_kib"] - spare


@pytest.mark.parametrize(
    ("gib", "forge", "people"), [(16, False, 3), (32, True, 2), (32, False, 7), (64, True, 10), (128, True, 26)]
)
def test_with_no_number_set_each_person_gets_at_least_four_gib(tmp_path, gib, forge, people):
    """Harm: a team's second person gets no account."""
    answer = bounds(host(tmp_path, gib), forge=forge)
    assert (answer["holds"], answer["people"]) == (True, people)
    assert answer["person_kib"] >= 4 * GIB


def test_a_machine_too_small_is_set_up_with_one_gib_a_person_and_the_check_only_warns(tmp_path):
    """Harm: hosts that work today can no longer be set up, or a login has no memory at all."""
    root = host(tmp_path, 8)
    answer = bounds(root, forge=True)
    assert (answer["holds"], answer["people"], answer["person_kib"]) == (False, 1, GIB)
    code, unused, found = ask(root, forge=True, telemetry=True, matrix=True)
    assert code == 0 and found["people_memory"]["state"] == "warn" and found["people_memory"]["do"]
    assert "people_memory" not in ask(host(tmp_path / "large", 64), forge=True, telemetry=True, matrix=True)[2]


def test_a_number_worked_out_is_raised_to_the_people_there_and_a_set_one_below_them_is_refused(tmp_path):
    """Harm: an update stops on a small host, or the bounds add up to more than the machine has."""
    root = host(tmp_path, 16, people=("ann", "bea", "cy"), gone=("left",))
    answer = bounds(root, forge=True)
    assert (answer["people"], answer["meant"], answer["there"]) == (3, 1, 3)
    assert bounds(root, code=1, forge=True, people=2)["there"] == 3
    assert bounds(root, forge=True, people=3)["people"] == 3
    code, unused, found = ask(root, forge=True, people=2)
    assert code == 1 and found["people"]["state"] == "fail" and "3" in str(found["people"]["asked"])
    assert ask(root, forge=True, people=3)[2]["people"]["state"] == "pass"


@pytest.mark.parametrize("people", [0, -1, 1.5, "3", True, []])
def test_a_number_that_is_none_is_refused_before_anything_changes(tmp_path, people):
    """Harm: a bound of nothing, or one divided by a word, reaches systemd."""
    code, answer, found = ask(host(tmp_path, 32), people=people)
    assert code == 1 and answer["complete"] and found["people"]["state"] == "fail"
    assert "people" not in ask(host(tmp_path, 32))[2] and "people" not in ask(host(tmp_path, 32), people=None)[2]


def test_a_persons_own_computer_is_never_warned_and_never_bounded(tmp_path):
    """Harm: a laptop's own login is held to a team host's bound."""
    assert "people_memory" not in ask(host(tmp_path, 4), installation="local", person_uid=1000)[2]
    assert bounds(host(tmp_path, 4), code=2, installation="local")["ok"] is False


def test_only_services_that_run_get_a_bound_and_the_runners_holds_its_jobs(tmp_path):
    """Harm: the forge's jobs or the telemetry are ended by a bound meant for something smaller."""
    root = host(tmp_path, 64)
    assert set(bounds(root)["services"]) == {"matrix", "telemetry"}
    assert set(bounds(root, forge=True)["services"]) == KEPT_SERVICES
    assert bounds(root, forge=True)["services"]["runner"] > 2 * 8 * GIB
    assert bounds(root, forge=True, jobs=1)["services"]["runner"] < 9 * GIB


def test_a_raised_container_bound_raises_its_accounts_bound(tmp_path):
    """Harm: Forgejo is ended far below the memory its admin gave it."""
    root = host(tmp_path, 64)
    before = bounds(root, forge=True)
    after = bounds(root, forge=True, forge_memory="6G", runner_memory="2G")
    assert after["services"]["forge"] - before["services"]["forge"] == 4 * GIB
    assert after["services"]["runner"] - before["services"]["runner"] == 1.5 * GIB
    assert after["person_kib"] * after["people"] < before["person_kib"] * before["people"]


def test_a_service_that_stands_keeps_its_bound_when_the_features_leave_it_out(tmp_path):
    """Harm: an update with a shorter list of features holds a running homeserver to a person's bound."""
    accounts = {"forge": "porelo-forge", "matrix": "chat"}
    passwd = "porelo-forge:x:995:995::/home/f:/usr/sbin/nologin\nchat:x:996:996::/home/m:/usr/sbin/nologin\n"
    root = host(tmp_path, 64, more={"etc/passwd": passwd})
    assert set(bounds(root, matrix=False, accounts=accounts)["services"]) == KEPT_SERVICES
    assert set(bounds(host(tmp_path / "none", 64), matrix=False, accounts=accounts)["services"]) == {"telemetry"}


def test_the_vms_have_one_bound_and_kvm_takes_one_persons_share_more(tmp_path):
    """Harm: a person's VM through the system's libvirt takes the memory of everybody."""
    root = host(tmp_path, 64)
    assert bounds(root)["machine_kib"] == 0
    kvm = bounds(root, kvm=True)
    assert kvm["machine_kib"] == kvm["person_kib"] > 0
    pool = bounds(root, kvm=True, forge=True, pool=POOL)
    assert pool["machine_kib"] > pool["person_kib"] + POOL["memory"] * 1024


def test_the_people_whose_memory_in_use_is_above_their_new_bound_are_named(tmp_path):
    """Harm: up ends a person's work without a word beforehand."""
    cgroup = "sys/fs/cgroup/user.slice/user-100%d.slice/"
    more = {
        cgroup % 1 + "memory.current": str(20 * 1024**3),
        cgroup % 1 + "memory.stat": f"anon {20 * 1024**3}\nfile 0\nshmem 0\n",
        cgroup % 2 + "memory.current": str(20 * 1024**3),
        cgroup % 2 + "memory.stat": f"anon 4096\nfile {19 * 1024**3}\nshmem 4096\n",
    }
    answer = bounds(host(tmp_path, 32, people=("ann", "bea"), more=more), forge=True)
    assert [row["login"] for row in answer["above"]] == ["ann"]


def test_the_limits_repeat_the_forges_own_container_bounds():
    """Harm: the forge's account is held below what its container may take."""
    defaults = yaml.safe_load((ROLES / "forge/defaults/main.yml").read_text())
    assert (defaults["forge_memory"], defaults["forge_runner_memory"]) == (
        f"{LIMITS['bounds']['forge_mib'] // 1024}G",
        f"{LIMITS['bounds']['runner_mib']}M",
    )
