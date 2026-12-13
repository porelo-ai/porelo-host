"""The person's Matrix port, which Porelo reads from /etc/porelo-host/local.json (a contract with Core and Matrix)."""

import sys
from pathlib import Path

import pytest
from ansible.errors import AnsibleFilterError

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "plugins/filter"))
from local_matrix_port import local_matrix_port  # noqa: E402


def listener(address, port):
    """One line of ss -Hltn."""
    return f"LISTEN 0      4096   {address}:{port}      0.0.0.0:*\n"


def test_with_no_listener_the_lowest_port_of_the_range_is_taken():
    """Prevent a port outside the agreed range, or none, when nothing listens."""
    assert local_matrix_port("") == 8448


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "[::1]", "0.0.0.0", "[::]", "*", "[::ffff:127.0.0.1]", "0.0.0.0%lo", "[::]%eth0"]
)
def test_a_port_held_on_either_loopback_alone_or_on_a_wildcard_is_skipped(address):
    """Prevent the person's socket failing to bind both 127.0.0.1 and ::1 at the port it was given."""
    assert local_matrix_port(listener(address, 8448)) == 8449


@pytest.mark.parametrize("address", ["192.0.2.5", "127.0.0.53%lo", "[fe80::1]%eth0", "[2001:db8::1]"])
def test_a_port_held_on_another_address_is_free_for_the_loopbacks(address):
    """Prevent a resolver's or another interface's listener taking a port the loopbacks can still bind."""
    assert local_matrix_port(listener(address, 8448)) == 8448


def test_the_lowest_free_port_is_taken_past_held_ones():
    held = listener("127.0.0.1", 8448) + listener("[::1]", 8449) + listener("*", 8451)
    assert local_matrix_port(held) == 8450


def test_with_every_port_held_it_stops_naming_the_range():
    """Prevent up writing a port that another listener holds when the whole range is taken."""
    every = "".join(listener("*", port) for port in range(8448, 9000))
    with pytest.raises(AnsibleFilterError, match="8448 to 8999"):
        local_matrix_port(every)


def test_the_held_ports_are_given_for_the_check_right_before_writing():
    held = listener("127.0.0.1", 9001) + listener("[::1]", 8448) + listener("192.0.2.5", 8500)
    assert local_matrix_port(held, held=True) == [8448, 9001]


@pytest.mark.parametrize(
    "text", ["unexpected output", "LISTEN 0 4096 localhost:http *:*", "LISTEN 0 4096 1.2.3.4:x *:*"]
)
def test_output_it_cannot_read_stops_rather_than_counting_a_port_free(text):
    """Prevent a changed ss output letting a held port count as free."""
    with pytest.raises(AnsibleFilterError, match="ss -Hltn"):
        local_matrix_port(text)
