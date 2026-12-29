"""Guard the taking off itself: it takes what its answer names, nothing after a refusal, and goes on after a break."""

import fcntl
import json
import shutil

import pytest
from test_installation import (  # noqa: F401 pylint: disable=unused-import
    creation_mask,
    entry,
    gvisor_calls,
    machine,
    observed,
    playbook,
)
from test_take_off_answer import (  # noqa: F401 pylint: disable=unused-import
    APT,
    FILTER,
    KEY,
    SSHD,
    account,
    call,
    everything,
    group,
    host,
    installed,
    key,
    person,
    program,
    put,
    record,
    server,
    standing,
)

# What apt would take out it names in a simulation, with the packages of the file beyond; a real call logs its names.
APT_OUT = """import sys as system
given = system.argv[1:]
if 'purge' in given or 'remove' in given:
    names = given[given.index('--') + 1:] if '--' in given else given[-1:]
    if '--simulate' in given:
        beyond = (root / 'beyond').read_text().split() if (root / 'beyond').exists() else []
        for name in names + beyond:
            print('Purg ' + name + ' [1]')
        raise SystemExit(0)
    if names == ['porelo-message-sluice-filter']:
        (root / 'filter-went').write_text(' '.join(given))
    with open(root / 'taken', 'a') as log:
        log.write(' '.join(names) + '\\n')
    left = [name for name in (root / 'standing').read_text().split() if name not in names]
    (root / 'standing').write_text('\\n'.join(left))
    raise SystemExit(0)
"""
SYSTEMCTL = """with open(root / 'told', 'a') as log:
    log.write(' '.join(sys.argv[1:]) + '\\n')
fails = root / 'systemctl-fails'
if fails.exists() and fails.read_text() == sys.argv[1]:
    fails.unlink()
    sys.stderr.write('echo marker of systemd')
    raise SystemExit(1)
"""
POLICY, KEYS = "etc/ssh/sshd_config.d/10-porelo-host.conf", "etc/ssh/authorized_keys/root"
REVOKED = "etc/ssh/porelo-revoked.krl"
RULES, UNIT = "etc/porelo-host-firewall.nft", "etc/systemd/system/porelo-host-firewall.service"
# What the playbooks do to the files the entry reads afterwards.
GONE = """    import shutil
    for name in ('features', 'people'):
        shutil.rmtree(root / 'etc/porelo-host' / name, ignore_errors=True)
    for name in ('host.yml', 'inventory.json'):
        (root / 'etc/porelo-host' / name).unlink(missing_ok=True)
    say(state='ok', play='Probe', task='echo marker', msg='')"""
FAILS = """    say(state='failed', play='Probe', task='echo marker', msg='marker of the refusal')
    raise SystemExit(2)"""


# What sshd says of its settings as a whole, which the answer's stand-in is never asked.
SSHD_CHECK = """if sys.argv[1:] == ['-t']:
    raise SystemExit(1 if (root / 'sshd-refuses').exists() else 0)
"""


@pytest.fixture
def kept(server, monkeypatch):  # noqa: F811
    """An organization's server with everything, whom only its host admin is still a member of."""
    everything(server)
    (server.root / "etc/porelo-host/people/ben.conf").unlink()
    server.accounts = [one for one in server.accounts if one.pw_name != "ben"]
    server.groups[:] = [group("porelo-people", "anna")]
    person(server, "adam", 1005, "host-admin")
    put(server.root, UNIT)
    put(server.root, REVOKED)
    program(server.root, "ssh-keygen", "raise SystemExit(1 if (root / 'revoked').exists() else 0)")
    program(server.root, "apt-get", APT_OUT + APT)
    program(server.root, "systemctl", SYSTEMCTL)
    program(server.root, "usr/sbin/sshd", SSHD_CHECK + SSHD)

    def accounts():
        # Purged with their records.
        left = {path.stem for path in (server.root / "etc/porelo-host/people").glob("*.conf")}
        return [one for one in server.accounts if one.pw_name in left or one.pw_name not in ("anna", "adam")]

    monkeypatch.setattr(server.entry.pwd, "getpwall", accounts)
    playbook(server.root, GONE)
    return server


def taken(server):  # noqa: F811
    path = server.root / "taken"
    return path.read_text().splitlines() if path.exists() else []


