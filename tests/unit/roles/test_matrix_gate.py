"""Prevent direct homeserver access and socket activation under the caller's identity."""

import json
import os
import subprocess
from pathlib import Path

import jinja2
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
ROLE = ROOT / "roles/matrix"


def included(part):
    """The tasks of a part, each further part in place of its include."""
    for item in yaml.safe_load((ROLE / "tasks" / part).read_text()):
        further = item.get("ansible.builtin.include_tasks")
        yield from included(further.rsplit("/", 1)[1]) if further else [item]


def tasks():
    """Every task of the role's up, in the order main.yml includes its parts."""
    return list(included("main.yml"))


def prepare_command():
    """The gate's preparation as the role calls it."""
    text = yaml.safe_load((ROLE / "vars/main.yml").read_text())["__matrix_prepare_command"]
    expression = text.strip().removeprefix("{{").removesuffix("}}")
    return jinja2.Environment().compile_expression(expression)(matrix_transport_command="a")


# The gate is put over the host's own homeserver alone: there is no adopting of a person's standing one.
def test_the_gate_is_prepared_without_adopting():
    assert prepare_command() == ["a", "gate", "--prepare"]
    assert not (ROLE / "tasks/down_standing.yml").exists()


def test_gate_socket_and_service_keep_the_peer_boundary():
    """Prevent nonmembers reaching the gate or the gate inheriting a person's identity."""
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(ROLE / "templates"), undefined=jinja2.StrictUndefined)
    socket = env.get_template("porelo-matrix-gate.socket.j2").render(
        matrix_account="porelo-matrix", __matrix_uid=1201, porelo_host_connections={"matrix": 64}
    )
    service = env.get_template("porelo-matrix-gate@.service.j2").render(
        matrix_account="porelo-matrix",
        __matrix_uid=1201,
        __porelo_host_limits_line="services=1.0,machines=1.0,polling=1.0,retries=1.0",
    )
    for setting in (
        "ListenStream=/run/porelo-matrix/client.sock",
        "Accept=yes",
        "SocketUser=porelo-matrix",
        "SocketGroup=porelo-people",
        "SocketMode=0660",
        "DirectoryMode=0755",
        "RemoveOnStop=yes",
    ):
        assert setting in socket.splitlines()
    for setting in (
        "User=porelo-matrix",
        "ExecStart=/usr/libexec/porelo/adapters/matrix/adapter "
        "--limits services=1.0,machines=1.0,polling=1.0,retries=1.0 gate",
        "StandardInput=socket",
        # The socket is the output too: a log line there would stand between two answers.
        "StandardError=journal",
        "NoNewPrivileges=yes",
        "PartOf=porelo-matrix-gate.socket",
    ):
        assert setting in service.splitlines()


def test_prepare_precedes_start_and_socket_units_are_installed():
    """Prevent starting the homeserver with TCP defaults or missing gate preparation."""
    entries = tasks()
    prepare_index, prepare = next(
        (i, t)
        for i, t in enumerate(entries)
        if t.get("ansible.builtin.command", {}).get("argv") == "{{ __matrix_prepare_command }}"
    )
    start_index = next(
        i
        for i, t in enumerate(entries)
        if t.get("ansible.builtin.systemd_service", {}).get("name") == "porelo-matrix-homeserver.service"
    )
    assert prepare_index < start_index
    assert prepare["become_user"] == "{{ matrix_account }}"
    assert prepare["ansible.builtin.command"]["creates"]
    templates = next(t for t in entries if "porelo-matrix-gate.socket" in t.get("loop", []))
    assert set(templates["loop"]) == {"porelo-matrix-gate.socket", "porelo-matrix-gate@.service"}
    assert templates["ansible.builtin.template"]["dest"] == "/etc/systemd/system/{{ item }}"
    enabled = [t["ansible.builtin.systemd_service"] for t in entries if "ansible.builtin.systemd_service" in t]
    assert any(t["name"] == "porelo-matrix-gate.socket" and t["enabled"] and t["state"] == "started" for t in enabled)


