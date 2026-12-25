#!/usr/bin/env bash
# As root on the VM, after the installation was taken out whole: usage standing.sh <person>.
# KVM of the person's own stands before the root entry installs over it and takes its part out again; a homeserver of
# Porelo's package in the person's account makes an install of Matrix refuse before anything changes. Every check
# prints OK or BAD; one BAD ends it with 1.
set -uo pipefail
person=$1
entry=/usr/libexec/porelo-host/installation
uid=$(id -u "$person") home=$(getent passwd "$person" | cut -d: -f6)
work=$(mktemp -d) bad=0
trap 'rm -rf "$work"' EXIT
export DEBIAN_FRONTEND=noninteractive

as_person() {
    runuser -u "$person" -- env -C "$home" HOME="$home" XDG_RUNTIME_DIR="/run/user/$uid" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "$@"
}

ok() {
    local what=$1
    shift
    if "$@"; then echo "OK   $what"; else
        echo "BAD  $what"
        bad=1
    fi
}

# A failed call shows its lines; any call's notes are kept for the checks.
entry_does() {
    if ! "$entry" "$@" > "$work/lines" 2>&1; then
        echo "BAD  $entry $*"
        tail -n 40 "$work/lines"
        exit 1
    fi
}

noted() { python3 -c '
import json, sys
lines = [json.loads(text) for text in open(sys.argv[1]) if text.startswith("{")]
sys.exit(not any(line["state"] == "note" and sys.argv[2] in line["msg"] for line in lines))' "$work/lines" "$1"; }

# refused <argument>...: the call ends 1 with a failed line naming the person's account, its unit and its volume.
refused() {
    "$entry" "$@" > "$work/lines" 2>&1
    local code=$?
    python3 -c '
import json, sys
lines = [json.loads(text) for text in open(sys.argv[1]) if text.startswith("{")]
said = lines[-1]["msg"] if lines and lines[-1]["state"] == "failed" else ""
sys.exit(not all(word in said for word in sys.argv[2:]))' "$work/lines" "$person" porelo-matrix-homeserver.service \
        "volume porelo-matrix-homeserver" && [ "$code" = 1 ] && return
    tail -n 5 "$work/lines"
    return 1
}

# reads <feature> <state> <before>: what the person's own account is told, with nothing stopped halfway.
reads() {
    as_person "$entry" features > "$work/features"
    python3 -c '
import json, sys
found = {entry["feature"]: entry for entry in json.load(open(sys.argv[1]))["features"]}[sys.argv[2]]
wanted = (sys.argv[3], sys.argv[4] == "before", False)
got = (found["state"], found["before"], "stopped" in found)
if got != wanted or found["state"] == "partial" and not found["missing"]:
    sys.exit(f"got {found}")' "$work/features" "$@"
}

installs() {
    local log=$work/apt
    apt-get -o DPkg::Lock::Timeout=600 install -y -qq "$@" > "$log" 2>&1 && return
    tail -n 20 "$log"
    echo "BAD  apt-get install $*"
    exit 1
}

libvirt_runs() { systemctl is-enabled -q libvirtd && systemctl is-active -q libvirtd.socket; }

if [ -e /dev/kvm ]; then
    installs qemu-system-x86
    ok 'KVM in part reads partial' reads kvm partial new
    entry_does install kvm --person "$person"
    ok 'its missing rest is installed' reads kvm installed new
    entry_does remove kvm --with-setup
    ok 'only that rest is taken out' reads kvm partial new
    ok "the person's own package stays" dpkg-query -W qemu-system-x86
    ok 'libvirt went with the rest' test ! -e /usr/sbin/libvirtd

    installs libvirt-daemon-system libvirt-clients
    ok 'KVM that stands whole reads as there before' reads kvm installed before
    entry_does install kvm
    ok 'its install changes nothing' test ! -e /etc/porelo-host/features/kvm.json
    entry_does remove kvm
    ok 'its removal says why it stays' noted 'before Porelo'
    ok 'libvirt runs on' libvirt_runs
else
    echo 'NOTE no /dev/kvm on this machine: what stands of KVM is not checked'
fi

# gVisor needs no set-up and no login, and leaves nothing of its own behind.
entry_does install gvisor
ok 'gVisor installs on a machine that is not set up' reads gvisor installed new
ok 'nothing of the set-up came with it' test ! -e /etc/porelo-host/host.yml -a ! -e /var/lib/porelo-host/set-up
entry_does install gvisor
ok 'a second install keeps it' reads gvisor installed new
entry_does remove gvisor
ok 'gVisor is taken out' reads gvisor absent new
ok 'nothing of its release is left' test ! -e /usr/lib/porelo-gvisor -a ! -e /run/porelo-features/gvisor.lock

# The person's own homeserver: its volume is what the entry finds of it.
volume=$home/.local/share/containers/storage/volumes/porelo-matrix-homeserver
as_person mkdir -p "$volume/_data"
ok 'a homeserver of the person reads partial' reads matrix partial new
ok 'an install of Matrix over it is refused' refused install matrix --person "$person"
ok 'its plan is refused the same' refused plan install matrix --person "$person"
ok 'no gate was installed' test ! -e /etc/systemd/system/porelo-matrix-gate.socket
ok 'Matrix has no record' test ! -e /etc/porelo-host/features/matrix.json
ok 'no account was made for it' test -z "$(getent passwd porelo-matrix)"
ok 'it still reads partial' reads matrix partial new
as_person rm -r "$volume"
ok 'nothing of the set-up is left' test ! -e /var/lib/porelo-host/before -a ! -e /var/lib/porelo-host/set-up
[ ! -e /dev/kvm ] || ok 'libvirt still runs' libvirt_runs
exit "$bad"
