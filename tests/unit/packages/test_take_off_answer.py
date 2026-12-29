"""Guard the answer before porelo-host's part is taken off: what it leaves out would be deleted unnamed."""

import base64
import fcntl
import io
import json
import os
import pwd
import re
import shutil
import types

import pytest
import yaml
from test_installation import (  # noqa: F401 pylint: disable=unused-import
    ADMIN,
    DPKG,
    QUERY,
    REPO,
    ROOT,
    STRANGER,
    creation_mask,
    entry,
    feature,
    gvisor,
    machine,
    program,
    put,
    standing,
)

ROLES = "usr/share/porelo-host/collection/ansible_collections/porelo/host/roles"
FILTER = "porelo-message-sluice-filter"
LISTS = ["blocks", "lost", "goes", "stays", "undo"]
WHY = {"before", "unrecorded", "used"}
# The contract's kinds that porelo-host may use, each with its members in order.
GOING = {"feature": ["name"], "package": ["name"], "group": ["name"], "member": ["group", "account"]}
CONTRACT = {
    "blocks": {
        "login": ["name"],
        "session": ["account"],
        "membership": ["account"],
        "project": ["name"],
        "feature": ["name"],
        "unanswered": ["part"],
    },
    "lost": {"account": ["name"], "forge": [], "homeserver": [], "vms": [], "telemetry": []},
    "goes": GOING,
    "stays": {**{kind: [*members, "why"] for kind, members in GOING.items()}, "account": ["name", "why"]},
}
UNANSWERED = {"kind": "unanswered", "part": "porelo-host"}

# apt's autoremove as it works: of the packages marked as brought by others, those nothing unmarked needs, by the
# file needs, a line "package: what it depends on".
APT = """import re
args = sys.argv[1:]
assert '--simulate' in args and args[-1] == 'autoremove', args
if (root / 'apt-fails').exists():
    raise SystemExit(100)
states = next(arg.split('=', 1)[1] for arg in args if arg.startswith('Dir::State::extended_states='))
marked = set(re.findall(r'Package: (\\S+)', pathlib.Path(states).read_text()))
needs = dict(line.split(':') for line in (root / 'needs').read_text().splitlines()) if (root / 'needs').exists() else {}
kept = {text.split('=')[0] for text in (root / 'standing').read_text().split()} - marked
while more := {need for name in kept for need in needs.get(name, '').split()} & marked - kept:
    kept |= more
for name in sorted(marked - kept):
    print('Remv ' + name + ' [1]')
"""
# A file holders-<feature> names who holds that feature, as Porelo prints it; an empty one ends without an answer.
PORELO = """holders = root / ('holders-' + sys.argv[3])
text = holders.read_text() if holders.exists() else '[]'
if not text:
    raise SystemExit(69)
print(json.dumps({'version': 1, 'features': [{'feature': sys.argv[3], 'holders': json.loads(text)}]}))
"""
HOST = """import os
assert sys.argv[1:] == ['project', 'give-back-check']
# As the real one: any variable it does not know is refused.
if unknown := set(os.environ) - {'PATH', 'LANG', 'HOME', 'LC_ALL', 'LC_CTYPE'}:
    raise SystemExit(78)
(root / 'asked-projects').write_text('')
said = root / 'not-at-central'
if said.exists():
    code, words = said.read_text().split(' ', 1)
    sys.stderr.write(words)
    raise SystemExit(int(code))
print(json.dumps({'projects': ['shop'], 'at_central': True}))
"""
VIRSH = """assert sys.argv[1:] == ['-c', 'qemu:///system', 'list', '--all', '--name'], sys.argv
domains = root / 'domains'
if not domains.exists():
    sys.stderr.write('failed to connect to the hypervisor')
    raise SystemExit(1)
print(domains.read_text())
"""
# sshd -T over the settings it is given: each file's plain lines, the first of a keyword winning but for the ports.
SSHD = """import re
args = sys.argv[1:]
assert args[0] == '-T' and args[-2] == '-C' and args[-1].startswith('user='), args
if (root / 'sshd-fails').exists():
    raise SystemExit(255)
found, ports = {}, []
def read(path):
    for line in pathlib.Path(path).read_text().splitlines():
        words = line.split(None, 1)
        if not words or words[0].lower() == 'match':
            return
        if words[0].lower() == 'include':
            named = words[1].strip('"')
            named = named if named.startswith(str(root)) else str(root) + named
            for name in sorted(pathlib.Path(named).parent.glob(pathlib.Path(named).name)):
                read(name)
        elif words[0].lower() == 'port':
            ports.append(words[1])
        else:
            found.setdefault(words[0].lower(), words[1])
read(args[2] if args[1] == '-f' else root / 'etc/ssh/sshd_config')
settings = {'permitrootlogin': 'prohibit-password', 'pubkeyauthentication': 'yes', 'strictmodes': 'yes',
            'authenticationmethods': 'any', 'requiredrsasize': '1024',
            'pubkeyacceptedalgorithms': 'ssh-ed25519,rsa-sha2-512',
            'authorizedkeysfile': '.ssh/authorized_keys .ssh/authorized_keys2', **found}
for port in ports or ['22']:
    print('port ' + port)
    print('listenaddress [::]:' + port)
for name, value in settings.items():
    print(name, value)
"""


