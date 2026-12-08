#!/bin/sh
# Runs one of the Ansible tools from the image build/tools-image pins, on this checkout mounted where ansible-galaxy
# expects a collection, as the account that calls it; the same here and in the Build.
# usage: build/tools.sh <command> [<argument>...]    e.g. build/tools.sh ansible-lint -c build/ansible-lint.yml
#        build/tools.sh --fetch-only    puts the image into podman from its archive, as a build on it needs, and runs nothing
set -eu
[ $# -ge 1 ] || { echo "usage: $0 <command> [<argument>...] | --fetch-only" >&2; exit 2; }
root=$(cd "$(dirname "$0")/.." && pwd)
image=$(cat "$root/build/tools-image")
# Taken by digest only: a tag alone could be moved to another image under the same name.
printf '%s\n' "$image" | grep -Eqx '[a-z0-9./-]+:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}' \
    || { echo "REFUSED: build/tools-image names no image by digest: $image" >&2; exit 1; }
# Inside that image already, as a Porelo task built from porelo.yml is, the command runs here, with the checkout linked
# where Ansible finds it as the collection porelo.host.
if [ "${HOST_TOOLS_IN_IMAGE:-}" = 1 ] && [ "$1" != --fetch-only ]; then
    links=$(mktemp -d)
    mkdir -p "$links/ansible_collections/porelo"
    ln -s "$root" "$links/ansible_collections/porelo/host"
    cd "$links/ansible_collections/porelo/host"
    ANSIBLE_COLLECTIONS_PATH=$links PYTHONDONTWRITEBYTECODE=1 exec "$@"
fi
command -v podman >/dev/null || { echo "REFUSED: podman is not installed, and it runs the tools" >&2; exit 1; }
# Where podman lacks the image it is fetched as an archive that keeps its digest, from its registry and then
# Artifactory, by the one rule of the shared scripts, kept for the next run, and loaded. HOST_TOOLS_IMAGES names the
# folder the archive lies in, which the Build fills from its cache.
if ! podman image exists "$image"; then
    archives=${HOST_TOOLS_IMAGES:-${XDG_CACHE_HOME:-$HOME/.cache}/porelo-host/tools-images}
    bash "$root/.github/actions/porelo-fetch/porelo-image.sh" fetch "$image" "$archives" >&2
    bash "$root/.github/actions/porelo-fetch/porelo-image.sh" load "$image" "$archives" >&2
fi
[ "$1" != --fetch-only ] || exit 0
work=/work/ansible_collections/porelo/host
# Only this collection's own variables pass in, so nothing else of the caller's environment reaches the tools.
# The checkout is mounted where Ansible finds it as the collection porelo.host, so the playbooks name its roles so.
exec podman run --rm --userns=keep-id --user "$(id -u):$(id -g)" -e HOME=/tmp --env 'PORELO_HOST_*' \
    -e ANSIBLE_COLLECTIONS_PATH=/work -e PYTHONDONTWRITEBYTECODE=1 \
    -v "$root:$work:Z" -w "$work" "$image" "$@"
