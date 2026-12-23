"""The summary's service list, which porelo's host card and porelo-frontend's window read (a contract)."""

import json
import sys
from pathlib import Path

import pytest
from ansible.errors import AnsibleFilterError

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "plugins/filter"))
from host_services import _checked, host_services  # noqa: E402

FORGE = {"web_port": 3000, "git_port": 3001}
DESCRIBE = json.dumps(
    {"adapter": "matrix", "sockets": [{"role": "homeserver", "path": "/run/porelo-matrix/client.sock"}]}
)
ROOM = {"port": 8448, "describe": DESCRIBE, "settings": {"homeserver": "matrix.alpha.porelo.internal"}}


def test_forge_and_room_give_three_entries_with_the_agreed_keys():
    """Prevent the card and the window reading a list of another shape than the one agreed with them."""
    assert host_services(None, forge=FORGE, room=ROOM) == [
        {"name": "forge-web", "port": 3000, "opens": "browser", "socket": "/run/porelo-forge/web.sock"},
        {"name": "forge-git", "port": 3001, "opens": "git", "socket": "/run/porelo-forge/git.sock"},
        {
            "name": "transport",
            "port": 8448,
            "opens": "messaging",
            "socket": "/run/porelo-matrix/client.sock",
            "settings": {"homeserver": "matrix.alpha.porelo.internal"},
        },
    ]


TELEMETRY = {
    "web_port": 3310,
    "web_socket": "/run/porelo-telemetry/grafana.sock",
    "intake_port": 3311,
    "intake_socket": "/run/porelo-telemetry/otlp.sock",
}


def test_the_telemetry_gives_its_page_and_its_intake():
    """Prevent the window finding no page to open, or a person's machine no way to send its own data."""
    assert host_services(None, telemetry=TELEMETRY) == [
        {"name": "telemetry", "port": 3310, "opens": "browser", "socket": "/run/porelo-telemetry/grafana.sock"},
        {"name": "otlp", "port": 3311, "opens": "telemetry", "socket": "/run/porelo-telemetry/otlp.sock"},
    ]
    with pytest.raises(AnsibleFilterError, match="share a name or a port"):
        host_services(None, forge=FORGE, telemetry=dict(TELEMETRY, web_port=3000))
    with pytest.raises(AnsibleFilterError, match="intake socket is no absolute path"):
        host_services(None, telemetry=dict(TELEMETRY, intake_socket="otlp.sock"))


@pytest.mark.parametrize(
    "forge, room, names",
    [(FORGE, None, ["forge-web", "forge-git"]), (None, ROOM, ["transport"]), (None, None, [])],
)
def test_a_service_the_host_does_not_run_has_no_entry(forge, room, names):
    """Prevent a person's machine forwarding a port to a service the host does not run."""
    assert [entry["name"] for entry in host_services(None, forge=forge, room=room)] == names


@pytest.mark.parametrize(
    "forge, room, named",
    [
        ({"web_port": 3000, "git_port": 3000}, None, "share a name or a port"),
        (FORGE, dict(ROOM, port=3001), "share a name or a port"),
        ({"web_port": 0, "git_port": 3001}, None, "no port"),
        ({"web_port": 3000, "git_port": 65536}, None, "no port"),
        ({"web_port": True, "git_port": 3001}, None, "no port"),
        ({"web_port": "3000", "git_port": 3001}, None, "no port"),
        (None, dict(ROOM, describe=json.dumps({"adapter": "matrix"})), "not exactly one socket"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{"path": "a"}, {"path": "/b"}]})), "not exactly one"),
        ({"web_port": -1, "git_port": 3001}, None, "no port"),
        ({"web_port": None, "git_port": 3001}, None, "no port"),
        (None, dict(ROOM, port=False), "no port"),
        (None, dict(ROOM, describe=json.dumps({"sockets": []})), "not exactly one socket"),
        (None, dict(ROOM, describe=json.dumps({"sockets": ["/run/a.sock"]})), "not exactly one socket"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{}]})), "no absolute path"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{"path": "client.sock"}]})), "no absolute path"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{"path": "/"}]})), "no absolute path"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{"path": "/run/porelo-matrix/"}]})), "no absolute path"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{"path": "/run/../etc/a.sock"}]})), "no absolute path"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{"path": "/run/a\nb.sock"}]})), "no absolute path"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{"path": "/run/a\rb.sock"}]})), "no absolute path"),
        (None, dict(ROOM, describe=json.dumps({"sockets": [{"path": "/run/a\x00b.sock"}]})), "no absolute path"),
        (None, dict(ROOM, describe="not json"), "not JSON"),
        (None, dict(ROOM, describe=None), "not JSON"),
        (None, dict(ROOM, describe="null"), "not exactly one socket"),
        (None, dict(ROOM, settings="homeserver"), "settings are no mapping"),
        (None, dict(ROOM, settings=None), "settings are no mapping"),
        ({}, None, "no port"),
        (None, {}, "settings are no mapping"),
        ("on", None, "no mapping"),
        (None, "on", "no mapping"),
    ],
)
def test_a_list_out_of_shape_stops_up_naming_what_is_wrong(forge, room, named):
    """Prevent a malformed summary reaching the card, where porelo would refuse it or forward the wrong port."""
    with pytest.raises(AnsibleFilterError, match=named):
        host_services(None, forge=forge, room=room)


def test_two_entries_of_one_name_stop_up_though_their_ports_differ():
    """Prevent two entries of one name, where porelo connect would forward to whichever it read first."""
    web = {"name": "forge-web", "port": 3000, "opens": "browser", "socket": "/run/porelo-forge/web.sock"}
    with pytest.raises(AnsibleFilterError, match="two services share a name or a port"):
        _checked([web, dict(web, port=3002)])
