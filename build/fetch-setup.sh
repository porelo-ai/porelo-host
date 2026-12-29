#!/bin/sh
# Puts Porelo's setup script, which the collection carries, where the collection's build packs it, by the one pin in
# roles/porelo/vars/main.yml. A file already there with that digest stays, so a handed-over one can take its place; Git
# ignores the file. It runs before every "ansible-galaxy collection build".
# usage: build/fetch-setup.sh
set -eu
fail() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }
root=$(cd "$(dirname "$0")/.." && pwd)
target=$root/roles/porelo/files/porelo-setup.sh
pin() { sed -n "/^__porelo_setup_script:\$/,/^[^ ]/s/^  $1: \"\{0,1\}\([^\"]*\)\"\{0,1\}\$/\1/p" "$root/roles/porelo/vars/main.yml"; }
url=$(pin url)
sha256=$(pin sha256)
[ -n "$url" ] && printf '%s\n' "$sha256" | grep -Eqx '[0-9a-f]{64}' || fail 'roles/porelo/vars/main.yml pins no setup script'
bash -c '. "$1/.github/actions/porelo-fetch/pinned.sh" && pinned_fetch "$2" "$3" "$4"' fetch "$root" "$url" "$sha256" "$target" \
    || fail "cannot fetch Porelo's setup script from $url"
chmod 0644 "$target"
