# check

`up`'s first task, and what the interface sends by ssh before it installs anything: `files/porelo-host-check`, Python's standard
library alone, as Ansible itself is the first change. It reads and writes no file, and reports every finding at once.
This pre-installation check is one of the four collection script exceptions; it does not need the host package.

## Running it

    ssh <machine> python3 - --limits "$(cat limits.json)" --choices '{"kvm": false, "forge": true}' < porelo-host-check

Choices: `kvm`, `forge`, `jobs`, `job_cpus`, `job_memory`, `pool` (`systems`, `accounts`, `memory`), `ports`, `share_percent`
(`porelo_host_work_share`, unset the limits' half). Each is optional.
`--no-network` leaves the `reach_` findings `unknown`. `--time-limits <line>` takes Porelo's limits line, as `up` sends it: its probes and the reachability
questions wait `services` times their 5 and 10 seconds, a failed connection is tried `retries` times 3 times, `retries` times 2 seconds
apart (at least once), the one clock spanning all tries, and a held package lock is looked at every `polling` times 2
seconds; left out, all four are 1.0. `files/limits.json`, in the tarball, holds the limits, for an interface comparing an
offer before renting too. The form of the answer is in [What a program reads](../../doc/lines.md).

## The daily check

    porelo-host-check --installed

On a set-up host, as root: whether every guard `up` put in place still is, read only: the firewall table
`inet porelo_host` with its SSH block sets, the SSH drop-in and `sshd -T`'s settings, the apt timers with
unattended-upgrades and its settings, and what listens on TCP on the addresses of the default routes' interfaces or on
every address, SSH alone allowed. UDP is left out: `ss` lists a client's socket, such as DHCP's or the clock's, as it
lists a service's, and the firewall drops every UDP packet from outside. A failed `ip` or `ss`, or a host with no
default route, is a line of its own. It takes no argument but `--root`, and prints one line per missing guard and exits
1, `every guard is in place` and 0, or `the check could not run: <error>` and 2. The base role installs it with a daily timer; see
[base](../base/README.md#hardening).

## What it reads

| `id` | Asked |
| --- | --- |
| `kvm_setting` | a yes or no |
| `root` | root; a login that is not is the interface's to tell, as is a closed root |
| `system` | Ubuntu 26.04 |
| `cloud_init`, `packages_free` | the image has finished; no package run is under way; `up` waits up to 5 minutes for one to end, as Ubuntu starts its own daily, and the interface's one look does not |
| `cpus`, `memory` | the machine says |
| `virtualization` | `vmx` or `svm`, only with `kvm` |
| `cgroup`, `delegated` | cgroup v2's `cpu`, `memory`, `pids`, delegated to a user by systemd's default |
| `route`, `address`, `host_key` | an IPv4 default route, the address it sends from; an ed25519 host key |
| `reach_<host>`, one for each | TCP to what the run fetches from, the machine's own package sources too; nothing is sent, and all share one clock; a refused or failed connection is tried again, 3 tries 2 s apart, each try named in the finding, so only a target that failed every try fails |
| `reach_<host>` with a file `limits.json` names in `reach.held` | also passes while the host does not answer when that file is already on the machine, and its finding says so |
| `reach_mirror+file:<list>`, one for each | the mirrors an apt mirror list in the sources names, on the same clock; it passes when one answers, as apt goes on to the next, and fails when the list is missing or names none |
| `disk` | reported, refusing nothing until a limit is measured |
| `work_share` | only when asked: a whole number of percent from 1 to 100 |
| `pool_shape`, `pool_kvm`, `pool_memory`, `jobs` | the pool and the jobs within the host's share |
| `ports` | what binds on the host itself is free, but for what this host's own forge holds |

## What it cannot know

- That KVM works: a flag does not show a firmware that has it off, and `/dev/kvm` may need a module, loading which is a change. `base` asks KVM after installing.
- The account's own controllers, as the account is made later: `base`'s `controllers` still asks then.
- That a port this host's own forge recorded is still the forge's, on a later `up`: its socket unit says then.
- A store's bucket, as its keys come at the person's step.
- That the packages install, or an image pulls.
- Reach from outside, and how the machine runs under load.

Each role's stop that could only be late, or that can change in between, stays there: see the issue's table.
