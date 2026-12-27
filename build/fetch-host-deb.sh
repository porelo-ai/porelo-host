#!/bin/sh
# Fetches the newest porelo-host package the index holds that is not below the role's floor, and porelo and porelo-client
# of the same version, from Porelo's repository, for a Molecule run with no local hand-over (GitHub's runner): all come
# from one porelo build, as a local hand-over does, and the newest porelo-providers porelo depends on. It prints the version taken on standard error. apt takes
# them only signed by the key with the pinned fingerprint, as a host's up does; nothing of the machine's own apt
# sources or state is read or changed, and no root is needed. The key is fetched by its pinned digest and each apt call
# is tried again, by the one rule of the shared scripts, which are bash.
# usage: build/fetch-host-deb.sh <new directory>     prints porelo-host's .deb; PORELO_HOST_DEB takes it and
#                                                    PORELO_HOST_PACKAGES the directory
set -eu
fail() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }
# The index is outside input: only plain Debian versions count, and a version one of the three packages lacks is
# no candidate, since a half-published build would pair the host program with another Porelo, or porelo with no client.
index_versions() {
    listed=$(apt-cache "$@" madison "$package") || fail "apt-cache cannot list $package"
    printf '%s\n' "$listed" | awk -F'|' 'NF >= 3 { gsub(/[ \t]/, "", $2); print $2 }' \
        | grep -Ex '[0-9][A-Za-z0-9.+~-]*' || true
}
# usage: newest_version <floor> <apt option>...     prints the newest version all three packages have, not below the floor
newest_version() {
    floor=$1
    shift
    package=porelo
    porelo=$(index_versions "$@")
    package=porelo-client
    client=$(index_versions "$@")
    package=porelo-host
    best=
    candidates=$(index_versions "$@")
    for candidate in $candidates; do
        printf '%s\n' "$porelo" | grep -Fxq -- "$candidate" || continue
        printf '%s\n' "$client" | grep -Fxq -- "$candidate" || continue
        dpkg --compare-versions "$candidate" ge "$floor" || continue
        if [ -z "$best" ] || dpkg --compare-versions "$candidate" gt "$best"; then best=$candidate; fi
    done
    [ -n "$best" ] || fail "the index holds no porelo-host, porelo and porelo-client of one version at or above the floor $floor"
    printf '%s\n' "$best"
}
[ "${FETCH_HOST_DEB_FUNCTIONS_ONLY:-}" = 1 ] && return 0
[ "$#" = 1 ] || fail 'usage: fetch-host-deb.sh <new directory>'
dest=$1
root=$(cd "$(dirname "$0")/.." && pwd)
defaults=$root/roles/porelo/defaults/main.yml
names=$root/roles/porelo/vars/main.yml
# usage: retried <what> <command>...     the command under the shared rule's pauses and deadline
retried() {
    bash -c '. "$1/.github/actions/porelo-fetch/pinned.sh" && shift && pinned_retry "$@"' retried "$root" "$@"
}
pinned() { sed -n "s/^$1: \"\{0,1\}\([^\"]*\)\"\{0,1\}\$/\1/p" "$defaults"; }
pinned_var() { sed -n "s/^$1: \"\{0,1\}\([^\"]*\)\"\{0,1\}\$/\1/p" "$names"; }
# The role's porelo_host_version is a template (empty on snapshots, the newest); the floor is the one plain version.
floor=$(pinned_var __porelo_host_floor)
url=$(pinned porelo_repository_url)
key_url=$(pinned porelo_key_url)
fingerprint=$(pinned porelo_key_fingerprint)
key_sha256=$(pinned porelo_key_sha256)
[ -n "$floor" ] && [ -n "$url" ] && [ -n "$key_url" ] && [ -n "$fingerprint" ] && [ -n "$key_sha256" ] \
    || fail "cannot read the pins in $defaults"
# A plain Debian version, never a template of the role's: apt would look for a package of that name.
printf '%s\n' "$floor" | grep -Eqx '[0-9][A-Za-z0-9.+~-]*' || fail "the floor is no Debian version: $floor"
# A published snapshot is in the snapshots distribution, a release in releases.
case $floor in *~snapshot.*) distribution=snapshots ;; *) distribution=releases ;; esac
[ ! -e "$dest" ] && [ ! -L "$dest" ] || fail "directory already exists: $dest"
mkdir -m 700 -- "$dest"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# The key by its pinned digest, with Artifactory's second copy when its own address fails; the fingerprint below still
# holds, since the digest and the fingerprint are pinned together.
bash -c '. "$1/.github/actions/porelo-fetch/pinned.sh" && pinned_fetch "$2" "$3" "$4"' fetch "$root" "$key_url" \
    "$key_sha256" "$work/key.asc" || fail "cannot fetch Porelo's key from $key_url"
found=$(gpg --batch --with-colons --show-keys "$work/key.asc" | awk -F: '$1 == "fpr" { print $10 }')
[ "$found" = "$fingerprint" ] || fail "the key at $key_url is not the one with the fingerprint $fingerprint"
gpg --batch --dearmor -o "$work/porelo.gpg" "$work/key.asc"
mkdir -p "$work/lists/partial" "$work/cache/archives/partial" "$work/etc/preferences.d" "$work/etc/sources.list.d"
printf 'deb [signed-by=%s arch=amd64] %s %s main\n' "$work/porelo.gpg" "$url" "$distribution" > "$work/etc/sources.list"
: > "$work/status"
set -- -q -o Dir::Etc="$work/etc" -o Dir::State::Lists="$work/lists" -o Dir::State::status="$work/status" \
    -o Dir::Cache="$work/cache" -o Debug::NoLocking=1 -o APT::Sandbox::User="$(id -un)"
retried "apt-get update" apt-get "$@" -o APT::Update::Error-Mode=any update >&2 || fail "apt cannot read $url $distribution"
version=$(newest_version "$floor" "$@")
printf 'took %s\n' "$version" >&2
# porelo depends on porelo-client of its own version, which a local installation installs from the same directory.
for package in porelo-host porelo porelo-client; do
    (cd "$dest" && retried "apt-get download $package" apt-get "$@" download "$package=$version" >&2) \
        || fail "$url $distribution holds no $package $version"
    deb=$(ls "$dest/${package}_"*.deb)
    [ "$(dpkg-deb --field "$deb" Version)" = "$version" ] || fail "$deb is not $package $version"
done
# porelo depends on porelo-providers, a package of its own versions: the newest the index holds, which a local
# installation's minimal Porelo installs beside porelo from the same directory.
(cd "$dest" && retried "apt-get download porelo-providers" apt-get "$@" download porelo-providers >&2) \
    || fail "$url $distribution holds no porelo-providers"
ls "$dest"/porelo-providers_*.deb > /dev/null || fail "apt downloaded no porelo-providers"
deb=$(ls "$dest"/porelo-host_*.deb)
printf '%s\n' "$deb"
