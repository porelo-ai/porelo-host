#!/usr/bin/env bash
# As root on the VM, where nothing of the set-up stands: usage pool.sh <person>.
# The root entry installs the VM pool with the forge and KVM it needs, and takes the pool alone out again; then the rest
# goes, as it was before. Every check prints OK or BAD; one BAD ends it with 1.
set -uo pipefail
person=$1
entry=/usr/libexec/porelo-host/installation
work=$(mktemp -d) bad=0
trap 'rm -rf "$work"' EXIT

ok() {
    local what=$1
    shift
    if "$@"; then echo "OK   $what"; else
        echo "BAD  $what"
        bad=1
    fi
}

entry_does() {
    if ! "$entry" "$@" > "$work/lines" 2>&1; then
        echo "BAD  $entry $*"
        tail -n 40 "$work/lines"
        exit 1
    fi
}

# reads <feature> <state>: what the entry says stands.
reads() {
    "$entry" features > "$work/features"
    python3 -I -c '
import json, sys
found = {entry["feature"]: entry["state"] for entry in json.load(open(sys.argv[1]))["features"]}[sys.argv[2]]
if found != sys.argv[3]:
    sys.exit(f"got {found}")' "$work/features" "$@"
}

# What of the pool stands, one name a line; the image's base volume and its download stay for the next pool.
pool_parts() {
    virsh -c qemu:///system list --all --name > "$work/domains" || return
    virsh -c qemu:///system vol-list images > "$work/volumes" || return
    sed -n '/^porelo-pool-/s/^/domain /p' "$work/domains"
    awk '$1 ~ /^porelo-pool-(ubuntu|fedora)-/ {print "volume " $1}' "$work/volumes"
    if [ -d /var/lib/porelo-host/pool ]; then
        find /var/lib/porelo-host/pool -maxdepth 1 \
            \( -name 'porelo-pool-*' -o -name 'run-key*' -o -name cloud-config \) || return
    fi
    for path in /etc/porelo-host/pool /etc/systemd/system/porelo-pool-revert.service \
        /etc/porelo-host/features/vm-pool.json /run/porelo-features/vm-pool.lock; do
        [ ! -e "$path" ] || echo "$path"
    done
}

look() {
    if ! pool_parts > "$work/parts"; then
        echo 'BAD  what stands of the pool could not be read'
        exit 1
    fi
    cat "$work/parts"
}

holds() { grep -Eq "$1" "$work/parts"; }

entry_does install vm-pool --person "$person"
look
ok 'the pool reads installed' reads vm-pool installed
ok "the pool's VM stands" holds '^domain porelo-pool-ubuntu-1$'
ok "the VM's disk stands" holds '^volume porelo-pool-ubuntu-1'
ok 'the run key stands' holds '/run-key$'
ok "the VM's keys stand" holds '/pool/porelo-pool-ubuntu-1$'
ok 'the revert stands' holds '/porelo-pool-revert[.]service$'
ok "the pool's file stands" holds '^/etc/porelo-host/pool$'
ok 'its record stands' holds '/features/vm-pool[.]json$'
ok 'its lock stands' holds '/vm-pool[.]lock$'

entry_does remove vm-pool
look
ok 'nothing of the pool is left' test ! -s "$work/parts"
ok 'the pool reads absent' reads vm-pool absent
ok 'the forge stays' reads forge installed
ok 'the forge still runs' systemctl is-active -q porelo-forge-web.socket porelo-forge-git.socket
ok 'KVM stays' reads kvm installed
ok 'libvirt still runs' systemctl is-active -q libvirtd.socket

entry_does remove forge kvm --with-setup
ok 'the forge is gone' reads forge absent
ok 'nothing of the set-up is left' test ! -e /var/lib/porelo-host/set-up
exit "$bad"