def account(name, uid, shell="/bin/bash", home=None):
    return pwd.struct_passwd((name, "x", uid, uid, "", home or f"/home/{name}", shell))


def part(*texts):
    return b"".join(len(text).to_bytes(4, "big") + text for text in texts)


# A file old-host makes the installed host program one that knows no purge of a server taken off.
VERSION = """if sys.argv[1] == '--compare-versions':
    raise SystemExit(1 if (root / 'old-host').exists() else 0)
"""
OF_HOST = """if sys.argv[-2:] == ['-f=${Version}', 'porelo-host']:
    print('0.5.1', end='')
    raise SystemExit(0)
"""
KEY = "ssh-ed25519 " + base64.b64encode(part(b"ssh-ed25519", b"k" * 32)).decode()
SHORT = "ssh-rsa " + base64.b64encode(part(b"ssh-rsa", b"\1\0\1", b"\1" * 64)).decode()


@pytest.fixture
def server(entry, machine, monkeypatch):  # noqa: F811
    """A machine whose accounts and groups are the test's own; the collection's programs are the real ones."""
    for role, name in (("base", "porelo-host-added"), ("porelo", "porelo-host-people")):
        put(machine, f"{ROLES}/{role}/files/{name}")
        shutil.copyfile(REPO / f"roles/{role}/files/{name}", machine / f"{ROLES}/{role}/files/{name}")
    for name, body in (("apt-get", APT), ("porelo", PORELO), ("virsh", VIRSH)):
        program(machine, name, body)
    program(machine, "dpkg", VERSION + DPKG)
    program(machine, "dpkg-query", OF_HOST + QUERY)
    put(machine, "usr/sbin/porelo-host")
    program(machine, "usr/sbin/porelo-host", HOST)
    put(machine, "proc/self/cgroup", "0::/user.slice/user-0.slice/session-4.scope\n")
    put(machine, "proc/self/loginuid", "0")
    standing(machine, "porelo", "porelo-host-collection")
    found = types.SimpleNamespace(root=machine, accounts=[account("root", 0, home="/root")], groups=[], entry=entry)
    monkeypatch.setattr(entry.pwd, "getpwall", lambda: found.accounts)
    monkeypatch.setattr(entry.pwd, "getpwnam", lambda name: next(one for one in found.accounts if one.pw_name == name))
    monkeypatch.setattr(entry.grp, "getgrall", lambda: found.groups)
    return found


def group(name, *members, gid=990):
    return types.SimpleNamespace(gr_name=name, gr_gid=gid, gr_mem=list(members))


def host(server):
    """An organization's server as up leaves it: its policy, its firewall, and a key in root's home."""
    root = server.root
    put(root, "etc/porelo-host/host.yml", "installation: host\n")
    put(root, "etc/porelo-host/inventory.json", '{"porelo_host_installation":"host","porelo_host_name":"alpha"}\n')
    put(root, "etc/porelo-host-firewall.nft")
    put(root, "usr/sbin/sshd")
    program(root, "usr/sbin/sshd", SSHD)
    put(root, "etc/ssh/sshd_config", "Include /etc/ssh/sshd_config.d/*.conf\nUsePAM yes\n")
    policy = "Port 22\nPasswordAuthentication no\nAuthorizedKeysFile /etc/ssh/authorized_keys/%u\n"
    put(root, "etc/ssh/sshd_config.d/10-porelo-host.conf", policy + "Match Group porelo-people\nMatch all\n")
    put(root, "etc/ssh/authorized_keys/root", KEY + "\n")
    key(server, "root")
    return server


