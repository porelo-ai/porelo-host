#!/usr/bin/env bash
# As root on the VM, after the installation was taken out whole: usage taking_off.sh <person>.
# Matrix and the forge are installed once more; then porelo-host's part is taken off as Porelo's setup script does it,
# which holds the record's lock meanwhile. Every check prints OK or BAD; one BAD ends it with 1.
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

# held <file> <argument>...: the entry's answer in <file>, its words beside it, its exit code as its own.
held() {
    local into=$1
    shift
    flock /var/lib/porelo/added.lock "$entry" take-off "$@" > "$into" 2> "$into.words"
}

# shellcheck disable=SC2329 # ok calls it by its name.
# says <file> <Python expression over the answer>: its lists are named d, a kind's names by names(list, kind).
says() { python3 -I -c '
import json, sys
text = open(sys.argv[1]).read()
d = json.loads(text)
names = lambda part, kind: {one.get("name") for one in d[part] if one["kind"] == kind}
if text != json.dumps(d, separators=(",", ":")) + "\n" or not eval(sys.argv[2]):
    sys.exit(f"got {text}")' "$@"; }

if ! "$entry" install matrix forge --person "$person" > "$work/lines" 2>&1; then
    echo 'BAD  Matrix and the forge install again'
    tail -n 40 "$work/lines"
    exit 1
fi
ok 'the forge account carries the mark' test -e /var/lib/porelo-host/accounts/porelo-forge

ok 'the answer is given' held "$work/show" --show
cat "$work/show.words"
ok 'nothing blocks' says "$work/show" 'd["blocks"] == []'
ok 'the features and the set-up go' says "$work/show" '{"setup", "matrix", "forge"} <= names("goes", "feature")'
ok "the services' data is named as lost" \
    says "$work/show" '{"forge", "homeserver"} <= {one["kind"] for one in d["lost"]}'
ok "the services' accounts do not stay" says "$work/show" 'not names("stays", "account")'
ok 'there is no firewall and no SSH policy to undo' says "$work/show" 'd["undo"] == []'
held "$work/again" --show
ok 'one state gives the same bytes' cmp -s "$work/show" "$work/again"
ok 'the answer changed nothing' test -e /etc/porelo-host/features/forge.json

if ! held "$work/off"; then
    echo "BAD  porelo-host's part is taken off"
    tail -n 60 "$work/off.words"
    exit 1
fi
ok 'it says what it takes off as the answer said' cmp -s "$work/show" "$work/off"
for account in porelo-forge porelo-runner porelo-matrix; do
    ok "the account $account is gone" test -z "$(getent passwd "$account")"
done
ok "the person's account stays" getent passwd "$person" > /dev/null
ok 'the group porelo-people is gone' test -z "$(getent group porelo-people)"
ok 'nothing of its own state is left' test ! -e /var/lib/porelo-host
ok 'no feature is recorded' test ! -e /etc/porelo-host/features
ok "the forge jobs' JDK is gone" test ! -e /opt/porelo-host
find /usr/share/porelo-host -name '*.pyc' -printf 'compiled by %u at %TT: %p\n' | tee "$work/compiled"
ok 'nothing compiled lies beside the packaged collection' test ! -s "$work/compiled"
ok "the host program's package is gone" test ! -e /usr/sbin/porelo-host
ok 'what the entry runs on stays' dpkg-query -W porelo porelo-host-collection ansible-core > /dev/null
held "$work/after" --show
ok 'asked again, nothing is left to go' says "$work/after" 'd["blocks"] == d["lost"] == d["goes"] == []'
exit "$bad"
