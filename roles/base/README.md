# base

The host's base: the packages every host gets and podman, with KVM and libvirt running where `base_kvm` asks for them, installed machine-wide, the SSH policy and the public-interface firewall, daily security updates and hardened kernel
settings (see [Hardening](#hardening)); the
`controllers` check for an account's delegated cgroup controllers; and `tasks_from: host` at the end of `up`, writing
`/etc/porelo-host/host.json` (`0644`) and printing it in `up`'s `{"v":1,"state":"host","host":{...}}` line with what the host's card needs
of the host. Its `services` is a list with one entry per port a person's machine forwards to a Unix socket on the host:
`name`, `port`, `opens` (`browser`, `git` or `messaging`), `socket` and, for the transport, `settings` passed on unread
(its `homeserver`). With the forge enabled it holds `forge-web` and `forge-git` (ports `3000` and `3001` by default);
with the room enabled `transport` (port `8448` by default), whose socket is the one the transport adapter's `describe`
reports. An entry out of shape (its name, port, `opens`, socket or `settings`), a `describe` that names not exactly one
socket, or two entries sharing a name or a port stops `up`.

## Requirements

Ubuntu 26.04, run as root on the host itself (`-c local`). With `base_kvm` true, a CPU with virtualization: the role stops on
one without `vmx` or `svm`, before it installs anything. A later run with it false removes nothing.

## Variables

| Variable | Default | What it is |
|---|---|---|
| `base_kvm` | the inventory's `porelo_host_kvm`, else `false` | Whether this host gets KVM and libvirt, for a VM pool or a job that makes a VM. |
| `base_packages` | `[acl, ca-certificates, curl, git, nftables, openssh-server, unattended-upgrades]` | Packages beside podman's and any KVM's. |
| `base_ssh_rate_per_minute` | `10` | New SSH connections a source may open per minute, after the burst, before it is blocked. |
| `base_ssh_burst` | `30` | New SSH connections a source may open at once: an admin's setup, the host's page and a refresh within a minute, from one address. |
| `base_ssh_block_minutes` | `5` | How long a source over the rate stays blocked; a source that never stops gets about one burst per block, harmless with keys only. |
| `base_public_udp_ports` | `[]` | Further UDP ports open on the public interfaces, such as a tunnel's. |
| `base_ssh_forward_groups` | `[]` | Groups whose members may forward local TCP over SSH, such as accounts that jump to a VM; nothing else opens for them. |
| `base_journal_max_use` | `1G` | How much of the disk the persistent journal may take. |
| `base_account` | required when called | An existing account; for `controllers` or `down`. |
| `base_host_path` | `/etc/porelo-host/host.json` | Where `tasks_from: host` writes the host's public summary JSON. |
| `base_transport_command` | `matrix_transport_command`, else the Matrix adapter's path | The transport adapter whose `describe` names the transport entry's socket. |
| `base_transport_port` | `matrix_client_port`, else `8448` | The port a person's machine forwards to the transport. |

`base_host_admin_key_file` defaults to root's `authorized_keys` in the SSH folder, which setup must populate with the pinned
host admin key. Until a follow has taken a state, every `up` adds it to `/etc/ssh/authorized_keys/root` before enabling
the SSH policy, removing no other key; after that the follow owns the file. See [SSH access](../../doc/ssh.md).

## Hardening

- **Admins** (group `porelo-host-admins`, rule `/etc/sudoers.d/porelo-host-admins`): a host admin logs in as their
  own account and becomes root with `sudo` without a password. The collection names no login in either; the follow
  keeps the group's members and their keys in `/etc/ssh/authorized_keys/<login>`. Root's own login closes
  (`PermitRootLogin no`) once a member with a login shell has a plain, root-owned key file holding an Ed25519 key,
  checked again as `up`'s last step after the follow; until then root's key login stays, so a host's first setup as root works and no run locks its admins out.
- **SSH** (`/etc/ssh/sshd_config.d/10-porelo-host.conf`, checked with `sshd -t`): keys only, `MaxAuthTries 3`,
  `LoginGraceTime 20`, `MaxStartups 10:30:60`, no empty passwords, an idle session closed after ten minutes, and only
  Ed25519 keys and certificates, plain or on a security key. No account forwards anything but Porelo's people and the
  groups `base_ssh_forward_groups` names, which may forward local TCP alone (`ssh -J` to a VM).
- **Firewall** (table `inet porelo_host`): only SSH, and the UDP ports `base_public_udp_ports` names, on the public
  interfaces; a source that opens new SSH connections
  faster than `base_ssh_rate_per_minute` after `base_ssh_burst` goes into `ssh_blocked4` or `ssh_blocked6` for
  `base_ssh_block_minutes`, and its new connections are dropped; an established connection keeps working.
- **Updates** (`/etc/apt/apt.conf.d/52porelo-host`): unattended-upgrades installs from the security pockets alone each
  day, removes kernels no longer used and never reboots; Porelo's repository is no allowed origin, so its pinned
  packages stay as `porelo_host_version` sets them. Livepatch is left as the host has it.
- **Kernel and system** (`/etc/sysctl.d/60-porelo-host.conf`): strict reverse path filter, no ICMP redirects accepted or
  sent, SYN cookies, kernel pointers and `dmesg` hidden, unprivileged BPF off; AppArmor must be enabled, or `up`
  stops; `systemd-timesyncd` runs where no other time service does; the journal is kept on disk up to
  `base_journal_max_use`.

- **Daily check**: `porelo-host-check --installed`, installed as `/usr/local/libexec/porelo/porelo-host-check` and run
  daily by `porelo-host-guard.timer` (`Persistent=true`), checks that the firewall table with its SSH block sets is
  loaded, the SSH drop-in stands and `sshd -T` keeps its settings, the apt timers run with unattended-upgrades and its
  settings, and nothing but SSH listens on TCP on a public address or on every address. Each missing guard is one line in the
  journal and fails `porelo-host-guard.service`.

`down` gives root's key login back with the pinned host admin key and opens root's login again before it removes the
admins' rule and group, then removes the update, kernel and journal files and the daily check with its unit and timer; the kernel keeps the
values set until the next boot, and the SSH drop-in stays, so the host stays reachable as before.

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