def key(server, name, text=KEY):
    home = next(one.pw_dir for one in server.accounts if one.pw_name == name).lstrip("/")
    return put(server.root, f"{home}/.ssh/authorized_keys", text + "\n")


def person(server, name, uid, *members):
    """A person the follow admitted, or one whose membership ended where none is named."""
    server.accounts.append(account(name, uid))
    path = put(server.root, f"etc/porelo-host/people/{name}.conf")
    path.parent.chmod(0o700)
    held = "".join(f"member={member}\n" for member in members)
    path.write_text(f"{held}locked={'false' if members else 'true'}\nssh=ssh-ed25519 AAAA\nexpires=\n")
    path.chmod(0o600)


def installed(server, name, state="installed"):
    feature(server.root, name, state)
    if state == "installed":
        put(server.root, f"run/porelo-features/{name}.lock")


def record(server, *entries, by="porelo-host"):
    path = server.root / "var/lib/porelo/added.jsonl"
    text = path.read_text() if path.exists() else ""
    for kind, *members in entries:
        names = {"member": ["group", "account"], "firewall": ["path", "unit"]}.get(kind, ["name"])
        line = {"v": 1, "by": by, "kind": kind, **dict(zip(names, members))}
        text += json.dumps(line, separators=(",", ":")) + "\n"
    put(server.root, "var/lib/porelo/added.jsonl", text)


def call(server, *argv, identity=ROOT):
    output, errors = io.StringIO(), io.StringIO()
    code = server.entry.main(
        ["take-off", *argv], root=server.root, output=output, errors=errors, identity=lambda: identity
    )
    return code, output.getvalue(), errors.getvalue()


def answer(server):
    """The answer, held to the contract's form."""
    code, text, errors = call(server, "--show")
    assert code == 0, errors
    said = json.loads(text)
    assert text == json.dumps(said, separators=(",", ":")) + "\n" and list(said) == ["v", *LISTS] and said["v"] == 1
    for name in LISTS[:-1]:
        for one in said[name]:
            assert list(one) == ["kind", *CONTRACT[name][one["kind"]]], (name, one)
            assert all(re.fullmatch(r"[A-Za-z0-9._+:@~/-]+", value) for value in one.values()), one
            assert one.get("why", "used") in WHY
        kinds = list(CONTRACT[name])
        # The one fixed order, which no set's or directory's own can stand in for.
        assert said[name] == sorted(said[name], key=lambda one: (kinds.index(one["kind"]), *list(one.values())[1:]))
    assert said["undo"] in ([], ["firewall"], ["ssh"], ["firewall", "ssh"])
    said["errors"] = errors
    return said


def names(entries, kind):
    return [(one["name"], one["why"]) if "why" in one else one["name"] for one in entries if one["kind"] == kind]


def everything(server):
    """An organization's server with every feature, one person who left and one who stays."""
    host(server)
    for name in ("matrix", "forge", "kvm", "vm-pool"):
        installed(server, name)
    gvisor(server.root, "installed", release="B")
    put(server.root, "usr/sbin/libvirtd")
    (server.root / "domains").write_text("porelo-pool-ubuntu-1\n\n")
    put(server.root, "etc/porelo-host/telemetry/collector.yaml")
    put(server.root, "etc/porelo-host/projects/shop.conf")
    person(server, "anna", 1001)
    person(server, "ben", 1002, "shop developer")
    server.groups.append(group("porelo-people", "anna", "ben"))
    standing(server.root, "porelo", FILTER, "jq", "git", "acl", "nftables", "libnftables1", "ansible-core", "sshpass")
    packages = ["acl", "ansible-core", "jq", "libnftables1", "nftables", "sshpass"]
    record(server, *(("package", name) for name in packages), ("group", "porelo-people"))
    (server.root / "needs").write_text("nftables: libnftables1\nansible-core: sshpass\n")


