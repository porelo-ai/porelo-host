"""Prevent a Molecule scenario that omits the lifecycle acceptance or leaves the installed program diverted."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_pool_acceptance_and_follow_are_enabled():
    """Prevent a green scenario that omits the package's lifecycle acceptance."""
    tasks = yaml.safe_load((ROOT / "extensions/molecule/default/verify.yml").read_text())[0]["tasks"]
    pool = [t for t in tasks if "pool commands unavailable" in t.get("name", "")]
    assert not pool
    registers = {t["register"]: t for t in tasks if "register" in t}
    expected = {
        "verify_pool_file",
        "verify_pool_file_stat",
        "verify_pool_key",
        "verify_pool_seed",
        "verify_pool_restarts",
        "verify_pool_old",
        "verify_pool_revert_log",
    }
    assert expected <= registers.keys()
    assert all(registers[name].get("when") == "verify_vm_pool == 'on'" for name in expected)
    nested = tasks + [child for t in tasks for child in t.get("block", [])]
    follow = next(t for t in nested if t.get("ansible.builtin.include_tasks", "").endswith("/tasks/follow.yml"))
    assert follow.get("when") is not False


def test_expected_follow_refusals_are_not_counted_as_failures():
    """Prevent correct refusal paths from making native acceptance fail."""
    import ast

    source = (ROOT / "extensions/molecule/default/files/follow_act.py").read_text()
    tree = ast.parse(source)
    functions = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    namespace = {"WRONG": [], "HELPER": "/usr/sbin/porelo-host"}
    from types import SimpleNamespace

    namespace["run"] = lambda *a, **kw: SimpleNamespace(returncode=65, stdout="", stderr="refused-state")
    exec(compile(ast.Module(body=[functions["check"], functions["helper"]], type_ignores=[]), "act", "exec"), namespace)
    namespace["helper"]("org", "follow", expected=65)
    assert not namespace["WRONG"]


def test_fixture_installation_and_execution_share_restoration():
    """Prevent a failed fixture installation leaving the installed CLI diverted."""
    scenario = ROOT / "extensions/molecule/default"
    tasks = yaml.safe_load((scenario / "verify.yml").read_text())[0]["tasks"]
    blocks = [t for t in tasks if any("org_standin.yml" in str(child) for child in t.get("block", []))]
    assert any("follow.yml" in str(t) for block in blocks for t in block["block"])
    restore = yaml.safe_load((scenario / "tasks/org_standin_restore.yml").read_text())
    assert any("dpkg-divert" in str(t) and "--remove" in str(t) for t in restore)
    for block in blocks:
        assert any("org_standin_restore.yml" in str(t) for t in block.get("always", [])), block["name"]


def test_the_scenario_s_host_is_for_everybody_its_acts_admit():
    """Prevent a full host, where the follow makes no account, on a VM whose memory alone is worth one person."""
    import re

    scenario = ROOT / "extensions/molecule/default"
    acts = "".join(path.read_text() for path in sorted((scenario / "files").glob("*_act.py")))
    # The command ps has the shape of a login and is none.
    logins = {"hostadmin"} | set(re.findall(r'"([fp][a-z])"', acts)) - {"ps"}
    assert logins == {"hostadmin", "fa", "fb", "fc", "pa", "pb", "pc"}
    named = re.search(r"(?m)^ +porelo_host_people: ([0-9]+)$", (scenario / "converge.yml").read_text())
    assert named, "the inventory names no number of people"
    # A locked person keeps the account, and so the place, until the purge.
    assert int(named.group(1)) >= len(logins)


def test_a_follow_act_that_breaks_off_names_the_wrong_answers_before_it(tmp_path):
    """Prevent a crash from hiding the first wrong answer, which is what it follows from."""
    import subprocess
    import sys

    source = (ROOT / "extensions/molecule/default/files/follow_act.py").read_text()
    head = source[: source.index("def helper(")]
    act = tmp_path / "act.py"
    act.write_text(head + 'check(False, "fa to be active", "no account")\nint("")\n')
    done = subprocess.run([sys.executable, str(act), "off"], capture_output=True, text=True, check=False)
    assert done.returncode == 1
    assert "WRONG: asked fa to be active; got no account" in done.stderr
    assert "ValueError" in done.stderr


def test_every_later_up_takes_the_versions_the_first_up_left():
    """Prevent a package published during the run from turning the idempotence step red."""
    tasks = yaml.safe_load((ROOT / "extensions/molecule/default/converge.yml").read_text())[0]["tasks"]
    names = [task["name"] for task in tasks]
    (held,) = [i for i, task in enumerate(tasks) if "/etc/apt/preferences.d/" in str(task.get("ansible.builtin.shell"))]
    again = names.index("Run up on the host itself again, its steps as JSON lines")
    assert names.index("Run the first up") < held < again
    assert tasks[held]["when"] == tasks[names.index("Run the first up")]["when"]
    written = tasks[held]["ansible.builtin.shell"]["cmd"]
    assert "dpkg-query" in written and "Pin: version" in written and "Pin-Priority: 990" in written, written


def test_the_repeated_up_names_what_it_changed():
    """Prevent a red idempotence step whose log says only that something changed."""
    tasks = yaml.safe_load((ROOT / "extensions/molecule/default/converge.yml").read_text())[0]["tasks"]
    names = [task["name"] for task in tasks]
    shown = tasks[names.index("Run up on the host itself again, its steps as JSON lines") + 1]
    assert "converge_up.stdout_lines" in shown["ansible.builtin.debug"]["msg"], shown
    assert "attribute='task'" in shown["ansible.builtin.debug"]["msg"]


def test_a_failed_act_on_people_shows_their_journal_before_its_assert():
    """Prevent a failed act whose cause went with the VM."""
    for name in ("follow", "planner", "starts_hold"):
        tasks = yaml.safe_load((ROOT / f"extensions/molecule/default/tasks/{name}.yml").read_text())
        journal = next(i for i, task in enumerate(tasks) if "people_journal.yml" in str(task))
        act = next(i for i, task in enumerate(tasks) if "_act.py" in str(task.get("ansible.builtin.command")))
        ends = next(i for i, task in enumerate(tasks) if "ansible.builtin.assert" in task)
        assert act < journal < ends, name
        assert tasks[journal]["when"] == f"{tasks[act]['register']}.rc != 0", name
