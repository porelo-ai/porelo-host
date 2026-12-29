# base

The host's base: the packages every host gets and podman, installed machine-wide, the SSH forwarding policy and the
public-interface firewall; `tasks_from: kvm_up`, KVM's packages with libvirt running; the `controllers` check for an
account's delegated cgroup controllers; `tasks_from: bounds`, a memory bound for each person, each service and the VMs; `tasks_from: unbound`, which takes them away on a `local` machine that names no number of people any more; `tasks_from: service_slices`, the bounded slices the gates, the push judge and the follow run in; and `tasks_from: host` at the end of `up`, writing `/etc/porelo-host/host.json`
(`0644`) and printing it in `up`'s `{"v":1,"state":"host","host":{...}}` line with what the host's card needs of the
host. Its `services` is a list with one entry per port a person's machine forwards to a Unix socket on the host:
`name`, `port`, `opens` (`browser`, `git`, `messaging` or `telemetry`), `socket` and, for the transport, `settings` passed on unread
(its `homeserver`). With the forge enabled it holds `forge-web` and `forge-git` (ports `3000` and `3001` by default);
with the room enabled `transport` (port `8448` by default), whose socket is the one the transport adapter's `describe`
reports; on every host `telemetry` and `otlp` (ports `3310` and `3311`), the telemetry's page and intake. An entry out of shape (its name, port, `opens`, socket or `settings`), a `describe` that names not exactly one
socket, or two entries sharing a name or a port stops `up`.

sshd serves the ed25519 host key alone, so an upgrade of `openssh-server` makes no other; ecdsa and rsa key files a
host already has stay where they are.

On a local installation (`porelo_host_installation: local`) it installs no SSH server and sets neither the SSH policy
nor the firewall; `tasks_from: added` records what a role is about to add, `tasks_from: local_person` puts the person
into `porelo-people`, and `tasks_from: down` takes the person out again and removes the groups the record names, as
[Up and down](../../doc/lifecycle.md#a-local-installation) says.

## Pinned images

`tasks_from: image` brings one image, pinned by its digest, into an account's rootless podman, for every role that runs
containers. It takes `base_image`, `base_image_account` and `base_image_environment`. Where `base_image_archives` names
an absolute directory on the host that holds `<digest>.tar`, an OCI archive with that very digest, the image is loaded
from it with skopeo; otherwise it is pulled from its registry. An archive another account can write, or one that holds
another image, stops the run.

## Requirements

Ubuntu 26.04, run as root on the host itself (`-c local`). With `base_kvm` true, a CPU with virtualization: the role
stops on one without `vmx` or `svm`, before it installs anything. A later run with it false removes nothing.

## Variables

| Variable | Default | What it is |
|---|---|---|
| `base_kvm` | whether the inventory's `porelo_host_features` lists `kvm` | Whether this host is to get KVM: the CPU is checked before anything is installed, and `tasks_from: kvm_up` installs it. |
| `base_packages` | `[acl, ca-certificates, curl, git, nftables, openssh-server]` | Packages beside podman's and any KVM's. |
| `porelo_host_people` | worked out | For `tasks_from: bounds`: how many people the machine is for. A `local` machine has bounds only where it is set. |
| `base_account` | required when called | An existing account; for `controllers`, `bounds_account` or `down`. |
| `base_account_uid` | required when called | A service account's uid; for `bounds_account` and `down_bounds`. |
| `base_host_path` | `/etc/porelo-host/host.json` | Where `tasks_from: host` writes the host's public summary JSON. |
| `base_transport_command` | `matrix_transport_command`, else the Matrix adapter's path | The transport adapter whose `describe` names the transport entry's socket. |
| `base_image_archives` | empty | A directory on the host with pinned images as `<digest>.tar`, so their registries need not answer. |
| `base_telemetry_web_socket`, `base_telemetry_web_port` | the telemetry role's | The page's entry in the host's summary. |
| `base_telemetry_intake_socket`, `base_telemetry_intake_port` | the telemetry role's | The intake's entry in the host's summary. |
| `base_transport_port` | `matrix_client_port`, else `8448` | The port a person's machine forwards to the transport. |

`base_host_admin_key_file` defaults to root's `authorized_keys` in the SSH folder, which setup must populate with the
pinned host admin key. Until a follow has taken a state, every `up` adds it to `/etc/ssh/authorized_keys/root` before
enabling the SSH policy, removing no other key; after that the follow owns the file. See [SSH
access](../../doc/ssh.md).

## Example

    - name: Bring the host up
      hosts: localhost
      connection: local
      roles:
        - porelo.host.base

## Behaviour

**Idempotent**: a second run changes nothing, measured by Molecule's idempotence step. **Check mode**: the reading
tasks run in it too, so the checks hold; a check run is not tested yet. **Rollback** is not offered: the packages
stay; the host is given back whole. The `controllers` entry point checks that an existing `base_account`'s user manager
delegates `cpu`, `memory` and `pids`; the forge and Matrix roles call it after making their accounts, before starting
their containers.

## License

GPL-3.0-or-later.