# An unknown shape or a second line would be read as another answer by a script that has no JSON parser.
def test_a_server_with_everything_is_named_whole_in_the_contracts_form(server):
    everything(server)
    said = answer(server)
    assert said["blocks"] == [{"kind": "membership", "account": "ben"}], said["errors"]
    assert [one["kind"] for one in said["lost"]] == ["account", "forge", "homeserver", "vms", "telemetry"]
    assert said["lost"][0] == {"kind": "account", "name": "anna"}
    assert set(names(said["goes"], "feature")) == {
        *("setup", "telemetry", "matrix", "forge", "kvm", "vm-pool"),
        *("filter", "gvisor"),
    }
    assert names(said["goes"], "package") == ["acl", "jq"] and names(said["goes"], "group") == ["porelo-people"]
    assert names(said["stays"], "package") == [("git", "unrecorded"), ("libnftables1", "used"), ("nftables", "used")]
    # ben stays while the membership stands, and has no key at home.
    assert said["undo"] == ["firewall"]


def test_packages_left_to_the_setup_script_are_no_set_up_to_take_off(server):
    """Prevent a server that was taken off from saying for ever that its set-up still goes."""
    for name in ("host.yml", "inventory.json"):
        (server.root / "etc/porelo-host" / name).unlink(missing_ok=True)
    standing(server.root, "porelo", "ansible-core", "sshpass")
    record(server, ("package", "ansible-core"), ("package", "sshpass"))
    (server.root / "needs").write_text("ansible-core: sshpass\n")
    said = answer(server)
    assert said["goes"] == [] and said["blocks"] == []


# The person confirms what was shown by its digest: a byte that moves by itself would refuse every taking off.
def test_two_answers_to_one_state_are_the_same_bytes_and_change_nothing(server):
    everything(server)

    def state():
        # The stand-in's own mark that it was asked is no part of the machine.
        files = [path for path in server.root.rglob("*") if path.name != "asked-projects"]
        return sorted((str(path), path.lstat().st_mtime_ns) for path in files if not path.is_dir())

    before = state()
    first = call(server, "--show")
    server.groups[0].gr_mem.reverse()
    server.accounts.reverse()
    assert call(server, "--show") == first and first[0] == 0
    assert state() == before


def test_a_machine_with_porelo_alone_has_five_empty_lists(server):
    for name in ("host.yml", "inventory.json"):
        (server.root / "etc/porelo-host" / name).unlink()
    (server.root / "var/lib/porelo-host/set-up").unlink()
    assert call(server, "--show") == (0, '{"v":1,"blocks":[],"lost":[],"goes":[],"stays":[],"undo":[]}\n', "")


@pytest.mark.parametrize("identity", [ADMIN, STRANGER])
def test_another_account_than_root_is_refused_with_no_answer(server, identity):
    code, output, errors = call(server, "--show", identity=identity)
    assert (code, output) == (77, "") and "root" in errors


@pytest.mark.parametrize(
    "argv",
    [
        ["--show", "--undo", "ssh"],
        ["--show", "--show"],
        ["--undo"],
        ["--undo", "echo"],
        ["--undo", "ssh", "--undo", "ssh"],
        ["matrix"],
    ],
)
def test_other_words_are_refused(server, argv):
    code, output, errors = call(server, *argv)
    assert (code, output) == (64, "") and errors


# An answer made while another run changes the machine describes a state that never stood.
def test_a_running_change_is_not_waited_for(server):
    everything(server)
    lock = put(server.root, "run/porelo-host/installation.lock")
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        said = answer(server)
    assert said["blocks"] == [UNANSWERED] and "another change" in said["errors"]
    assert not (said["lost"] or said["goes"] or said["stays"] or said["undo"])
    assert UNANSWERED not in answer(server)["blocks"]


def broken(path, text=""):
    return lambda server: put(server.root, path, text)


# Each of these once read as "nothing there" would delete what the person was never shown.
@pytest.mark.parametrize(
    "damage",
    [
        broken("etc/porelo-host/host.yml", "installation: other\n"),
        broken("etc/porelo-host/inventory.json", "[]"),
        broken("etc/porelo-host/features/forge.json", "{}"),
        broken("etc/porelo-host/people/anna.conf", "echo marker\n"),
        broken("var/lib/porelo/added.jsonl", '{"v":1}\n'),
        broken("holders-matrix"),
        broken("holders-filter"),
        broken("holders-kvm", '{"echo": "marker"}'),
        broken("gvisor.json", "echo marker"),
        broken("apt-fails"),
        broken("sshd-fails"),
        broken("not-at-central", "69 dependency or file read failed"),
        broken("not-at-central", "65 the projects directory holds an invalid project record"),
        broken("standing", "porelo jq=half-configured"),
        lambda server: (server.root / "domains").unlink(),
        lambda server: (server.root / "run/porelo-features/forge.lock").unlink(),
        lambda server: (server.root / "etc/porelo-host/features/forge.json").unlink(),
        lambda server: (server.root / "usr/sbin/porelo-host").unlink(),
        lambda server: (server.root / "proc/self/cgroup").unlink(),
        lambda server: (server.root / f"{ROLES}/porelo/files/porelo-host-people").unlink(),
    ],
)
def test_what_cannot_be_asked_blocks(server, damage):
    everything(server)
    damage(server)
    said = answer(server)
    assert said["blocks"].count(UNANSWERED) == 1 and said["errors"]


