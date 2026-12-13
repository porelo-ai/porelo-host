"""Guard planning's stop even when Ansible tasks override check mode or planning raises."""

import importlib.util
import sys
import types
from pathlib import Path
from unittest.mock import Mock

import pytest

SCRIPT = Path(__file__).parents[3] / "plugins/callback/lines.py"


@pytest.fixture
def callback(monkeypatch):
    """The hook's stop is Python control flow, independent of Ansible's executor."""

    class AnsibleError(Exception):
        pass

    for name in ("ansible", "ansible.errors", "ansible.plugins", "ansible.plugins.callback", "ansible.template"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["ansible.errors"].AnsibleError = AnsibleError
    sys.modules["ansible.plugins.callback"].CallbackBase = object
    sys.modules["ansible.template"].Templar = Mock()
    monkeypatch.delenv("PORELO_HOST_LINES_FILE", raising=False)
    monkeypatch.setenv("PORELO_HOST_PLAN_ONLY", "1")
    spec = importlib.util.spec_from_file_location("plan_callback", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CallbackModule()


# A callback exception normally becomes an Ansible warning, which must not permit task execution.
@pytest.mark.parametrize("broken", [False, True])
def test_plan_stops_before_tasks_even_when_building_the_plan_fails(callback, broken):
    callback._plan = Mock(side_effect=RuntimeError("planning unavailable") if broken else None)
    with pytest.raises(SystemExit) as stopped:
        callback.v2_playbook_on_play_start(Mock())
    assert stopped.value.code == (1 if broken else 0)
    callback._plan.assert_called_once()


# The entry needs a plan line even for a playbook with no described steps.
def test_plan_only_emits_an_empty_plan_for_an_undescribed_playbook(callback, capsys):
    callback._playbook = Mock()
    callback._playbook.get_plays.return_value = []
    callback._plan()
    assert '"state": "plan"' in capsys.readouterr().out
