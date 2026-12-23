# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
"""The host's services as the general list its summary carries, for porelo's host card and porelo-frontend."""

from __future__ import annotations

DOCUMENTATION = r"""
name: host_services
short_description: The host's services as the general list of its summary
description:
  - Builds the C(services) list of C(/etc/porelo-host/host.json) and the summary line, one entry per port a person's
    machine forwards to a Unix socket on the host.
  - Each entry is C(name), C(port), C(opens) (one of C(browser), C(git), C(messaging), C(telemetry)), C(socket) and, where the service
    has any, C(settings), which every reader passes on unread.
  - The transport's socket is the one its adapter's C(describe) reports under C(sockets).
  - Fails on a name, port, opens or socket out of shape, or on two entries sharing a name or a port, so a malformed
    summary never reaches the card.
positional: forge, room, telemetry
options:
  _input:
    description: Unused; the list is built from the options.
    type: raw
    required: true
  forge:
    description: C(web_port) and C(git_port) of the host's forge, or nothing when the host runs no forge.
    type: dict
  room:
    description: >-
      C(port), C(describe) (the transport adapter's C(describe) answer as text) and C(settings) of the host's transport,
      or nothing when the host runs none.
    type: dict
  telemetry:
    description: >-
      C(web_port), C(web_socket), C(intake_port) and C(intake_socket) of the host's telemetry, or nothing when the host
      runs none.
    type: dict
"""

EXAMPLES = r"""
services: "{{ None | porelo.host.host_services(forge={'web_port': 3000, 'git_port': 3001}, room=None) }}"
"""

RETURN = r"""
_value:
  description: The list of service entries.
  type: list
  elements: dict
"""

import json
import posixpath
import re

from ansible.errors import AnsibleFilterError

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}\Z")
# A socket path: absolute, normal (no "." or ".." part, no doubled or trailing slash), no control character.
SOCKET = re.compile(r"/[^\x00-\x1f\x7f]*[^/\x00-\x1f\x7f]\Z")
OPENS = ("browser", "git", "messaging", "telemetry")
FORGE_WEB_SOCKET = "/run/porelo-forge/web.sock"
FORGE_GIT_SOCKET = "/run/porelo-forge/git.sock"


def _port(value, what):
    # A boolean is an int to Python, never a port.
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise AnsibleFilterError(f"{what} is no port from 1 to 65535: {value!r}")
    return value


def _socket(value, what):
    if not isinstance(value, str) or not SOCKET.match(value) or posixpath.normpath(value) != value:
        raise AnsibleFilterError(f"{what} is no absolute path: {value!r}")
    return value


def _transport_socket(describe):
    try:
        answer = json.loads(describe)
    except (TypeError, ValueError) as error:
        raise AnsibleFilterError(f"the transport's describe is not JSON: {error}") from None
    sockets = answer.get("sockets") if isinstance(answer, dict) else None
    if not isinstance(sockets, list) or len(sockets) != 1 or not isinstance(sockets[0], dict):
        raise AnsibleFilterError(f"the transport's describe names not exactly one socket: {sockets!r}")
    return _socket(sockets[0].get("path"), "the transport's socket")


def host_services(_value, forge=None, room=None, telemetry=None):
    """The summary's service list: two entries each for the forge and the telemetry, one for the room, where they run."""
    for what, given in (("forge", forge), ("room", room), ("telemetry", telemetry)):
        if given is not None and not isinstance(given, dict):
            raise AnsibleFilterError(f"the {what} is no mapping: {given!r}")
    services = []
    if forge is not None:
        services.append(
            {
                "name": "forge-web",
                "port": _port(forge.get("web_port"), "the forge's web port"),
                "opens": "browser",
                "socket": FORGE_WEB_SOCKET,
            }
        )
        services.append(
            {
                "name": "forge-git",
                "port": _port(forge.get("git_port"), "the forge's git port"),
                "opens": "git",
                "socket": FORGE_GIT_SOCKET,
            }
        )
    if room is not None:
        settings = room.get("settings")
        if not isinstance(settings, dict):
            raise AnsibleFilterError(f"the transport's settings are no mapping: {settings!r}")
        services.append(
            {
                "name": "transport",
                "port": _port(room.get("port"), "the transport's port"),
                "opens": "messaging",
                "socket": _transport_socket(room.get("describe")),
                "settings": settings,
            }
        )
    if telemetry is not None:
        for name, part, opens in (("telemetry", "web", "browser"), ("otlp", "intake", "telemetry")):
            services.append(
                {
                    "name": name,
                    "port": _port(telemetry.get(f"{part}_port"), f"the telemetry's {part} port"),
                    "opens": opens,
                    "socket": _socket(telemetry.get(f"{part}_socket"), f"the telemetry's {part} socket"),
                }
            )
    return _checked(services)


def _checked(services):
    """The list as it stands, once every entry has a plain name and a known opens and no name or port is given twice."""
    names = [entry["name"] for entry in services]
    ports = [entry["port"] for entry in services]
    for entry in services:
        if not NAME.match(entry["name"]) or entry["opens"] not in OPENS:
            raise AnsibleFilterError(f"a service entry out of shape: {entry!r}")
    if len(set(names)) != len(names) or len(set(ports)) != len(ports):
        raise AnsibleFilterError(f"two services share a name or a port: {services!r}")
    return services


class FilterModule:
    """The collection's filters."""

    def filters(self):
        return {"host_services": host_services}
