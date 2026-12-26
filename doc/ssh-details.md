# SSH access in detail

How the host's SSH policy, key files, revocation list and socket forwarding work. What a person does and sees is in
[SSH access](ssh.md).

## The daemon's configuration

- **Port.** The host's public interfaces accept SSH on TCP port 22.
- **Drop-in.** The base role installs `/etc/ssh/sshd_config.d/10-porelo-host.conf` before cloud-init's drop-in,
  validates the daemon configuration and reloads it before continuing.
- **Host key.** sshd serves the ed25519 host key alone, so an upgrade of `openssh-server` makes no other. Files of
  other host keys stay, unserved.
- **Authentication.** Password and keyboard-interactive authentication are disabled.
- **Key files.** Every account uses `/etc/ssh/authorized_keys/%u`, owned by root, and `/etc/ssh/porelo-revoked.krl`.

## Root's keys

- **The pin.** Setup must pin the host admin's key in root's `authorized_keys` in the SSH folder (or
  `base_host_admin_key_file`); up adds its key before changing SSH's key source.
- **The follow.** A follow replaces root's active key file with the organization's current host admin keys, and a
  host admin handover takes effect at that follow.
- **Organization Admins.** Their keys stand in the pin, not in root's file: one who needs root lists themselves as that
  machine's admin, a signed change anyone can read.
- **Before the first follow** each `up` adds the seed to the keys there and removes none, so another key that already
  reaches root keeps its way in.
- **After a follow** `up` leaves the file to the follow, and a host admin it replaced does not come back with an old
  seed.

## The revocation list

Installation seeds a valid empty KRL through `ssh-keygen -k` and an atomic rename, without requiring organization
synchronization. A later up preserves the KRL.

## Forwarding

| Forwarding | Every account | `porelo-people` |
|---|---|---|
| Agent forwarding | disabled | disabled |
| X forwarding | disabled | disabled |
| Tunnels | disabled | disabled |
| Local and remote Unix socket forwarding | disabled | allowed, with `StreamLocalBindUnlink yes` |
| Local TCP forwarding | disabled | allowed |
| Remote TCP listeners | disabled | refused by `PermitListen none` |

- **The group keeps its login shell.**
- **Why local TCP forwarding.** OpenSSH forwards no Unix socket while `AllowTcpForwarding` is `no`, and
  `PermitOpen none` refuses socket paths as well, so the group also gets local TCP forwarding: it reaches only what
  the person's shell on the host reaches anyway.
- **Where the keywords stand.** sshd keeps the first value it reads, so both forwarding keywords stand only in the
  `Match` blocks.

## A person's sockets

- **Return socket**: `/run/porelo-host/people/<login>/return.sock`, in a directory of mode 0700 owned by that person.
- **Daemon link**: beside it, `porelod.sock` links to the person's daemon at `/run/user/<uid>/porelo/porelod.sock`, so
  the tunnel forwards to a name known from the login alone.
- **Admission** creates the directory, the link and an `/etc/tmpfiles.d/porelo-person-<login>.conf` boot rule for
  both; a person's own entry at the link's name stays.
- **The install step** restores these for recorded people.
- **Lock and purge** remove both without following links in the person's writable directory.

## Socket permissions

OpenSSH has no per-path allowlist for Unix socket forwarding. SSH provides no extra path authorization layer.

- Porelo must request its return socket in the person's runtime directory; filesystem ownership and directory modes
  determine where the account can write.
- Unix sockets are guarded by file and directory modes alone. In particular, the daemon directory
  `/run/user/<uid>/porelo` must be 0700; service roles set their own socket permissions.
- Forwarding another person's socket fails when their directory is private.

## What the agent rule stops, and what not

- **What it stops.** `AllowAgentForwarding no` means `ssh -A` gives a session no agent.
- **What it does not stop.** It does not keep a person's agent off the host if that person wants it there: a remote
  socket forward to their own agent's socket does the same, and a person with a shell could run a forwarder with no
  sshd rule at all.
- **Why it stays so.** It is a person's own right on their own socket: the scope protects from agents and outsiders.
- **The risk is that person's.** While such a forward stands, root on that host can have anything signed with the key,
  so on a rented machine it asks for a key that signs nothing else. Nothing of Porelo should need it.

## Organization input

The verified organization reader is the packaged host program, `/usr/sbin/porelo-host`, not the collection.

- **The follow.** `porelo-host org follow` reads the applied organization state and writes each admitted person's key
  file, their private runtime directory and the `porelod.sock` link in it, and the host-wide KRL, and ends the
  sessions and the user manager of a person it locks, revokes or purges.
- **At every `up`.** The collection's person step runs that follow, which also restores the runtime directories and
  boot rules of the recorded people; `porelo-host person restore-runtime` does that alone.
- **What enters the KRL.** Only host admin organization revocations and key changes signed by the key owner enter the
  KRL's list of affected users.
- **A project-scoped revocation** removes that project's membership alone; another membership preserves host access,
  and no project operation calls the KRL writer or replaces the pinned host admin key.
- **Key expiry.** The follow reads each person's current card key and expiry from the verified organization and
  supplies the expiry to `write_authorized_key`.
- **Before the first follow**, the host admin's seeded key and the empty KRL provide access.

## Verification

- **Unit fixtures** cover key expiry validation, atomic KRL replacement, runtime directory ownership and boot rules,
  and session termination.
- **Molecule** includes a real SSH Unix socket forward through an isolated account and a TCP listener check. These
  require the installed host environment; a sandbox that cannot bind sockets cannot run the tunnel check.
- **The complete multi-service tunnel acceptance** runs after the service roles and organization reader are
  integrated.

## sshd's penalty score

sshd keeps a score for each source address, by OpenSSH's default, which the collection leaves as it is: on Ubuntu
26.04's OpenSSH 10.2, `authfail:5 noauth:1 min:15 max:600`.

| Event | Score |
|---|---|
| A connection that ends after failed logins | adds 5 seconds |
| One that never tried to log in | adds 1 |
| Time passing | runs it down |
| Above 15 | every **new** connection from that address is refused (see below) |

- **The refusal.** Once the score is above 15, every **new** connection from that address is refused before any
  login, a right key too, until it has run down.
- **A session already open** is not touched.
- **What a person sees.** With the client's `LogLevel ERROR` the middle line of the three in
  [SSH access](ssh.md#a-login-closed-at-once) stands alone, or there is nothing.
- **How long.** On a test machine, four failed logins or thirty runs of `ssh-keyscan` were enough, and it lasted about
  20 seconds; it can grow to the 10 minutes `max:600` says. Trying again at once does not help.
- **The journal.** `journalctl -u ssh` names the address and the reason after "penalty" at sshd's default log level,
  though not for each refusal. The same words can have other causes, a machine restarting for one, so they do not
  prove this one.
- **Lowering it is not offered**: a person's address is not known to the host, and the default protects a public port.