def test_homeserver_configuration_has_only_a_private_unix_listener():
    """Prevent a TCP or TLS listener from bypassing the gate."""
    entries = tasks()
    settings = next(
        t
        for t in entries
        if t.get("ansible.builtin.lineinfile", {}).get("path") == "{{ __matrix_conf }}"
        and any(isinstance(v, dict) and v.get("key") == "PORELO_MATRIX_GATE" for v in t.get("loop", []))
    )
    values = {v["key"]: v["value"] for v in settings["loop"]}
    assert values["PORELO_MATRIX_GATE"] == 1
    assert not {"port", "address", "PORELO_MATRIX_PORT", "PORELO_MATRIX_PUBLISH"} & values.keys()
    assert all(t.get("become_user") == "{{ matrix_account }}" for t in entries if "ansible.builtin.lineinfile" in t)
    assert not any("publish" in t.get("ansible.builtin.command", {}).get("argv", []) for t in entries)
    assert not any("ansible.builtin.shell" in t for t in entries)


def test_existing_tcp_units_and_person_tokens_are_removed():
    """Prevent an upgraded host retaining a TCP bypass or reusable registration credentials."""
    entries = tasks()
    retired = next(t for t in entries if "porelo-matrix-homeserver-vpn.socket" in t.get("loop", []))
    assert retired["ansible.builtin.systemd_service"]["state"] == "stopped"
    assert retired["ansible.builtin.systemd_service"]["enabled"] is False
    assert set(retired["loop"]) == {
        "porelo-matrix-homeserver-vpn.socket",
        "porelo-matrix-homeserver-vpn.service",
    }
    cleanup = next(
        t for t in entries if "host-registration-token" in str(t.get("ansible.builtin.command", {}).get("argv", []))
    )
    assert cleanup["become"] is True
    assert cleanup["become_user"] == "{{ __matrix_person }}"
    assert cleanup["ansible.builtin.command"]["argv"][:3] == ["rm", "-f", "--"]


def test_old_tcp_units_are_stopped_only_where_they_were_published():
    """Prevent a fresh host failing on the shipped, address-less unit that systemd refuses to load."""
    retired = next(t for t in tasks() if "porelo-matrix-homeserver-vpn.socket" in t.get("loop", []))
    env = jinja2.Environment()
    env.filters["split"] = str.split
    condition = env.compile_expression(retired["when"])
    for listing, acted in [
        (["porelo-matrix-homeserver-vpn.socket disabled enabled", "porelo-matrix-homeserver-vpn.service static -"], []),
        (
            ["porelo-matrix-homeserver-vpn.socket enabled enabled", "porelo-matrix-homeserver-vpn.service static -"],
            ["porelo-matrix-homeserver-vpn.socket", "porelo-matrix-homeserver-vpn.service"],
        ),
        ([], []),
    ]:
        old = {"stdout_lines": listing}
        assert [item for item in retired["loop"] if condition(item=item, __matrix_old_units=old)] == acted, listing


def test_the_transport_is_called_where_its_package_installs_it():
    """Prevent the gate, its preparation and expel calling a program the transport package does not ship."""
    shipped = "/usr/libexec/porelo/adapters/matrix/adapter"
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    assert defaults["matrix_transport_command"] == shipped
    for path in ROLE.glob("templates/*.j2"):
        assert "/usr/bin/porelo-message-transport-matrix" not in path.read_text(), path


def test_gate_gets_its_administrator_once_the_homeserver_answers():
    """Prevent a gate prepared before the homeserver ran from refusing every sign-in for want of its admin token."""
    entries = tasks()
    names = [t.get("name", "") for t in entries]
    started = names.index("Restart the Matrix homeserver now if its settings changed")
    admin = next(i for i, t in enumerate(entries) if "admin-token" in str(t.get("ansible.builtin.command", {})))
    assert admin > started
    task = entries[admin]
    assert task["ansible.builtin.command"]["argv"] == "{{ __matrix_prepare_command }}"
    assert task["ansible.builtin.command"]["creates"] == "{{ __matrix_dir }}/gate/admin-token"
    retries = jinja2.Environment().from_string(task["retries"]).render(__porelo_host_limits={"machines": "1.0"})
    assert "administrator" in task["until"] and int(retries) >= 10
    recorded = names.index("Record the completed Matrix gate preparation")
    assert recorded > admin