def told(server):  # noqa: F811
    path = server.root / "told"
    return path.read_text().splitlines() if path.exists() else []


def untouched(server):  # noqa: F811
    return not taken(server) and not told(server) and not (server.root / "observed.json").exists()


def test_a_whole_server_goes_by_the_answer_that_was_shown(kept):
    shown = call(kept, "--show")
    code, output, errors = call(kept)
    assert (code, output) == (0, shown[1]), errors
    given = observed(kept.root)
    assert given["args"][-1] == "porelo.host.down"
    settings = given["inventory"]["all"]["vars"]
    # The host admin last: until then somebody can still read what became of the others.
    assert settings["porelo_host_accounts"] == ["anna", "adam"] and settings["porelo_host_taking_off"] is True
    assert settings["base_down_groups"] == ["porelo-people"]
    # ansible-core and what came with it, and porelo itself, are the setup script's to take.
    assert taken(kept) == [FILTER, "acl jq"] and gvisor_calls(kept.root) == ["remove"]


def test_the_downloads_an_earlier_removal_kept_go_before_the_packages(kept):
    """Prevent the forge's JDK and the pool's image from staying: a feature's own removal keeps both for its next up."""
    jdk = put(kept.root, "opt/porelo-host/jdk-1/bin/java")
    images = kept.root / "var/lib/libvirt/images"
    image = put(kept.root, "var/lib/libvirt/images/porelo-pool-base-ubuntu-0123456789ab.qcow2")
    mine = put(kept.root, "var/lib/libvirt/images/porelo-pool-of-mine.qcow2")
    (kept.root / "beyond").write_text("bash")
    assert call(kept)[0] == 1 and jdk.exists() and image.exists()
    (kept.root / "beyond").unlink()
    assert call(kept)[0] == 0
    assert not (kept.root / "opt/porelo-host").exists() and list(images.iterdir()) == [mine]


@pytest.mark.parametrize("ours", [True, False])
def test_libvirt_s_networks_end_only_with_its_packages(kept, ours):
    """Prevent dnsmasq from running on after libvirt is purged, and somebody else's machines from losing their network."""
    if ours:
        record(kept, ("package", "libvirt-daemon-system"))
        (kept.root / "standing").write_text((kept.root / "standing").read_text() + "\nlibvirt-daemon-system")
    assert call(kept)[0] == 0
    assert observed(kept.root)["inventory"]["all"]["vars"]["base_down_networks"] is ours


def test_the_filter_leaves_no_settings_of_its_package(kept):
    assert call(kept)[0] == 0
    assert "purge" in (kept.root / "filter-went").read_text()


def test_a_group_that_stays_starts_nothing_when_asked_again(kept):
    """Prevent a setup script that broke off later from being refused for ever over a group somebody else is in."""
    put(kept.root, "etc/porelo-host/starts-down", "marker")
    kept.groups[:] = [group("porelo-people", "anna", "carol")]
    kept.accounts.append(account("carol", 1003))
    key(kept, "carol")
    code, output, errors = call(kept)
    assert code == 0 and '{"kind":"group","name":"porelo-people","why":"used"}' in output, errors
    assert not (kept.root / "etc/porelo-host/starts-down").exists()
    (kept.root / "observed.json").unlink()
    # The features' locks go with their records.
    for path in (kept.root / "run/porelo-features").iterdir():
        path.unlink()
    kept.groups[:] = [group("porelo-people", "carol")]
    code, output, errors = call(kept)
    assert code == 0 and not (kept.root / "observed.json").exists(), errors


def test_the_firewall_and_ssh_stay_unless_named(kept):
    assert call(kept)[0] == 0
    assert all((kept.root / name).exists() for name in (POLICY, KEYS, REVOKED, RULES, UNIT)) and not told(kept)


def test_what_porelo_host_kept_for_itself_is_gone_and_nothing_else(kept):
    other = put(kept.root, "etc/porelo-host/projects-of-mine/echo", "marker")
    assert call(kept)[0] == 0
    left = {path.name for path in (kept.root / "etc/porelo-host").iterdir()}
    assert left == {"projects-of-mine", "telemetry"} and other.read_text() == "marker"
    assert not (kept.root / "var/lib/porelo-host").exists()