def test_a_name_the_contract_cannot_print_blocks_and_is_never_dropped(server):
    server.groups.append(group("porelo-people", "anna$"))
    said = answer(server)
    assert said["blocks"] == [UNANSWERED] and "anna$" in said["errors"]


def test_a_held_feature_blocks(server):
    everything(server)
    held = json.dumps([{"holder": "porelo", "pid": 1}])
    for name in ("forge", "filter", "gvisor"):
        (server.root / f"holders-{name}").write_text(held)
    assert names(answer(server)["blocks"], "feature") == ["filter", "forge", "gvisor"]


# KVM's own removal refuses over a person's virtual machine, after the accounts are gone.
@pytest.mark.parametrize("pool, domains", [(True, "porelo-pool-ubuntu-1\nmine\n"), (False, "porelo-pool-ubuntu-1\n")])
def test_a_domain_the_pool_does_not_delete_blocks_kvm(server, pool, domains):
    installed(server, "kvm")
    if pool:
        installed(server, "vm-pool")
    put(server.root, "usr/sbin/libvirtd")
    (server.root / "domains").write_text(domains)
    assert answer(server)["blocks"] == [{"kind": "feature", "name": "kvm"}]


def test_kvm_that_ran_before_stays_with_its_domains(server):
    installed(server, "kvm")
    put(server.root, "usr/sbin/libvirtd")
    (server.root / "domains").write_text("mine\n")
    kept = {"whole": False, "parts": ["the package libvirt-clients"], "libvirt": True}
    put(server.root, "var/lib/porelo-host/before/kvm.json", json.dumps(kept))
    standing(server.root, "porelo", "libvirt-clients", "qemu-system-x86")
    said = answer(server)
    assert said["blocks"] == [] and names(said["stays"], "feature") == [("kvm", "before")]
    assert names(said["stays"], "package") == [("libvirt-clients", "before"), ("qemu-system-x86", "unrecorded")]


def test_a_feature_without_a_record_stays_and_loses_nothing(server):
    put(server.root, "etc/systemd/system/porelo-forge-web.socket")
    said = answer(server)
    assert names(said["stays"], "feature") == [("forge", "unrecorded")] and said["lost"] == []


def test_a_services_account_without_ups_mark_stays_and_is_named(server):
    """Prevent the home of an account nobody can assign from being removed with the feature."""
    installed(server, "forge")
    services = (("porelo-forge", 1101), ("porelo-runner", 1102))
    server.accounts += [account(name, uid, "/usr/sbin/nologin") for name, uid in services]
    put(server.root, "var/lib/porelo-host/accounts/porelo-runner", "1102\n")
    said = answer(server)
    assert "forge" in names(said["goes"], "feature")
    assert names(said["stays"], "account") == [("porelo-forge", "unrecorded")]


def test_an_account_made_anew_under_a_services_name_is_not_ups(server):
    """Prevent the account and home of somebody who took the name later from going by an old mark."""
    installed(server, "matrix")
    server.accounts.append(account("porelo-matrix", 1107, "/usr/sbin/nologin"))
    mark = put(server.root, "var/lib/porelo-host/accounts/porelo-matrix", "1101\n")
    assert names(answer(server)["stays"], "account") == [("porelo-matrix", "unrecorded")]
    mark.write_text("1107\n")
    assert names(answer(server)["stays"], "account") == []


def test_the_accounts_of_a_feature_without_a_record_are_named_too(server):
    put(server.root, "etc/systemd/system/porelo-forge-web.socket")
    server.accounts.append(account("porelo-forge", 1101, "/usr/sbin/nologin"))
    said = answer(server)
    assert names(said["stays"], "feature") == [("forge", "unrecorded")]
    assert names(said["stays"], "account") == [("porelo-forge", "unrecorded")]


