"""Every podman call as a service account reaches that account's user manager by its session bus."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
ROLES = ROOT / "roles"


def test_every_runtime_the_roles_set_names_its_session_bus_beside_it():
    """Prevent a role from leaving podman to fall back to the cgroupfs manager, which crun refuses."""
    found = set()
    for path in sorted([*ROLES.rglob("*.yml"), *ROLES.glob("*/files/*"), *ROLES.glob("*/files/*/*.py")]):
        # porelo-setup.sh is Porelo's own, fetched by its pin and tested there.
        if path.is_dir() or path.name == "porelo-setup.sh":
            continue
        text = path.read_text()
        for runtime in re.findall(
            r"XDG_RUNTIME_DIR[=:] ?\"?(/run/user/(?:\{\{ [^}]+ \}\}|\$\(id -u\)|[^\s\"\\]+))", text
        ):
            assert f"DBUS_SESSION_BUS_ADDRESS=unix:path={runtime}/bus" in text or (
                f'DBUS_SESSION_BUS_ADDRESS: "unix:path={runtime}/bus"' in text
            ), f"{path.relative_to(ROOT)} sets XDG_RUNTIME_DIR={runtime} without its session bus"
            found.add(path.relative_to(ROLES).as_posix())
    assert found == {
        "forge/tasks/down.yml",
        "forge/tasks/register.yml",
        "forge/vars/main.yml",
        "matrix/tasks/down_account.yml",
        "matrix/vars/main.yml",
        "measure/files/porelo_host_measure/developers.py",
        "porelo/vars/main.yml",
        "telemetry/tasks/down.yml",
        "telemetry/tasks/local.yml",
        "telemetry/vars/main.yml",
    }


def up_tasks(role, part="main.yml"):
    """Every task of a role's up, in the order its parts are included, each included part in place of its include."""
    found = []
    for item in yaml.safe_load((ROLES / role / "tasks" / part).read_text()):
        included = item.get("ansible.builtin.include_tasks")
        found.extend(up_tasks(role, included.rsplit("/", 1)[1]) if included else [item])
    return found


def test_the_roles_wait_for_each_service_accounts_bus_before_its_containers():
    """Prevent a missing user manager from surfacing as crun's cgroup error instead of the account's name."""
    for role, task in (
        ("forge", "accounts | Wait for each account's user manager and its session bus"),
        ("matrix", "Wait for the homeserver account's user manager and its session bus"),
        ("telemetry", "account | Wait for its user manager and its session bus"),
    ):
        tasks = up_tasks(role)
        names = [item.get("name", "") for item in tasks]
        waiting = tasks[names.index(task)]["ansible.builtin.wait_for"]
        assert waiting["path"].startswith("/run/user/") and waiting["path"].endswith("/bus")
        assert "has no session bus" in waiting["msg"]
        started = tasks[names.index(task) - 1]["ansible.builtin.systemd_service"]
        assert started["name"].startswith("user@") and started["state"] == "started"
        linger = next(i for i, name in enumerate(names) if "linger" in name)
        first_account_task = min(i for i, item in enumerate(tasks) if "environment" in item)
        assert linger < names.index(task) - 1 and names.index(task) < first_account_task


def test_matrix_down_stops_the_homeserver_unit_only_through_a_running_manager():
    """Prevent down from failing at systemctl --user where a runtime directory has no user manager behind it."""
    tasks = yaml.safe_load((ROLES / "matrix/tasks/down_account.yml").read_text())
    probe = next(item for item in tasks if item.get("register") == "__matrix_down_runtime")
    assert probe["ansible.builtin.stat"]["path"].endswith("/bus")
    stop = next(item for item in tasks if "__matrix_down_runtime.stat.issock | default(false)" in item.get("when", []))
    assert stop["ansible.builtin.systemd_service"]["scope"] == "user"
