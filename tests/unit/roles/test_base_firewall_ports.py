"""Guard which ports the base role's firewall opens on the public interfaces."""

import json
from pathlib import Path

import jinja2
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def rules(**variables):
    """The firewall's rules as the base role writes them, with its defaults and these variables."""
    env = jinja2.Environment(trim_blocks=True, lstrip_blocks=True)
    env.filters["comment"] = lambda text: f"# {text}"
    env.filters["to_json"] = json.dumps
    defaults = yaml.safe_load((ROOT / "roles/base/defaults/main.yml").read_text())
    template = env.from_string((ROOT / "roles/base/templates/firewall.nft.j2").read_text())
    return template.render(
        {k: v for k, v in defaults.items() if not isinstance(v, str) or "{{" not in v},
        ansible_managed="managed",
        __base_public=["eth0"],
        **variables,
    ).splitlines()


def test_only_ssh_is_open_on_the_public_interfaces_by_default():
    """Prevent a host opening a UDP port nobody asked for."""
    assert not [line for line in rules() if "udp" in line]


def test_further_udp_ports_open_before_everything_else_is_dropped():
    """Prevent a tunnel's port named for a host staying closed, or opening after the final drop."""
    lines = [line.strip() for line in rules(base_public_udp_ports=[51820, 51821])]
    opened = lines.index("udp dport { 51820, 51821 } accept")
    assert opened < lines.index("drop")


def test_an_admin_setting_up_a_host_is_not_blocked_and_a_block_ends_soon():
    """Prevent the person who sets a host up, opens its page and refreshes it in one minute being locked out for long:
    a window's setup as the admin's login was seen blocked at a burst of ten."""
    lines = [line.strip() for line in rules()]
    for family, field in (("4", "ip saddr"), ("6", "ip6 saddr")):
        assert (
            f"tcp dport 22 update @ssh_rate{family} {{ {field} limit rate over 10/minute burst 30 packets }} "
            f"add @ssh_blocked{family} {{ {field} }} drop"
        ) in lines
    timeouts = {}
    for at, line in enumerate(lines):
        if line.startswith("set ssh_blocked"):
            body = lines[at + 1 : lines.index("}", at)]
            timeouts[line.split()[1]] = [entry for entry in body if entry.startswith("timeout ")]
    assert timeouts == {"ssh_blocked4": ["timeout 5m"], "ssh_blocked6": ["timeout 5m"]}


@pytest.mark.parametrize("ports", [["51820; accept"], [0], [65536], ["51820"], [True]])
def test_a_port_that_is_no_whole_number_from_1_to_65535_is_refused(ports):
    """Prevent text or a bad number reaching the rules through the variable."""
    tasks = yaml.safe_load((ROOT / "roles/base/tasks/firewall.yml").read_text())
    check = next(task for task in tasks if "base_public_udp_ports" in str(task.get("ansible.builtin.assert", "")))
    env = jinja2.Environment()
    env.tests["integer"] = lambda value: isinstance(value, int) and not isinstance(value, bool)
    env.tests["boolean"] = lambda value: isinstance(value, bool)
    for condition in check["ansible.builtin.assert"]["that"]:
        if not env.compile_expression(condition)(base_public_udp_ports=ports, item=ports[0]):
            return
    pytest.fail(f"{ports} passed every condition")
