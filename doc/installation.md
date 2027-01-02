# The installation and its features

What a machine carries of Porelo is one of three installations. Two of them carry features, each installed and taken
out alone; a person's own machine gets its set-up with its first feature. This page is the contract with the programs
that read or drive it: Porelo reads the records, porelo-frontend runs the entry and writes a host's inventory.

| Installation | Where | Written by |
|---|---|---|
| minimal | porelo alone, from its package; no record of this collection | porelo's own setup |
| `local` | a person's own Ubuntu 26.04 machine: a laptop, a WSL distribution, a VM; or a server without an organization | this collection |
| `host` | a real host, reached over ssh | this collection |

**A server without an organization** is a `local` machine whose inventory names `porelo_host_people`:

- **Each person has an account of their own.** `up` runs once, for the first person; each further account comes from
  porelo's setup script with `--user`.
- **The memory is shared evenly** among the number of people named, as
  [Memory for each person](machines-details.md#memory-for-each-person) says. Before an account beyond that number is
  made, the number is raised and `up` runs again.
- **The forge and Matrix serve the first person alone.** Nothing of either is set up for the others.

## The features

| Feature | What it is | Needs |
|---|---|---|
| `matrix` | the Matrix homeserver, its gate and group | – |
| `forge` | the local forge behind its gate and its runner, with the people's forge-token rule and the adapter Porelo reaches it through | – |
| `kvm` | KVM and libvirt | an x86-64 processor |
| `vm-pool` | the VM pool the forge's runner rents from | `forge`, `kvm`, an x86-64 processor |
| `filter` | the message filter, the package `porelo-message-sluice-filter` | – |
| `gvisor` | gVisor, the kernel of its own a task's container can run on | an x86-64 processor, 500 MiB under `/usr` |

**A machine has an x86-64 or a 64-bit ARM processor**, and gets the images and the JDK made for its own. `kvm`,
`vm-pool` and `gvisor` are for x86-64 alone: where one is asked for on another processor, `up`'s check and the root
entry refuse the whole run with that reason, before anything is installed.

`up` installs them in the order `kvm`, `forge`, `vm-pool`, `matrix`; a removal takes them out in the order `vm-pool`,
`kvm`, `forge`, `matrix`, so `vm-pool` goes before `kvm` and `forge`. The root entry installs the filter and then
gVisor after the others and takes them out after them. A removal takes the lock of every other feature it names before
it changes any of them, and asks first who holds the filter or gVisor, so a refusal leaves all of them as they were;
the filter's package and gVisor's script take their own lock when their turn comes. A removal of `kvm` is refused
while any libvirt domain exists.

**A host's telemetry is no feature**: every `up` on a `host` sets it up with the base and `down` takes it out, so no
inventory lists it and no record names it. A `local` installation has none; [Telemetry](telemetry.md) says what a
developer runs instead.

**gVisor comes and goes by Porelo's own script**, `/usr/share/porelo/setup/porelo-gvisor.sh`, which holds the release
and its digest and fetches it from `storage.googleapis.com`; the collection names neither. An install raises an older
release. On a host `up` installs it where `porelo_host_features` lists it, after a check that asks for the processor,
the room and the address, and refuses a named porelo that is too old to bring it. `up` without it in the list leaves
it as it stands, and so does `down`, which says so.

## The records

Every record is `root:root 0644` in a `root:root 0755` directory, so every account reads it without root.

### The installation's kind

`/etc/porelo-host/host.yml` holds `installation` beside its other keys, `local` or `host`. A minimal installation has
no such file.

### Each feature's state

`/etc/porelo-host/features/<feature>.json`, for `matrix`, `forge`, `kvm` and `vm-pool`: one JSON object on one
line, UTF-8, ending in a newline, written whole by a rename.

    {"feature":"forge","state":"installed"}

| `state` | Written |
|---|---|
| `installing` | at the start of the feature's install, before anything of it is changed |
| `installed` | at the end of its install, after every step of it passed |
| `removing` | at the start of its removal, after its exclusive lock was taken |
| (no file) | the feature is absent: never installed, or its removal ended |

- **A reader refuses an unknown key or state by its name**; a later key comes with its reader in the same gathered
  push.
- **`installing` or `removing` while no run holds the installation lock is a partial feature**: a run stopped halfway.
  The next install of the feature ends it as `installed`, the next removal as absent.
- **`filter` has no record here**: its package is the record. It is installed when `porelo-message-sluice-filter`
  stands installed in the package database, partial in any other state the package database names for it, absent
  otherwise.
- **`gvisor` has none either**: Porelo's script says what stands, and an answer the entry does not understand reads
  `unread`, never absent.

### The lock files

Each installed feature has its lock file and its holders' directory, as Porelo's feature locks define them:

    f /run/porelo-features/<feature>.lock 0644 root root -
    d /run/porelo-features/<feature>.d 1777 root root -

- **The installation writes these two lines into `/etc/tmpfiles.d/porelo-feature-<feature>.conf`** for `matrix`,
  `forge`, `kvm` and `vm-pool`, before `installing` turns into `installed`, and has `systemd-tmpfiles --create` make
  them at once. The filter's package ships its own in `/usr/lib/tmpfiles.d/porelo-feature-filter.conf`, and
  gVisor's script keeps gVisor's; porelo's package ships the base directory `/run/porelo-features`.
- **A removal takes the lock exclusively without waiting** before it changes anything, as Porelo's feature locks say.
  Held, it removes nothing and exits 75, naming every holder and why; cannot check, it exits 69 and removes nothing.
  Holding the lock to its end, it removes the feature, then its `tmpfiles.d` file, then the lock file and the holders'
  directory, then its record.
  A taking off with people's accounts takes the homeserver's lock only after them: the Matrix adapter expels each one,
  and it refuses that while the feature is being taken out.

### The installation lock

One change at a time: every run of the entry, from before it reads what stands to its end, and every `up` or `down`, in
its `ansible-playbook` process, holds `/run/porelo-host/installation.lock` exclusively (`flock`); a second run waits for
it. The entry's playbooks inherit it. The directory is `root:root 0755`, the file `root:root 0644`. A reader tells a
running change from a partial one by whether the lock is held, as `/proc/locks` shows, and never takes it.

A removal's tasks run in several processes, so it takes a feature's lock with Porelo's `porelo feature take <feature>
--until-pid <pid> --at-most 3600`, the pid being that of the entry's run or of the run's own `ansible-playbook`: the
feature's lock is kept until that run ends, and at most an hour. A run whose `ansible-playbook` is not a process of the
same machine is refused as unchecked.

### The set-up

The set-up is the host's packages, Porelo machine-wide, the person in `porelo-people` and the people's commands.
`matrix`, `forge`, `kvm` and `vm-pool` need it, `filter` and `gvisor` do not. On a `local` machine its last step
leaves the file `/var/lib/porelo-host/set-up`; without that file one that began is partial, and the next install runs
it again. A host's set-up is `host up`'s.

### The inventory last run

`up` keeps the settings its inventory gave in `/etc/porelo-host/inventory.json`, `root:root 0644`, one JSON object of
the variables it names one by one: `porelo_host_installation`, `porelo_host_name`, `porelo_host_person`,
`porelo_host_distribution`, `porelo_host_version`, `porelo_version`, `porelo_local_packages`, `porelo_host_vm_pool`,
`porelo_host_people`, the limit factors and day bounds, `porelo_host_fetch_gigabytes`, and the forge's
`forge_runner_capacity`, `forge_job_cpus` and `forge_job_memory`, each only where the inventory set it; it holds no
secret, since an inventory holds none. The root entry starts each action from it, setting `porelo_host_features` itself
and, with the set-up, `porelo_host_person`, so a host's name and settings and a local installation's person stay as they
were set; it refuses the file when it holds any other key.
`down` and the removal of the set-up take it away.

## The root entry

The package `porelo-host-collection`, in Porelo's apt channel beside `porelo`, puts the collection under
`/usr/share/porelo-host/collection` and its entry at `/usr/libexec/porelo-host/installation`. The entry runs as root
with plain argv, no shell, no TTY and nothing on standard input, so it runs alike under `pkexec`, `sudo` and
`wsl.exe -u root --exec`. It reads no environment variable it does not set itself, writes its own inventory and runs the
collection with `-c local`.

| Argv after the entry | What it does |
|---|---|
| `install <feature>... [--person <login>]` | sets up what the features need where it is missing, then the features and those they need; nothing else runs again |
| `remove <feature>... [--unsafe-confirmed] [--with-setup]` | takes the features out, and with `--with-setup` the set-up after them |
| `remove --with-setup` | takes out a set-up no feature needs any more |
| `features` | prints each feature's state in one line and changes nothing |
| `plan <install or remove as above>` | prints what the call would do and runs nothing |
| `follow <run>` | prints a run's lines from its first and follows it to its end |
| `take-off --show` | answers what stands before Porelo is taken off this machine, and changes nothing |
| `take-off [--undo firewall] [--undo ssh]` | takes porelo-host's part off, for Porelo's setup script |

- **`--person`** is needed where the machine is not set up and a feature needs it; without it the call is refused with
  64. It names an ordinary login, uid 1000 or more. On a set-up `local` machine it must name the same person. On a host
      it is refused, since a host's people come with its organization.
- **An install on a machine not set up makes it `local`**, however it is reached, and touches no SSH or firewall
  setting. It installs from the channel porelo itself came from (`releases` or `snapshots`, as apt names its source).
  Where no channel lists the installed version, an older one or one installed from a file, the channel that lists
  porelo's other versions counts. It refuses when apt names none, or two.
- **The first step brings `ansible-core`** without its recommendations where it is missing. The package itself depends
  on porelo and python3 alone, and `plan`, the filter and gVisor need no Ansible.
- **`install vm-pool` brings `forge` and `kvm`** where they are missing. Where no pool size was ever given it takes one
  Ubuntu VM and says so in a `note` line.
- **What another feature stands on stays**: `remove forge` or `remove kvm` beside an unnamed `vm-pool`, and
  `--with-setup` beside any unnamed feature, end with a `failed` line and exit 1, nothing changed.
- **`install matrix` over a person's own homeserver is refused**: where a homeserver of the package
  `porelo-matrix-homeserver` stands in a person's account, the install ends with a `failed` line and exit 1, nothing
  changed. The line names the account and says to stop its user unit `porelo-matrix-homeserver.service` and remove its
  volume `porelo-matrix-homeserver` before installing Matrix again; `plan install matrix` says the same.
- **The filter's removal needs `--unsafe-confirmed`**, since without a filter Porelo sends nothing a task writes and
  holds what comes in from a peer the project does not vouch for, until a filter is installed again. Without the option
  the call is refused and says so.
- **`plan remove` of the last features names what nothing needs any more**, in one line after the plan:

      {"v": 1, "state": "unneeded", "packages": ["acl"], "groups": ["porelo-people"], "people": ["alice"], "msg": "<words>"}

  These are parts the set-up added, as the lines of porelo-host in `/var/lib/porelo/added.jsonl` record them, and apt's
  own autoremove, simulated, says which packages nothing else needs. What Porelo's setup script added, such as podman,
  is the script's to take off. `--with-setup` takes them out once Ansible has ended, `ansible-core` among
  them. Porelo, the filter, gVisor and `porelo-host-collection` stay.
- **A set-up left standing is taken out by hand** with `remove --with-setup`.

- **`plan`, `features` and `follow` need no root**: `plan` and `features` run as any account, `follow` as an
  administrator's own, so the password is asked once, for the action itself. An account the run's file or the action is
  not for is refused with 77 and one line `{"v": 1, "state": "refused", "msg": "<why>"}`: every other action run by
  anyone but root, and `follow` by an account outside the group `sudo`.
- **`--detach`** before the action starts it in the background and prints only its first line, which names the run.
- **Its standard output is the lines of [What a program reads](lines.md)**, UTF-8, one JSON object per line. The first
  line names the run, its process and its call, `{"v": 1, "state": "run", "run": "<run>", "pid": <pid>, "start":
  <start>, "action": ["install", "matrix"]}` (`start` field 22 of `/proc/<pid>/stat`, `action` the argv without
  `--detach`). `follow` adds `now` to it, the machine's time when it was asked, so a reader whose clock differs still
  knows how long the run has gone. A run's name is its UTC start and eight random hexadecimal digits,
  `20261213T080600Z-3f9a1c0b`, so it always matches `[A-Za-z0-9._-]{1,64}`; `follow` refuses any other with 64. The
  lines are kept as [the lines kept in a file](lines.md#the-lines-kept-in-a-file) say, in
  `/var/lib/porelo-host/runs/<run>.lines`, the run line in `<run>.run` beside it, both `0640` for the machine's
  administrators (the group `sudo`), so `follow` serves them after a restart of the window; a detached run's own
  diagnostics go to `<run>.stderr`, root's alone.
- **A run's last line is its end**, `{"v": 1, "state": "end", "run": "<run>", "exit": <code>}`, with the code the
  entry exits with. `follow` prints every kept line and follows the run to that line, then exits with the same code,
  so a window that started the run with `--detach` reads its end there. A run with no end line whose process no
  longer runs, as after a restart of the machine, gives `{"v": 1, "state": "lost", "run": "<run>"}` and exit 1.
- **A refused removal names the first held feature, in the removal order, and every one of its holders in one line**
  before it exits 75, each holder an object as `porelo feature holders --json` gives it:

      {"v": 1, "state": "held", "feature": "<feature>", "holders": [{"holder": "porelod", "user": "alice", ...}]}

  and a removal that cannot check, before it exits 69:

      {"v": 1, "state": "unchecked", "feature": "<feature>", "msg": "<why>"}
- **A host keeps its set-up**: `--with-setup` is refused there with 64, in a `plan` too, and no `unneeded` line comes;
  `host down` asks its people and its organization first. Every action is refused where Porelo is not installed from its
  package.
- **`take-off` is for Porelo's setup script alone**, which a person runs: [Taking Porelo off](#taking-porelo-off).

| Exit | Meaning |
|---|---|
| 0 | done |
| 7 | `take-off` alone: something blocks it; the answer is printed and nothing was changed |
| 1 | a step failed; its line names it |
| 64 | an unknown action, feature, flag or login, a missing `--person`, or one a host does not take; nothing ran |
| 69 | a lock could not be checked; nothing was removed |
| 75 | a feature is held; nothing was removed, and the lines name every holder and why; `take-off`: another change runs |
| 77 | refused to this account; nothing ran |

## Taking Porelo off

Porelo's setup script takes Porelo off a machine and is the one caller of `take-off`. It holds the lock of the record
`/var/lib/porelo/added.jsonl` meanwhile, so the entry does not take it again.

**The answer**, one line of JSON on standard output, has five lists: `blocks`, `lost`, `goes`, `stays` and `undo`. What
is for a person goes to standard error. `take-off` makes it anew, prints it and stops with 7 while anything blocks.

| What blocks | When |
|---|---|
| `membership` | somebody recorded still holds one, other than as host administrator alone |
| `project` | its work on this machine's forge is not at its central forge |
| `feature` | somebody holds it, or a virtual machine that is not the pool's keeps KVM |
| `login` | root cannot log in by a key in its own home that sshd takes, on an organization's server; a link to a key file that goes is none |
| `session` | the call came from a login of an account that goes; log in as root and call again |
| `unanswered` | anything that could not be asked; a person whose membership ended and who is not locked yet; a `porelo-host` too old to purge |

**What goes**, in this order, each step safe to run again after a break:

1. On an organization's server the people's accounts, before any feature, a host administrator's last. Each goes
   through `porelo-host person purge <login> --server-taken-off`; one refused stops the run with every feature standing.
2. The features, the telemetry, the organization's follow, the settings, and the groups Porelo made that nobody else is
   in.
3. The message filter and gVisor.
4. The firewall and the SSH policy, each only by its `--undo`.
5. What a feature's own removal keeps for its next install: the JDK of the forge's jobs and the images the pool's VMs
   were made from. libvirt's networks end in step 2 already, where its packages go.
6. The packages the answer names. `porelo`, `porelo-host-collection`, `ansible-core` and what came with them are left to
   the script, since the entry runs on them.

**What stays is named with why**: `before` for what ran here before Porelo, `used` for what something else needs, such
as the packages a firewall that stays runs on, `unrecorded` for what nobody can assign for certain, such as the
accounts of the services on a server set up before there was a record. In such an account everything stays but the
containers, volumes and settings with the service's own names.

**An organization's server keeps the name `up` gave it**, with its line in `/etc/hosts`, `/etc/machine-info` and the
file that keeps cloud-init from setting another, `/etc/cloud/cloud.cfg.d/90-porelo-host-hostname.cfg`. To change it, run
`hostnamectl set-hostname <name>` and put the new name into that line.

**SSH is undone only where nobody is locked out**: every account that stays and can log in must have a usable key in
`authorized_keys` in its SSH folder, and sshd must still listen on port 22. The policy goes first, sshd judges and reads
what is left, and only then the key folder and the revocation list go; where sshd refuses, the policy is back at once.

A server set up without the package `porelo-host-collection` cannot be asked: run `up` once before.

## What `features` says

`features` prints one line and exits 0. It runs no Ansible and changes nothing, so a program may ask it
every few seconds.

    {"v": 1, "state": "features", "kind": "local", "setup": "installed", "features": [{"feature": "kvm", "state": "installed", "before": true, "missing": []}, ...]}

`kind` is `minimal`, `local` or `host`, `setup` is `installed`, `partial` or `absent`, and all six features stand in
the order `matrix`, `forge`, `kvm`, `vm-pool`, `filter`, `gvisor`.

| `state` | When |
|---|---|
| `installed` | its record says so, or all of it stood here before Porelo |
| `installing`, `removing` | its record says so and a run holds the installation lock |
| `partial` with `stopped` | its record says `installing` or `removing`, which `stopped` names, and no run holds the lock |
| `partial` without `stopped` | it has no record, and some of it stands; `missing` names what does not, in words for a person |
| `absent` | it has no record, and nothing of its own stands |
| `unread` | its state cannot be known; `msg` says why |

- **`before`** is true when every part of the feature stood here before Porelo. Only `kvm` can read so: the other
  features have parts only Porelo makes, and the filter's package and gVisor's release are Porelo's own.
- **Parts several features share**, such as podman, do not make a feature `partial` on their own, and neither do
  packages the set-up added.
- **Only a homeserver of the package `porelo-matrix-homeserver` in the person's account counts** as a part of `matrix`,
  and an install of `matrix` refuses it. Any other homeserver is neither reported nor touched.

## What stood before Porelo

Before an install changes KVM, the entry keeps what stands of it in `/var/lib/porelo-host/before/kvm.json`, which no
other program reads. A removal leaves that and says so in a `note` line.

| | `install` | `remove` |
|---|---|---|
| **KVM, whole** | changes nothing; under `vm-pool` it gets a record and a lock, and `before` stays true | changes nothing; with `vm-pool` its record and lock go, and libvirt runs on |
| **KVM, in part** | adds the missing parts | takes out what was added |
| **the person's own homeserver** | refused before anything changes, as [the root entry](#the-root-entry) says | changes nothing and says it stays |

## The inventory, version 3

`host up` and `host down` on a host read an inventory of version 3; the entry writes its own of the same version.

    all:
      hosts:
        localhost:
      vars:
        porelo_host_inventory_version: 3
        porelo_host_installation: host
        porelo_host_name: alpha
        porelo_host_features: [matrix, forge, kvm, vm-pool]
        porelo_host_vm_pool:
          systems: [ubuntu]
          accounts: 2

| Variable | Form | When |
|---|---|---|
| `porelo_host_inventory_version` | `3` | always; any other value stops before anything runs |
| `porelo_host_installation` | `local` or `host` | always, never detected |
| `porelo_host_name` | one lower-case DNS label | `host` only; on `local` the machine's own name is read and made a label, never set |
| `porelo_host_person` | a login with uid 1000 or more | `local` only |
| `porelo_host_people` | a whole number above 0, no fewer than the people already there | optional; unset, a `host` works it out and a `local` machine bounds nobody's memory |
| `porelo_host_fetch_gigabytes` | a whole number from 1 to 1000 | optional; unset, porelo-host's own default holds, as [the host's bounds](machines-details.md#day-bounds-and-the-size-of-a-fetch) say |
| `porelo_host_features` | a list of the feature names, each at most once | always; `[]` installs none |
| `porelo_host_vm_pool` | `systems` from `ubuntu` and `fedora`, each at most once, `accounts` 1 to 8 | only with `vm-pool` |

- **Every other variable stays as version 2 reads it**: `porelo_host_distribution`, `porelo_host_version` and
  `porelo_version`, the limit factors and day bounds, and the forge's `forge_runner_capacity`, `forge_job_cpus` and
  `forge_job_memory`, read only where `porelo_host_features` lists `forge`. No version but 3 is read.
- **Version 2's switches are gone**: `porelo_host_forge`, `porelo_host_kvm` and `porelo_host_room` stop the run by
  name, as `porelo_host_vm_pool` does without `vm-pool`.
- **`up` installs the listed features and leaves the others as they stand**; a feature is taken out only by the
  entry's `remove` or by `down`, which takes out every installed one before the rest.
