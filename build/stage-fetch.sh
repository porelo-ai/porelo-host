#!/bin/sh
# Stage the shared download scripts and mirror lists into the base role's files, so the collection's tarball carries the
# one copy that .github/actions/porelo-fetch holds and the role puts it on a host; the staged folder is never tracked.
# usage: build/stage-fetch.sh
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
source_dir=$root/.github/actions/porelo-fetch
dest=$root/roles/base/files/porelo-fetch
for file in pinned.sh porelo-image.sh porelo-packages.sh mirrors; do
    [ -e "$source_dir/$file" ] || { echo "FAILED: $source_dir/$file is missing" >&2; exit 1; }
done
rm -rf -- "$dest"
mkdir -p -- "$dest/mirrors"
cp -- "$source_dir/pinned.sh" "$source_dir/porelo-image.sh" "$source_dir/porelo-packages.sh" "$dest/"
cp -- "$source_dir"/mirrors/*.list "$dest/mirrors/"
echo "staged $dest" >&2