FAULTS = "alpha/app ahead by 2 commit(s); beta/web moved-on from central; alpha/lib diverged from central"


@pytest.mark.parametrize(
    "faults, projects, unanswered",
    [
        (FAULTS, ["alpha", "beta"], False),
        ("alpha/app ahead by 1 commit(s); beta/web cannot-say (unreachable)", ["alpha"], True),
        ("alpha/app ahead by 1 commit(s); echo marker", ["alpha"], True),
    ],
)
def test_work_not_at_its_central_forge_blocks_by_its_project(server, faults, projects, unanswered):
    put(server.root, "etc/porelo-host/projects/alpha.conf")
    words = f"porelo-host: work on this host's forge is not at central: {faults}; bring it to central first, or lose it"
    (server.root / "not-at-central").write_text(f"65 {words}")
    said = answer(server)
    assert names(said["blocks"], "project") == projects and (UNANSWERED in said["blocks"]) is unanswered


def test_a_removal_that_closed_the_forge_is_not_asked_again(server):
    put(server.root, "etc/porelo-host/projects/alpha.conf")
    installed(server, "forge", "removing")
    assert answer(server)["blocks"] == [] and not (server.root / "asked-projects").exists()
    put(server.root, "etc/systemd/system/porelo-forge-git.socket")
    answer(server)
    assert (server.root / "asked-projects").exists()


# The host admin's membership never ends, so counting it would keep every organization's server for ever.
def test_the_host_admins_membership_alone_does_not_block_and_their_account_is_lost(server):
    host(server)
    person(server, "anna", 1001, "host-admin")
    person(server, "ben", 1002, "host-admin", "shop project-admin")
    said = answer(server)
    assert said["blocks"] == [{"kind": "membership", "account": "ben"}]
    assert said["lost"] == [{"kind": "account", "name": "anna"}]


def test_an_account_the_records_do_not_make_porelos_is_never_named_as_lost(server):
    host(server)
    person(server, "anna", 1001)
    person(server, "service", 801)
    server.accounts.append(account("carol", 1003))
    server.accounts = [one for one in server.accounts if one.pw_name != "anna"]
    assert answer(server)["lost"] == []


# A run started by a person whose account goes would end itself halfway.
@pytest.mark.parametrize(
    "login, cgroup, blocked",
    [
        ("1001", "0::/system.slice/ssh.service\n", True),
        ("4294967295", "0::/user.slice/user-1001.slice/user@1001.service/app.slice\n", True),
        (None, "1:name=systemd:/user.slice/user-1001.slice/session-3.scope\n", True),
        ("1002", "0::/user.slice/user-1002.slice/session-3.scope\n", False),
        ("0", "0::/user.slice/user-0.slice/session-3.scope\n", False),
    ],
)
def test_a_run_from_a_login_whose_account_goes_blocks(server, monkeypatch, login, cgroup, blocked):
    host(server)
    person(server, "anna", 1001)
    person(server, "ben", 1002, "shop developer")
    monkeypatch.setenv("SUDO_USER", "carol")
    put(server.root, "proc/self/cgroup", cgroup)
    if login is None:
        (server.root / "proc/self/loginuid").unlink()
    else:
        put(server.root, "proc/self/loginuid", login)
    sessions = [one for one in answer(server)["blocks"] if one["kind"] == "session"]
    assert sessions == ([{"kind": "session", "account": "anna"}] if blocked else [])


def setting(text):
    return lambda server: put(server.root, "etc/ssh/sshd_config.d/00-own.conf", text + "\n")


def linked_to_the_policys(server):
    """Root's own key is a link to the policy's, which goes with it."""
    home = server.root / "root/.ssh/authorized_keys"
    home.unlink()
    home.symlink_to(server.root / "etc/ssh/authorized_keys/root")


def pipe(server):
    """A pipe nobody writes to, which would hold whoever reads it."""
    home = server.root / "root/.ssh/authorized_keys"
    home.unlink()
    os.mkfifo(home, 0o600)


