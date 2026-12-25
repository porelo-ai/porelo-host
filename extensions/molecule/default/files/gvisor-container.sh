#!/usr/bin/env bash
# As root on the VM: an ordinary account made for this alone starts a container under the installed gVisor, whose kernel
# must answer in place of the machine's own. The image holds only cat, so no registry is asked.
set -euo pipefail
account=gvisorprobe
said=$(/usr/share/porelo/setup/porelo-gvisor.sh status --json)
python3 -c '
import json, sys
said = json.loads(sys.argv[1])
sys.exit(not (said["state"] == "installed" and said["release"] == said["named"]))' "$said" ||
    { echo "expected the named release installed, got $said" >&2; exit 1; }
trap 'loginctl disable-linger "$account" || true; loginctl terminate-user "$account" 2>/dev/null || true
    userdel --force --remove "$account" 2>/dev/null || true' EXIT
useradd --create-home --shell /bin/bash "$account"
loginctl enable-linger "$account"
uid=$(id -u "$account")
for _ in $(seq 30); do [ -S "/run/user/$uid/bus" ] && break; sleep 1; done
got=$(runuser -u "$account" -- env -i -C "/home/$account" HOME="/home/$account" PATH=/usr/bin:/bin \
    XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" bash -euo pipefail -c '
    mkdir root
    for file in /usr/bin/cat $(ldd /usr/bin/cat | grep -o "/[^ ]*"); do cp -L --parents "$file" root; done
    tar -C root -cf - . | podman import -q - localhost/probe:1 > /dev/null
    podman --runtime /usr/lib/porelo-gvisor/current/runsc --runtime-flag ignore-cgroups run --rm --network none \
        localhost/probe:1 /usr/bin/cat /proc/version')
[ -n "$got" ] && [ "$got" != "$(cat /proc/version)" ] ||
    { echo "expected gVisor's own kernel, got: $got" >&2; exit 1; }
echo "container kernel: $got"
