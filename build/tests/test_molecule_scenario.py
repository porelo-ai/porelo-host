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