# Once the people's accounts are gone, root is the only way in.
@pytest.mark.parametrize(
    "damage",
    [
        lambda server: (server.root / "root/.ssh/authorized_keys").unlink(),
        lambda server: (server.root / "etc/ssh/authorized_keys/root").unlink(),
        lambda server: (server.root / "root/.ssh").chmod(0o777),
        lambda server: key(server, "root", "# " + KEY),
        lambda server: key(server, "root", "ssh-ed25519 AAAA"),
        lambda server: key(server, "root", SHORT),
        linked_to_the_policys,
        pipe,
        lambda server: key(server, "root", 'command="echo marker" ' + KEY),
        setting("PermitRootLogin no"),
        setting("PermitRootLogin forced-commands-only"),
        setting("PubkeyAuthentication no"),
        setting("AuthenticationMethods publickey,password"),
        setting("PubkeyAcceptedAlgorithms rsa-sha2-512"),
        setting("DenyUsers carol root"),
        setting("DenyUsers r??t"),
        setting("AllowUsers carol"),
        setting("DenyGroups wheel"),
        setting("AllowGroups porelo-*"),
    ],
)
def test_a_host_root_cannot_reach_by_key_blocks(server, damage):
    host(server)
    server.groups.append(group("wheel", "root"))
    assert answer(server)["blocks"] == []
    damage(server)
    said = answer(server)
    assert said["blocks"] == [{"kind": "login", "name": "root"}], said["errors"]


@pytest.mark.parametrize("text", ["AllowUsers root", "AllowUsers carol r*", "AllowGroups wheel", "DenyUsers carol"])
def test_lists_that_let_root_in_block_nothing(server, text):
    host(server)
    server.groups.append(group("wheel", "root"))
    setting(text)(server)
    assert answer(server)["blocks"] == []


@pytest.mark.parametrize("text", ["AllowUsers root@192.0.2.1", "DenyGroups !wheel"])
def test_a_list_that_asks_for_more_than_a_name_is_no_answer(server, text):
    host(server)
    setting(text)(server)
    assert UNANSWERED in answer(server)["blocks"]


def test_a_local_installation_never_asks_for_roots_login(server):
    assert answer(server)["blocks"] == []


# Undone without a key in the home, the policy's end is the end of every login.
@pytest.mark.parametrize(
    "damage",
    [
        lambda server: server.accounts.append(account("carol", 1003)),
        lambda server: (
            server.accounts.append(account("carol", 1003)),
            put(server.root, "etc/ssh/authorized_keys/carol", KEY),
        ),
        lambda server: (
            server.accounts.append(account("backup", 800)),
            put(server.root, "etc/ssh/authorized_keys/backup", KEY),
        ),
        lambda server: put(server.root, "etc/ssh/sshd_config.d/50-own.conf", "Port 2222\n"),
        lambda server: put(server.root, "etc/ssh/sshd_config.d/50-own.conf", "AuthorizedKeysFile none\n"),
        lambda server: put(
            server.root, "etc/ssh/sshd_config.d/50-own.conf", "RevokedKeys /etc/ssh/porelo-revoked.krl\n"
        ),
        lambda server: put(server.root, "etc/ssh/sshd_config.d/50-own.conf", "Match Group staff\nInclude other\n"),
    ],
)
def test_ssh_is_not_undone_where_somebody_would_be_locked_out(server, damage):
    host(server)
    assert answer(server)["undo"] == ["firewall", "ssh"]
    damage(server)
    said = answer(server)
    assert said["undo"] == ["firewall"] and "SSH cannot be undone now" in said["errors"]


def test_ssh_is_undone_where_only_accounts_that_go_or_never_log_in_have_no_key(server):
    host(server)
    person(server, "anna", 1001)
    server.accounts += [account("carol", 1003), account("web", 1004, "/usr/sbin/nologin"), account("db", 801)]
    key(server, "carol")
    assert answer(server)["undo"] == ["firewall", "ssh"]


def test_settings_that_differ_by_address_are_no_answer_about_a_login(server):
    host(server)
    setting("Match Address 192.0.2.0/24\nPubkeyAuthentication no")(server)
    said = answer(server)
    assert said["blocks"] == [UNANSWERED] and said["undo"] == ["firewall"]


# apt knows no unit that runs nft and nothing of a login: both would be gone after the next boot.
def test_what_the_firewall_and_ssh_run_on_stays_while_they_stand(server):
    host(server)
    standing(server.root, "porelo", "nftables", "libnftables1", "openssh-server", "openssh-sftp-server", "acl")
    listed = ["nftables", "libnftables1", "openssh-server", "openssh-sftp-server", "acl"]
    record(server, *(("package", name) for name in listed))
    (server.root / "needs").write_text("nftables: libnftables1\nopenssh-server: openssh-sftp-server\n")
    said = answer(server)
    assert names(said["goes"], "package") == ["acl"]
    assert [name for name, why in names(said["stays"], "package") if why == "used"] == sorted(set(listed) - {"acl"})