def test_a_firewall_that_stays_keeps_no_folder_of_porelo_hosts(kept):
    """Prevent the setup script from taking the server for one porelo-host is still on: it goes by this folder, finds
    no program to ask, and answers blocked for good."""
    shutil.rmtree(kept.root / "etc/porelo-host/telemetry")
    (kept.root / "root/.ansible/tmp").mkdir(parents=True)
    assert call(kept)[0] == 0
    assert (kept.root / RULES).exists() and not (kept.root / "etc/porelo-host").exists()
    assert not (kept.root / "root/.ansible").exists()


def test_the_folders_of_its_programs_go_once_they_are_empty(kept):
    (kept.root / "usr/local/libexec/porelo-host").mkdir(parents=True)
    other = put(kept.root, "usr/local/libexec/porelo/of-mine", "marker")
    assert call(kept)[0] == 0
    assert not (kept.root / "usr/local/libexec/porelo-host").exists() and other.exists()


def test_a_block_ends_with_the_answer_and_changes_nothing(kept):
    person(kept, "ben", 1002, "shop developer")
    code, output, _unused = call(kept, "--undo", "firewall")
    assert code == 7 and {"kind": "membership", "account": "ben"} in json.loads(output)["blocks"]
    assert untouched(kept)


def test_another_change_is_not_waited_for(kept):
    with put(kept.root, "run/porelo-host/installation.lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        code, output, errors = call(kept)
    assert (code, output) == (75, "") and "another change" in errors and untouched(kept)


# The setup script holds the record's lock for the whole run: asking for it again would wait for ever.
def test_the_records_lock_is_left_to_the_caller(kept):
    with put(kept.root, "var/lib/porelo/added.lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert call(kept, "--undo", "firewall")[0] == 0


def test_a_playbook_that_fails_stops_everything_after_it_and_says_why(kept):
    playbook(kept.root, FAILS)
    code, _unused, errors = call(kept, "--undo", "firewall")
    assert code == 1 and "marker of the refusal" in errors
    assert not taken(kept) and not told(kept) and (kept.root / RULES).exists()


def test_packages_that_would_take_others_with_them_stop_it_before_any_change(kept):
    (kept.root / "beyond").write_text("bash")
    code, _unused, errors = call(kept)
    assert code == 1 and "bash" in errors and untouched(kept)


def test_a_local_installation_goes_as_its_removal_with_the_set_up(kept):
    for name in ("adam", "anna"):
        (kept.root / f"etc/porelo-host/people/{name}.conf").unlink()
    put(kept.root, "etc/porelo-host/host.yml", "installation: local\n")
    settings = '{"porelo_host_installation":"local","porelo_host_person":"alice"}\n'
    put(kept.root, "etc/porelo-host/inventory.json", settings)
    code, _unused, errors = call(kept)
    given = observed(kept.root)
    assert code == 0 and given["args"][-1] == "porelo.host.remove", errors
    assert given["inventory"]["all"]["vars"]["porelo_host_take_set_up"] is True


@pytest.mark.parametrize("lost", ["host.yml", "features/forge.json"])
def test_a_run_that_broke_off_goes_on(kept, lost):
    """The playbook takes host.yml before the settings, and the forge before the projects whose work it held."""
    (kept.root / "etc/porelo-host" / lost).unlink()
    (kept.root / "run/porelo-features/forge.lock").unlink(missing_ok=True)
    (kept.root / "etc/porelo-host/features/forge.json").unlink(missing_ok=True)
    (kept.root / "not-at-central").write_text("69 forge.conf names no account")
    put(kept.root, "var/lib/porelo-host/taking-off", "checked\n")
    code, _unused, errors = call(kept)
    assert code == 0 and observed(kept.root)["args"][-1] == "porelo.host.down", errors


def test_the_mark_excuses_no_check_while_the_forge_stands(kept):
    put(kept.root, "var/lib/porelo-host/taking-off", "checked\n")
    (kept.root / "not-at-central").write_text(
        "65 work on this host's forge is not at central: shop/app ahead by 1 commit(s); bring it to central first"
    )
    assert call(kept)[0] == 7 and untouched(kept)


def test_the_firewall_goes_by_its_word(kept):
    backup = put(kept.root, "etc/porelo-host-firewall.nft.71.2026-12-01@10:00:00~")
    assert call(kept, "--undo", "firewall")[0] == 0
    assert told(kept) == ["disable --now porelo-host-firewall.service", "daemon-reload"]
    assert not any((kept.root / name).exists() for name in (RULES, UNIT, "etc/porelo-host/people"))
    assert not backup.exists() and (kept.root / POLICY).exists()


def test_ssh_goes_by_its_word(kept):
    other = put(kept.root, "etc/ssh/authorized_keys/carol", KEY)
    assert call(kept, "--undo", "ssh")[0] == 0
    assert told(kept) == ["reload ssh.service"]
    assert not any((kept.root / name).exists() for name in (POLICY, POLICY + ".leaving", KEYS, REVOKED))
    # A file porelo-host did not write there is nobody's to delete.
    assert other.exists() and (kept.root / RULES).exists()


# sshd reads the keys and the revocation list by the policy that still runs: without them nobody could log in.
@pytest.mark.parametrize("fails", ["sshd-refuses", "systemctl-fails"])
def test_a_refused_ssh_leaves_the_policy_as_it_was(kept, fails):
    before = (kept.root / POLICY).read_text()
    (kept.root / fails).write_text("reload")
    code, _unused, errors = call(kept, "--undo", "ssh")
    assert code == 1 and "ssh" in errors
    assert (kept.root / POLICY).read_text() == before
    assert (kept.root / KEYS).exists() and (kept.root / REVOKED).exists()
    assert not (kept.root / (POLICY + ".leaving")).exists() and told(kept)[-1] == "reload ssh.service"


def test_ssh_that_would_lock_somebody_out_stops_the_run_before_any_change(kept):
    kept.accounts.append(account("carol", 1003))
    code, _unused, errors = call(kept, "--undo", "ssh")
    assert code == 1 and "carol" in errors and untouched(kept)


def test_an_ssh_policy_half_gone_is_finished(kept):
    (kept.root / POLICY).rename(kept.root / (POLICY + ".leaving"))
    assert call(kept, "--undo", "ssh")[0] == 0
    assert not (kept.root / REVOKED).exists() and not (kept.root / (POLICY + ".leaving")).exists()


def test_a_host_program_without_the_purge_blocks(kept):
    (kept.root / "old-host").write_text("")
    code, _unused, errors = call(kept)
    assert code == 7 and "purges nobody" in errors and untouched(kept)


# The purge refuses them, and would do so after others were purged already.
def test_a_person_not_locked_yet_blocks(kept):
    path = kept.root / "etc/porelo-host/people/anna.conf"
    path.write_text(path.read_text().replace("locked=true", "locked=false"))
    put(kept.root, "etc/systemd/system/porelo-host-follow.timer", "[Timer]\nOnBootSec=1min\nOnUnitActiveSec=300s\n")
    code, _unused, errors = call(kept)
    assert code == 7 and untouched(kept)
    assert "anna: their membership ended, the account is not locked yet" in errors
    assert "at most 300 seconds" in errors and "sudo porelo-host org follow-now" in errors


@pytest.mark.parametrize("locked", ["true", "false"])
def test_a_purge_that_broke_off_is_gone_on_with(kept, locked):
    """Prevent a dead end: the purge leaves its person's lock pending, and the follow that would finish it has ended."""
    path = kept.root / "etc/porelo-host/people/anna.conf"
    path.write_text(path.read_text().replace("locked=true", f"locked={locked}") + "lock=pending\n")
    assert call(kept)[0] == 0


def test_an_account_already_gone_is_purged_to_the_end(kept):
    kept.accounts = [one for one in kept.accounts if one.pw_name != "anna"]
    code, output, _unused = call(kept)
    assert code == 0 and {"kind": "account", "name": "anna"} not in json.loads(output)["lost"]
    assert observed(kept.root)["inventory"]["all"]["vars"]["porelo_host_accounts"] == ["anna", "adam"]


def test_roots_key_that_was_revoked_is_no_way_in(kept):
    policy = kept.root / POLICY
    policy.write_text(policy.read_text().replace("Match Group", f"RevokedKeys /{REVOKED}\nMatch Group"))
    assert call(kept, "--show")[1].count('"login"') == 0
    (kept.root / "revoked").write_text("")
    assert {"kind": "login", "name": "root"} in json.loads(call(kept)[1])["blocks"] and untouched(kept)
