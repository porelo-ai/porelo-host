# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
"""The person's Matrix port on a local installation, read from the TCP listeners `ss -Hltn` prints."""

from __future__ import annotations

import ipaddress

from ansible.errors import AnsibleFilterError

DOCUMENTATION = r"""
name: local_matrix_port
short_description: The lowest port from 8448 to 8999 no TCP listener holds on 127.0.0.1, ::1 or a wildcard
description:
  - Reads the output of C(ss -Hltn), one listener a line, its local address and port in the fourth field.
  - A port is held when a listener holds it on C(127.0.0.1), on C(::1), on C(::ffff:127.0.0.1) or on a wildcard
    (C(0.0.0.0), C(::), C(*)), whatever interface it is bound to; a listener on any other address holds none.
  - Fails naming the range when every port in it is held, and on a line it cannot read.
positional: held
options:
  _input:
    description: The output of C(ss -Hltn).
    type: str
    required: true
  held:
    description: Return the sorted list of every held port, of any range, instead of the lowest free one.
    type: bool
    default: false
"""

EXAMPLES = r"""
port: "{{ listeners.stdout | porelo.host.local_matrix_port }}"
still_free: "{{ port not in (listeners.stdout | porelo.host.local_matrix_port(held=true)) }}"
"""

RETURN = r"""
_value:
  description: The lowest free port, an integer; with C(held), the held ports, a list of integers.
  type: raw
"""

FIRST = 8448
LAST = 8999


def _held(text):
    """The ports held on a loopback address the person's socket binds, or on a wildcard."""
    if not isinstance(text, str):
        raise AnsibleFilterError("ss -Hltn gave no text")
    held = set()
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = line.split()
        try:
            if len(fields) < 5 or fields[0] != "LISTEN":
                raise ValueError("no TCP listener")
            address, port = fields[3].rsplit(":", 1)
            if not (port.isascii() and port.isdigit() and 0 < int(port) < 65536):
                raise ValueError("no TCP port")
            # A listener bound to an interface carries its name after a percent sign, after an IPv6 one's brackets.
            address = address.split("%", 1)[0]
            if address.startswith("[") and address.endswith("]"):
                address = address[1:-1]
            ip = None if address == "*" else ipaddress.ip_address(address)
        except ValueError as error:
            raise AnsibleFilterError(f"cannot read the ss -Hltn line {line!r}: {error}") from error
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if ip is None or ip.is_unspecified or str(ip) in ("127.0.0.1", "::1"):
            held.add(int(port))
    return held


def local_matrix_port(text, held=False):
    """The lowest port of the range held on neither loopback address nor a wildcard, or every held port."""
    ports = _held(text)
    if held:
        return sorted(ports)
    for port in range(FIRST, LAST + 1):
        if port not in ports:
            return port
    raise AnsibleFilterError(f"no port from {FIRST} to {LAST} is free on both 127.0.0.1 and ::1")


class FilterModule:
    """The person's Matrix port on a local installation."""

    def filters(self):
        return {"local_matrix_port": local_matrix_port}