def test_a_firewall_of_the_setup_scripts_keeps_its_package_too(server):
    standing(server.root, "porelo", "nftables")
    record(server, ("package", "nftables"))
    assert names(answer(server)["goes"], "package") == ["nftables"]
    record(server, ("firewall", "/etc/porelo/firewall.nft", "porelo-firewall.service"), by="porelo-setup")
    put(server.root, "etc/porelo/firewall.nft")
    assert names(answer(server)["stays"], "package") == [("nftables", "used")]


def test_the_scripts_packages_and_what_only_they_need_are_named_in_neither_list(server):
    standing(server.root, "porelo", "ansible-core", "sshpass", "jq", "mine")
    record(server, ("package", "ansible-core"), ("package", "sshpass"), ("package", "jq"), ("package", "gone"))
    (server.root / "needs").write_text("ansible-core: sshpass\nmine: jq\n")
    said = answer(server)
    assert names(said["goes"], "package") == [] and names(said["stays"], "package") == [("jq", "used")]
    assert "sshpass is left to the setup script" in said["errors"]


def test_what_porelo_brought_with_it_does_not_stay_for_the_message_filter(server):
    """Prevent a server up itself put Porelo on from keeping porelo-client and porelo-providers: the filter needs
    porelo, and goes with the whole taking off."""
    brought = ("porelo", "porelo-client", "porelo-providers")
    standing(server.root, *brought, "porelo-message-sluice-filter")
    record(server, *(("package", name) for name in brought))
    (server.root / "needs").write_text("porelo: porelo-client porelo-providers\nporelo-message-sluice-filter: porelo\n")
    said = answer(server)
    assert names(said["stays"], "package") == []
    assert "porelo-client is left to the setup script" in said["errors"]


def test_a_package_another_recorded_is_not_called_unrecorded(server):
    standing(server.root, "porelo", "curl", "git")
    record(server, ("package", "curl"), by="porelo-setup")
    assert names(answer(server)["stays"], "package") == [("git", "unrecorded")]


@pytest.mark.parametrize("by", ["porelo-setup", "porelo-host"])
def test_a_package_without_a_line_stood_before_where_porelo_itself_has_one(server, by):
    """Prevent a fresh server from being told that nobody knows who added the git it came with."""
    standing(server.root, "porelo", "git", "nftables")
    record(server, ("package", "porelo"), by=by)
    assert names(answer(server)["stays"], "package") == [("git", "before"), ("nftables", "before")]


def test_a_group_goes_only_with_everybody_in_it(server):
    record(server, ("group", "porelo-people"), ("member", "porelo-people", "anna"), ("member", "porelo-people", "gone"))
    server.groups.append(group("porelo-people", "anna"))
    said = answer(server)
    assert names(said["goes"], "group") == ["porelo-people"]
    assert [one["account"] for one in said["goes"] if one["kind"] == "member"] == ["anna"]
    server.groups[0].gr_mem.append("carol")
    said = answer(server)
    assert names(said["stays"], "group") == [("porelo-people", "used")]
    assert [(one["account"], one["why"]) for one in said["stays"] if one["kind"] == "member"] == [
        ("carol", "unrecorded")
    ]


# A package up installs and this list misses would stay unnamed on a server from before the record.
def test_the_entry_knows_every_package_the_roles_install(entry):  # noqa: F811
    def read(name):
        return yaml.safe_load((REPO / "roles" / name).read_text())

    pool = next(
        task["vars"]["base_added_packages"]
        for task in read("vm_pool/tasks/main.yml")
        if "base_added_packages" in task.get("vars", {})
    )
    kvm = read("base/vars/main.yml").get("__base_kvm_packages") or next(
        found["__base_kvm_packages"]
        for found in map(yaml.safe_load, (path.read_text() for path in (REPO / "roles/base/vars").glob("*.yml")))
        if "__base_kvm_packages" in found
    )
    assert set(entry.UP_PACKAGES["setup"]) - {"porelo-host"} == set(read("base/defaults/main.yml")["base_packages"])
    assert set(entry.UP_PACKAGES["kvm"]) == set(kvm) and set(entry.UP_PACKAGES["vm-pool"]) == set(pool)
