#!/usr/bin/env bash
# As root on the VM, after the installation was taken out whole: usage standing.sh <person> <folder of the Matrix .debs>.
# KVM and a homeserver with a room, both the person's own, and another program on the gate's first port stand before the
# root entry installs over them and takes its part out again. Every check prints OK or BAD; one BAD ends it with 1.
set -uo pipefail
person=$1 packages=$2
entry=/usr/libexec/porelo-host/installation
api=http://127.0.0.1:8008/_matrix/client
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

# The homeserver answers as JSON; the access token stays in a file of root's alone.
asks() {
    local method=$1 path=$2
    shift 2
    curl -sS --fail-with-body --max-time 20 -X "$method" -H "@$work/header" "$api/$path" "$@"
}

field() { python3 -c 'import json, sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }

answers() {
    for _ in $(seq 90); do
        curl -sf --max-time 5 "$api/versions" > /dev/null && return
        sleep 1
    done
    return 1
}

room_stands() { answers && asks GET "v3/rooms/$room/messages?dir=b&limit=20" | grep -q 'echo marker'; }

config() { as_person cat "$home/.config/porelo/matrix/homeserver.conf" 2> /dev/null || true; }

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

installs "$packages"/*.deb
as_person systemctl --user daemon-reload
as_person systemctl --user enable --now porelo-matrix-homeserver.service
ok "the person's homeserver answers" answers
: > "$work/header"
as_person cat "$home/.config/porelo/matrix/tokens/registration-token" > "$work/registration"
session=$(curl -sS --max-time 20 -X POST "$api/v3/register" -d '{}' | field session)
python3 -c '
import json, pathlib, secrets, sys
print(json.dumps({
    "username": "echo-marker",
    "password": secrets.token_urlsafe(24),
    "auth": {
        "type": "m.login.registration_token",
        "token": pathlib.Path(sys.argv[1]).read_text().strip(),
        "session": sys.argv[2],
    },
}))' "$work/registration" "$session" > "$work/body"
curl -sS --max-time 20 -X POST "$api/v3/register" -d "@$work/body" | field access_token > "$work/token"
sed 's/^/Authorization: Bearer /' "$work/token" > "$work/header"
room=$(asks POST v3/createRoom -d '{"name": "echo marker"}' | field room_id)
asks PUT "v3/rooms/$room/send/m.room.message/1" -d '{"msgtype": "m.text", "body": "echo marker"}' > /dev/null
ok 'its room holds a message' room_stands
ok 'it reads partial' reads matrix partial new
config > "$work/config"
getent passwd "$person" > "$work/passwd"

# Another program of the person's on the first port the gate would take.
as_person systemd-run --user --quiet --unit=echo-marker python3 -m http.server --bind 127.0.0.1 8448

entry_does install matrix --person "$person"
ok 'with its gate it reads installed' reads matrix installed new
ok 'the room stands behind the gate' room_stands
ok 'no other account was made for it' test -z "$(getent passwd porelo-matrix)"
port=$(field matrix_port < /etc/porelo-host/local.json)
ok 'the gate takes a free port' test "$port" != 8448
ok 'the gate answers there' curl -sf --max-time 20 -o /dev/null "http://127.0.0.1:$port/_matrix/client/versions"
ok 'the other program runs on' as_person systemctl --user is-active -q echo-marker.service

entry_does remove matrix --with-setup
ok 'the removal says what stays' noted 'before Porelo'
ok 'the room stands after the removal' room_stands
ok 'the homeserver has its settings back' cmp -s "$work/config" <(config)
ok "the person's account is as it was" cmp -s "$work/passwd" <(getent passwd "$person")
ok 'it reads partial again' reads matrix partial new
ok "the person's own packages stay" dpkg-query -W porelo-matrix-homeserver porelo-message-transport-matrix
ok 'nothing of the set-up is left' test ! -e /var/lib/porelo-host/before -a ! -e /var/lib/porelo-host/set-up
[ ! -e /dev/kvm ] || ok 'libvirt still runs' libvirt_runs
exit "$bad"