def test_a_gate_already_holding_its_token_passes_again():
    """Prevent every later up failing on the empty output the command gives when its creates file exists."""
    task = next(t for t in tasks() if "admin-token" in str(t.get("ansible.builtin.command", {})))
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["from_json"] = json.loads
    env.tests["skipped"] = lambda result: result.get("skipped", False)
    until = env.compile_expression(task["until"].strip())
    # ansible-core's command answers rc 0, no change and words that are no JSON when the creates file exists.
    skipped = {"rc": 0, "stdout": "skipped, since /home/porelo-matrix/gate/admin-token exists", "changed": False}
    assert until(__matrix_administrator=skipped)
    # A run that answers no administrator stays changed, so it cannot pass.
    assert "changed_when" not in task
    assert until(__matrix_administrator={"rc": 0, "stdout": '{"gate":true,"administrator":true}', "changed": True})
    assert not until(__matrix_administrator={"rc": 0, "stdout": '{"gate":true,"administrator":false}', "changed": True})
    assert not until(__matrix_administrator={"rc": 1, "stdout": "", "changed": True})


def test_the_matrix_packages_are_raised_and_a_running_homeserver_is_restarted():
    """Prevent a machine keeping an old transport, or an old homeserver running on after its package was raised."""
    install = next(t for t in tasks() if t.get("ansible.builtin.apt", {}).get("name") == "{{ __matrix_packages }}")
    assert install["ansible.builtin.apt"]["state"] == "latest"
    assert install["ansible.builtin.apt"]["fail_on_autoremove"] is True
    assert install["notify"] == "Restart the Matrix homeserver"


def test_the_transports_command_is_looked_for_before_it_is_first_run():
    """Prevent a prepared machine skipping the look with the preparation."""
    entries = tasks()
    names = [t.get("name", "") for t in entries]
    look = names.index("Look for the Matrix transport's command")
    first = next(
        i for i, t in enumerate(entries) if "__matrix_prepare_command" in str(t.get("ansible.builtin.command"))
    )
    assert look < names.index("Stop without the Matrix transport's command") < first
    assert "when" not in entries[look]


@pytest.mark.parametrize("mode", [None, 0o644, 0o755], ids=["missing", "not executable", "executable"])
def test_a_missing_transport_command_stops_naming_the_packages_and_the_path(tmp_path, mode):
    """Prevent a bare 'Error executing command' that says neither what is missing nor what stands."""
    command = tmp_path / "adapter"
    if mode is not None:
        command.write_text("#!/bin/sh\n")
        command.chmod(mode)
    query = tmp_path / "bin/dpkg-query"
    query.parent.mkdir()
    query.write_text("#!/bin/sh\necho 'porelo-matrix-homeserver 1.142'\necho 'porelo-message-transport-matrix 1.141'\n")
    query.chmod(0o755)
    play = tmp_path / "play.yml"
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "name": "Look",
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "vars": {"matrix_transport_command": str(command)},
                    "vars_files": [str(ROLE / "vars/main.yml")],
                    "tasks": [
                        {"name": "Run it", "ansible.builtin.include_tasks": str(ROLE / "tasks/transport_command.yml")}
                    ],
                }
            ]
        )
    )
    done = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(play)],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1", PATH=f"{query.parent}:{os.environ['PATH']}"),
        capture_output=True,
        text=True,
        check=False,
    )
    output = done.stdout + done.stderr
    assert (done.returncode == 0) is (mode == 0o755), output
    if mode != 0o755:
        for word in (str(command), "porelo-matrix-homeserver 1.142", "porelo-message-transport-matrix 1.141"):
            assert word in output, output
