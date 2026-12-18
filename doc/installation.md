# The installation and its features

What a machine carries of Porelo is one of three installations, and the full ones carry features that are installed
and taken out each alone. This page is the contract with the programs that read or drive it: Porelo reads the
records, porelo-frontend runs the entry and writes a host's inventory.

| Installation | Where | Written by |
|---|---|---|
| minimal | porelo alone, from its package; no record of this collection | porelo's own setup |
| `local` | a person's own Ubuntu 26.04 machine: a laptop, a WSL distribution, a VM | this collection |
| `host` | a real host, reached over ssh | this collection |

## The features

| Feature | What it is | Needs |
|---|---|---|
| `matrix` | the Matrix homeserver, its gate and group | – |
| `forge` | the local forge behind its gate, its runner and build reader; the organization's follow and the people's forge-token rule are the people's part, set up after it | – |
| `kvm` | KVM and libvirt | – |
| `vm-pool` | the VM pool the forge's runner rents from | `forge`, `kvm` |
| `filter` | the message filter, the package `porelo-message-sluice-filter` | – |

`up` installs them in the order `kvm`, `filter`, `forge`, `vm-pool`, `matrix`; a removal takes them out in the order
`filter`, `vm-pool`, `kvm`, `forge`, `matrix`, so `vm-pool` goes before `kvm` and `forge`. A removal takes the lock of
every feature it names before it changes any of them, so a refusal leaves all of them as they were. A removal of
`kvm` is refused while any libvirt domain exists.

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

### The lock files

Each installed feature has its lock file and its holders' directory, as Porelo's feature locks define them:

    f /run/porelo-features/<feature>.lock 0644 root root -
    d /run/porelo-features/<feature>.d 1777 root root -

- **The installation writes these two lines into `/etc/tmpfiles.d/porelo-feature-<feature>.conf`** for `matrix`,
  `forge`, `kvm` and `vm-pool`, before `installing` turns into `installed`, and has `systemd-tmpfiles --create` make
  them at once. The filter's package ships its own in `/usr/lib/tmpfiles.d/porelo-feature-filter.conf`; porelo's
  package ships the base directory `/run/porelo-features`.
- **A removal takes the lock exclusively without waiting** before it changes anything, as Porelo's feature locks say.
  Held, it removes nothing and exits 75, naming every holder and why; cannot check, it exits 69 and removes nothing.
  Holding the lock to its end, it removes the feature, then its `tmpfiles.d` file, then the lock file and the holders'
  directory, then its record.

### The installation lock

One change at a time: every run as root through the lines callback, so every run of the entry and every `up` or
`down`, holds `/run/porelo-host/installation.lock` exclusively (`flock`) in its `ansible-playbook` process for its
whole length; a second run waits for it. The directory is `root:root 0755`, the file `root:root 0644`. A reader tells a
running change from a partial one by whether the lock is held, as `/proc/locks` shows, and never takes it.

A removal's tasks run in several processes, so it takes a feature's lock with Porelo's
`porelo feature take <feature> --until-pid <pid> --at-most 3600`, the pid being the one that holds the installation
lock: the feature's lock is kept until the run ends, and at most an hour.

### The inventory last run

`up` keeps the settings its inventory gave in `/etc/porelo-host/inventory.json`, `root:root 0644`, one JSON object of
the variables it names one by one: `porelo_host_installation`, `porelo_host_name`, `porelo_host_person`,
`porelo_host_distribution`, `porelo_host_version`, `porelo_version`, `porelo_local_packages`, `porelo_host_vm_pool`, the limit factors and day
bounds, and the forge's `forge_runner_capacity`, `forge_job_cpus` and `forge_job_memory`, each only where the inventory
set it; it holds no secret, since an inventory holds none. The root entry starts each action from it, setting
`porelo_host_features` itself and, for `full`, `porelo_host_person`, so a host's name and settings and a local
installation's person stay as they were set; it refuses the file when it holds any other key. `down` removes it.

## The root entry

The package `porelo-host-collection`, in Porelo's apt channel beside `porelo`, puts the collection under
`/usr/share/porelo-host/collection` and its entry at `/usr/libexec/porelo-host/installation`. The entry runs as root
with plain argv, no shell, no TTY and nothing on standard input, so it runs alike under `pkexec`, `sudo` and
`wsl.exe -u root --exec`. It reads no environment variable it does not set itself, writes its own inventory and runs the
collection with `-c local`.

| Argv after the entry | What it does |
|---|---|
| `install <feature>...` | installs the named features, in the order above |
| `remove <feature>...` | takes the named features out, in the reverse order |
| `remove filter --unsafe-confirmed` | takes the filter out; without the flag it prints why that is unsafe and removes nothing |
| `full --person <login>` | from the minimal installation to `local`, for the person's login (uid 1000 or more), from the channel porelo itself came from (`releases` or `snapshots`, as apt names its source); refused when apt names none, or two |
| `minimal` | from `local` back to the minimal installation: every feature out, the person out of the group, what the installation added removed |
| `plan <one of the above>` | prints the run's plan line and runs nothing |
| `follow <run>` | prints a run's lines from its first and follows it to its end |

- **`plan` and `follow` need no root**: an administrator runs them as their own account, so the password is asked
  once, for the action itself. An account the run's file or the action is not for is refused with 77 and one line
  `{"v": 1, "state": "refused", "msg": "<why>"}`: every action but these two run by anyone but root, and `follow` by
  an account outside the group `sudo`.
- **`--detach`** before the action starts it in the background and prints only its first line, which names the run.
- **Its standard output is the lines of [What a program reads](lines.md)**, UTF-8, one JSON object per line. The first
  line names the run and its process, `{"v": 1, "state": "run", "run": "<run>", "pid": <pid>, "start": <start>}`
  (`start` field 22 of `/proc/<pid>/stat`). A run's name is its UTC start and eight random hexadecimal digits,
  `20261213T080600Z-3f9a1c0b`, so it always matches `[A-Za-z0-9._-]{1,64}`; `follow` refuses any other with 64.
  The lines are kept as [the lines kept in a file](lines.md#the-lines-kept-in-a-file) say, in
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
- **A host is no laptop**: `full` and `minimal` are refused on an installation `host`, and every action on a machine
  where Porelo is not installed from its package.

| Exit | Meaning |
|---|---|
| 0 | done |
| 1 | a step failed; its line names it |
| 64 | an unknown action, feature, flag or login; nothing ran |
| 69 | a lock could not be checked; nothing was removed |
| 75 | a feature is held; nothing was removed, and the lines name every holder and why |
| 77 | refused to this account; nothing ran |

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
| `porelo_host_features` | a list of the feature names, each at most once | always; `[]` installs none |
| `porelo_host_vm_pool` | `systems` from `ubuntu` and `fedora`, each at most once, `accounts` 1 to 8 | only with `vm-pool` |

- **Every other variable stays as version 2 reads it**: `porelo_host_distribution`, `porelo_host_version` and
  `porelo_version`, the limit factors and day bounds, and the forge's `forge_runner_capacity`, `forge_job_cpus` and
  `forge_job_memory`, read only where `porelo_host_features` lists `forge`. No version but 3 is read.
- **Version 2's switches are gone**: `porelo_host_forge`, `porelo_host_kvm` and `porelo_host_room` stop the run by
  name, as `porelo_host_vm_pool` does without `vm-pool`.
- **`up` installs the listed features and leaves the others as they stand**; a feature is taken out only by the
  entry's `remove` or by `down`, which takes out every installed one before the rest.
