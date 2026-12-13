"""The check on a local installation: systemd as PID 1 and the person's own delegated controllers, no SSH host key."""

import pytest

from test_porelo_host_check import ask, machine

LOCAL = {"installation": "local", "person_uid": 1000}


def test_a_local_machine_with_systemd_and_the_persons_controllers_passes(tmp_path):
    code, answer, found = ask(machine(tmp_path, {"proc/1/comm": "systemd\n"}), **LOCAL)
    assert code == 0, answer
    assert found["systemd"]["state"] == found["delegated"]["state"] == "pass"


def test_without_systemd_as_pid_1_it_stops_naming_wsls_setting(tmp_path):
    """Prevent a WSL distribution without systemd installing sockets nothing holds."""
    code, _unused, found = ask(machine(tmp_path, {"proc/1/comm": "init\n"}), **LOCAL)
    assert code == 1 and found["systemd"]["state"] == "fail" and found["systemd"]["found"] == "init"
    assert "systemd=true under [boot] in /etc/wsl.conf" in found["systemd"]["do"]


@pytest.mark.parametrize("delegated", [None, "cpu memory\n", "memory pids\n"])
def test_without_the_persons_delegated_controllers_it_stops_rather_than_reading_them_later(tmp_path, delegated):
    """Prevent a local installation going ahead on a machine whose person's containers cannot be bounded."""
    code, _unused, found = ask(machine(tmp_path, {"proc/1/comm": "systemd\n", "delegated": delegated}), **LOCAL)
    assert code == 1 and found["delegated"]["state"] == "fail"
    assert "Delegate=cpu memory pids" in found["delegated"]["do"] and "cgroup v2" in found["delegated"]["do"]


@pytest.mark.parametrize("uid", [None, 0, 999, "1000"])
def test_a_person_without_a_uid_of_1000_or_more_never_passes_the_delegation(tmp_path, uid):
    code, _unused, found = ask(machine(tmp_path, {"proc/1/comm": "systemd\n"}), installation="local", person_uid=uid)
    assert code == 1 and found["delegated"]["state"] == "fail"


def test_cgroup_v1_on_a_local_machine_names_wsls_setting(tmp_path):
    code, _unused, found = ask(
        machine(tmp_path, {"proc/1/comm": "systemd\n", "sys/fs/cgroup/cgroup.controllers": None}), **LOCAL
    )
    assert code == 1 and found["cgroup"]["state"] == "fail"
    assert "cgroup_no_v1=all" in found["cgroup"]["do"]


def test_a_local_machine_needs_no_ssh_host_key(tmp_path):
    """Prevent a person's laptop without an SSH server failing a check only a host needs."""
    code, answer, found = ask(
        machine(tmp_path, {"proc/1/comm": "systemd\n", "etc/ssh/ssh_host_ed25519_key.pub": None}), **LOCAL
    )
    assert code == 0, answer
    assert "host_key" not in found


def test_a_host_still_needs_its_ssh_host_key_and_is_not_asked_for_systemd(tmp_path):
    code, _unused, found = ask(machine(tmp_path, {"etc/ssh/ssh_host_ed25519_key.pub": None}), installation="host")
    assert code == 1 and found["host_key"]["state"] == "fail"
    assert "systemd" not in found
