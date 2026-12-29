# check

`up`'s first task, and what the interface sends by ssh before it installs anything: `files/porelo-host-check`, Python's standard
library alone, as Ansible itself is the first change. It reads and writes no file, and reports every finding at once.
This pre-installation check is one of the permitted collection programs; it does not need the host package.

## Running it

    ssh <machine> python3 - --limits "$(cat limits.json)" --choices '{"kvm": false, "forge": true}' < porelo-host-check

Choices: `installation` (`local` or `host`, unset a host), `person_uid` (a local installation's person's uid), `kvm`,
`forge`, `matrix`, `people` (`porelo_host_people`, unset worked out on a host, and no bounds on a local installation), `forge_memory` and `runner_memory` (their containers' bounds, unset the limits' own), `accounts` (the login of `forge` and `matrix`, whose memory counts wherever it is there), `service_accounts` (the logins of every service, never people of a local installation), `jobs`, `job_cpus`, `job_memory`, `pool` (`systems`, `accounts`, `memory`), `ports`, `telemetry` (whether the host's telemetry takes its part, unset no), `gvisor` (whether gVisor is asked for, unset no), `share_percent`
(`porelo_host_work_share`, unset the limits' half). Each is optional.
`--no-network` leaves the `reach_` findings `unknown`. `--time-limits <line>` takes Porelo's limits line, as `up` sends it: its probes and the reachability
questions wait `services` times their 5 and 10 seconds, a failed connection is tried `retries` times 3 times, `retries` times 2 seconds
apart (at least once), the one clock spanning all tries, and a held package lock is looked at every `polling` times 2
seconds; left out, all four are 1.0. `files/limits.json`, in the tarball, holds the limits, for an interface comparing an
offer before renting too. The form of the answer is in [What a program reads](../../doc/lines.md).

`--bounds` with the same `--choices`, run on the machine itself, answers how its memory is divided: the bound of a person
(`person_kib`), of all logins together (`user_kib`), of the VMs (`machine_kib`) and of each service account (`services`),
the number of `people`, the one worked out (`meant`) and the people `there`, whether the bounds hold together (`holds`),
and who uses more than their new bound (`above`). `kvm` takes one share more on a local installation alone, for the VMs
people start there. `base`'s `bounds` writes that answer. A local installation is answered
only with `people`.

The people there are, on a host, those its organization's follow recorded. On a local installation they are the logins
Porelo runs for: uid 1000 or more but not 65534, lingering, with a folder `.local/share/porelo` or `.config/porelo` in
the home `/etc/passwd` names, and none of the `service_accounts`.

## What it reads

| `id` | Asked |
| --- | --- |
| `kvm_setting` | a yes or no |
| `root` | root; a login that is not is the interface's to tell, as is a closed root |
| `system` | Ubuntu 26.04 |
| `cloud_init`, `packages_free` | the image has finished; no package run is under way; `up` waits up to 5 minutes for one to end, as Ubuntu starts its own daily, and the interface's one look does not |
| `cpus`, `memory` | the machine says |
| `processor` | x86-64 or 64-bit ARM, on a host and wherever `forge` is asked for: their images and JDK are pinned for these alone |
| `pool_processor` | only with `kvm` or a `pool`: an x86-64 processor |
| `virtualization` | `vmx` or `svm`, only with `kvm` on an x86-64 processor |
| `systemd` | systemd as PID 1, only on a local installation; in WSL, `systemd=true` under `[boot]` in `/etc/wsl.conf` |
| `cgroup`, `delegated` | cgroup v2's `cpu`, `memory`, `pids`, delegated to a user by systemd's default; on a local installation to the person's own user manager, which fails rather than being read later when systemd cannot say |
| `route`, `address`, `host_key` | an IPv4 default route, the address it sends from; on a host, an ed25519 host key |
| `reach_<host>`, one for each | TCP to what the run fetches from, the machine's own package sources too; nothing is sent, and all share one clock; a refused or failed connection is tried again, 3 tries 2 s apart, each try named in the finding, so only a target that failed every try fails |
| `reach_<host>` with a file `limits.json` names in `reach.held` | also passes while the host does not answer when that file is already on the machine, and its finding says so |
| `reach_mirror+file:<list>`, one for each | the mirrors an apt mirror list in the sources names, on the same clock; it passes when one answers, as apt goes on to the next, and fails when the list is missing or names none |
| `disk` | reported, refusing nothing until a limit is measured |
| `gvisor_processor`, `gvisor_disk` | only with `gvisor`: an x86-64 processor, and `limits.json`'s `gvisor_free_mib` free under `/usr` |
| `work_share` | only when asked: a whole number of percent from 1 to 100 |
| `pool_shape`, `pool_kvm`, `pool_memory`, `jobs` | the pool and the jobs within the host's share |
| `telemetry` | only with `telemetry`: its part, `limits.json`'s `telemetry`, is at most half of the host's memory; the pool and the jobs share what is left beside it |
| `people` | only when asked: a whole number above 0, and no fewer than the people already there; on a local installation it also fails, naming the folder, when one that says who is there cannot be read |
| `people_memory` | a warning alone, where the machine is too small for everybody's memory bound, on a local installation only with `people`; it stops nothing |
| `ports` | what binds on the host itself is free, but for what this host's own forge or telemetry holds |

## What it cannot know

- That KVM works: a flag does not show a firmware that has it off, and `/dev/kvm` may need a module, loading which is a change. `base` asks KVM after installing.
- A host's accounts' own controllers, as the accounts are made later: `base`'s `controllers` still asks then.
- That a port this host's own forge recorded is still the forge's, on a later `up`: its socket unit says then.
- A store's bucket, as its keys come at the person's step.
- That the packages install, or an image pulls.
- Reach from outside, and how the machine runs under load.

Each role's stop that could only be late, or that can change in between, stays there: see the issue's table.
