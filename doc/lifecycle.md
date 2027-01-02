# Up and down

The collection's two playbooks, `porelo.host.up` and `porelo.host.down`, run on the host itself with `-c local` and
the [JSON line callback](lines.md) `porelo.host.lines`.

## `porelo.host.up`, in two plays

It prepares the host once with no project and no person.

The first play:

1. **`check`**: one read-only look at the machine, reporting everything it lacks at once.
2. **`base`**: packages, podman, the SSH policy and a firewall allowing only port 22 on public interfaces.
3. **[`telemetry`](telemetry.md)**: five containers under an account of their own that keep and show what Porelo's parts
   measure.
4. **`porelo`'s install**: Porelo's signed repository and packages, which make Porelo's account with linger and
   subordinate ids, the pinned host program, the person's planner where the channel publishes it or its version is
   named, and every agent the repository publishes. The host starts nothing of its own for a person: a planner the
   person switched on runs in their account from the boot, and starts only what a run or plan the person ordered
   provides; after a restart of the host, nothing goes on before the person lets it.
5. **KVM with libvirt**, only where `porelo_host_features` lists `kvm`.

The second play:

1. **The [waiting stop](lines.md#the-stop)**, which no role of the collection asks for at present.
2. **`forge` and `vm_pool`**, where the host settings ask for them.
3. **The Matrix homeserver**, where `porelo_host_features` lists `matrix`.
4. **`porelo`'s person part**: the people's sudo rules, the organization's follow and the daily task token sweep,
   after the identity a re-rented host brings. The telemetry's page then opens to the Machine Admins that follow found.
5. **`base`'s host part**, which writes and prints what the host's card needs.

**A second `up`** runs both plays from the top and changes only what differs, read from the commands' own exit codes
and `--json` output, so resuming is idempotence, with no marker file of the playbook's own.

**A host's `.local` name** does not answer after `up`, as the firewall opens no port for it; use a DNS name or a name
entry of your own.

## Resource bounds

| Service | CPU time | Memory | Processes and threads |
|---|---|---|---|
| Forgejo | 2 CPUs | 2 GiB | 1024 |
| Its runner daemon | 1 CPU | 512 MiB | 256 |
| Each job | | | 2048 |
| The telemetry's five containers together | 1 CPU | 1.5 GiB | 512 each |
| The forge's gates together | | 896 MiB and 168 MiB for each person | |
| The homeserver's gate | | 128 MiB and 128 MiB for each person | |
| The telemetry's sockets | | 128 MiB | |
| The push judge | | 512 MiB and 128 MiB for each person, 192 MiB a run | |
| The follow, the token sweep, the VM pool's revert and the telemetry's readers | | 1 GiB, 768 MiB a run of the follow | |

- **The runner's unset job count, CPU and memory bounds** fit the host's share for work beside the VM pool and the
  telemetry, `porelo_host_work_share` percent of it, 1 to 100 and unset 50, as the forge role's README says.
- **`OMP_NUM_THREADS`** defaults to a job's CPU quota.

- **Each person, each service account and the VMs** have a memory bound of their own, written as
  `50-porelo-host.conf` for their systemd slices and worked out anew by every `up`; see
  [Memory for each person](machines-details.md#memory-for-each-person). `down` takes them away; a feature taken out alone leaves
  the people's bound until the next `up`.

- **The last five rows** are the slices `system-porelo-<name>.slice`, on a person's own computer too, where they count
  one person unless a number is named. They are limits, reached in a flood or by the follow while it takes over a large
  repository, and nothing is set aside for them.
- **Connections at once:** 48 and 16 for each person at the forge's page, 16 and 8 at its Git gate, 64 at its runner's,
  32 and 32 at the homeserver's, 8 and 2 pushes being judged. One more is refused until another closes. A push whose
  judgement takes more than a run may is refused, and the pushes beside it go on.
- **What nobody can take:** wherever people are bounded, 64 MiB for SSH, 256 MiB for the system's services with it, 256 MiB for the forge
  and 192 MiB for the homeserver stay theirs while memory is short.

What `up` refuses or notes:

- **Jobs above the share.** Before writing the runner's configuration, `up` refuses jobs that, with the VM pool, would
  take more than that share: capacity × CPUs per job above its part of the processors, or capacity × memory per job
  plus the pool's memory above its part of `MemTotal`, naming both sides and the setting.
- **A share above 50.** `up` writes a note that the host's own work keeps less than half.
- **Too few people.** The check refuses `porelo_host_people` below the people already on the machine.
- **Memory in use above a new bound.** `up` names the people whose processes the lower bound will end.
- **A share outside 1 to 100.** The check refuses it before anything is installed.
- **Missing controllers.** `up` refuses Porelo's account, and the forge's two accounts where it runs, if their user
  managers lack any of `cpu`, `memory` and `pids`, naming the account and every missing controller.
- **A pool too large.** Before changing libvirt or making VMs, it refuses a pool whose memory (systems × accounts per
  system × memory per VM) exceeds that share of `MemTotal`, naming the pool's memory and the host's total memory.

## `porelo.host.down`, the other way round

1. **Checks first**, then pauses the follow timer and service, holds every admitted person's starts with
   `porelo-host starts hold` and checks again. A refusal there, or a hold that fails for anyone, releases the hold
   with `porelo-host starts release`, resumes the timer and names the refusal and each person the hold failed for.
   The hold also stops each held person's running tasks, as their lock would, and refuses the person's own
   `porelo task start` while it stands, so no task of the people `down` keeps, a host admin by default, pushes to the
   host's forge after the second check; a stop that fails refuses `down` by the person's name. Tasks a refused `down`
   stopped stay stopped, for the person to start again; their own starts run as before once the hold is released.
   Recorded people with no host program to hold them refuse `down`. The hold waits for a follow
   under way to end; while it stands, every follow, the timer's and a person's `sudo porelo-host org follow-now`
   alike, is refused with exit 75 and takes no newer signed state, so the second check's answer holds until `down`
   ends. The follow unit counts that refusal as a skipped pass, not a failure.
2. **Refuses while any project's `main` on the host's forge is not known to be at its central forge**, asked afresh
   with `porelo-host project give-back-check`: `ahead`, `moved-on` or `cannot-say`, naming each repository.
    - A row the project file gives no central address has no copy there to hold it.
    - A project whose first repository is not yet on the forge has none either.
    - It is not asked again after a run that closed the forge's gates and then stopped: nobody has pushed since, and the
      copies to compare may be gone. An `up` in between makes it asked again.
    - *Remove it from the lists only* in the window takes the machine off the lists instead and runs nothing on it:
      Porelo, the accounts and all work stay there.
3. **Refuses while any person record in `/etc/porelo-host/people/` still holds a project membership** (a host admin's
   own does not count), naming each person and their memberships with `"Take the project off"` and `"Purge"`.
4. **Once no membership remains**, it takes out every feature `up` set up, the VM pool, KVM, the forge and the
   homeserver, as `porelo.host.remove` does below, then the organization's follow with its read keys, which the forge's
   removal still needs, and the telemetry with everything it kept, and takes the person's key and the host summary off
   last; a feature anybody still holds refuses `down` before it is touched.
5. **The firewall stays on**, so that a machine kept after `down` does not expose the next service unasked; `down`
   ends by saying so, with the command that takes it off.

**When Porelo is taken off a server that is kept**, [the root entry](installation.md#taking-porelo-off) runs `down` with
`porelo_host_taking_off` and the accounts its answer named, `porelo_host_accounts`:

- After the second check each of these people is purged, before any feature, since the purge deletes their identities in
  the forge and the homeserver. Somebody recorded whom the answer did not name stops the run.
- `/var/lib/porelo-host/taking-off` then marks that every check has passed, so a run that broke off after the forge was
  gone is not asked for its projects' work again. The next `up` takes the mark away.
- No follow is run before: it would admit people and purge others while Porelo goes. The answer blocks on everybody who
  is not locked yet, and the timer's own follow locks them.

Every step takes down only what is there, so `down` after a failed `up` works too. A `down` that fails after its
hold leaves the hold standing, and with it every follow refused, until the next `up`, whose person step releases it
with `porelo-host starts release` first, before the follow timer starts and before `porelo-host org follow`; the same
release by hand lets follows run again without an `up`. The release takes only the down's reason: a lock's hold, an
emergency stop's and the one after a host's restart stay, the last until the person's own `porelo lift restart`. An
`up` on a host that was never taken down releases nothing.

## `porelo.host.remove`, one feature at a time

Takes the features `porelo_host_features` names out, in the reverse of the install order, and leaves every other one
as it stands ([the installation and its features](installation.md)). Each feature, before anything of it changes:

1. **Its lock is taken for the run** with `porelo feature take <feature> --until-pid <pid> --at-most 3600`, the pid
   being the run's own, the one holding the installation lock, so nobody takes the feature up again until the run ends,
   or an hour has passed. Held, the run ends with one `held` line naming every holder and why; a lock that cannot be
   checked, or an installed feature whose lock file is missing, ends it with an `unchecked` line saying why.
2. **Its own refusals**: the forge's while any project's work on it is not at its central forge, asked as `down` asks
   it but without pausing the follow; KVM's while any libvirt domain exists, the pool's included. The message filter
   and gVisor are no features of this playbook: the root entry takes them out, and each takes its lock itself.
3. **Then it goes**: its record reads `removing`, its role's own removal runs (KVM's stops and disables libvirt and
   keeps its packages), and its lock file's lines, lock file, holders' records and record are taken away last.

Taking the forge out of a host leaves the host working: `/etc/porelo-host/forge.conf` keeps the host's name and number of
people with an empty `account=`, and the removal ends with one pass of the organization's follow, so that no project
names the removed forge. A follow that fails there is said in a `note` line and tried again by its timer.

A feature with neither record nor lock file is absent and left alone; one a stopped run left `installing` or
`removing` is taken out without a lock to take, since it never had one or lost it already.

## A local installation

`up` and `remove`, run by [the root entry](installation.md#the-root-entry), make and take back the installation on a
person's own Ubuntu 26.04 machine, a laptop, a WSL distribution or a VM, when the inventory says
`porelo_host_installation: local` and names the person's login in `porelo_host_person`, as [The installation and its
features](installation.md) says. Neither is ever detected: an inventory without them, or with a person whose uid is
below 1000, stops before anything runs.

- **With `porelo_host_people`**, as on a server without an organization, each person's memory and each service's is
  bounded as on a host; without it nothing is, and bounds of an earlier number are taken away. See
  [Memory for each person](machines-details.md#memory-for-each-person).
- **The machine's own name** is read, never set: lower case, every other character a hyphen, trimmed to 63, as the
  homeserver's name `matrix.<name>.porelo.internal` takes it. A local inventory names no `porelo_host_name`.
- **The check** also refuses a machine without systemd as PID 1, naming WSL's `systemd=true` under `[boot]` in
  `/etc/wsl.conf`, and a person whose own user manager lacks a delegated `cpu`, `memory` or `pids` on cgroup v2; it
  asks for no SSH host key.
- **`up` sets up** by Porelo's setup script rootless podman's parts and Porelo's package source, then the base packages
  but the SSH server, Porelo's packages with the porelo-host package, the host settings, the features the inventory lists, and the person's login in the
  group `porelo-people`, as a step of its own that says it takes effect at the person's next login.
- **`up` leaves out** the SSH server and the SSH policy, the firewall, renaming the machine and its `/etc/hosts` name,
  the cloud-init setting, every agent package, the host card, and the people's part but for the forge-token sudo
  rule (the forge's two token verbs and `org follow-now` alone), which comes with a local forge.
- **With the Matrix feature**, the person's Matrix port: kept from `/etc/porelo-host/local.json` when it stands, else
  the lowest from 8448 to 8999 that no TCP listener holds on `127.0.0.1`, `::1` or a wildcard (`ss -Hltn`), read
  again right before it is written; none free stops `up`, naming the range. The drop-in
  `/etc/systemd/system/porelo-matrix-client@<login>.socket.d/porelo-host.conf` gives the transport's template
  socket `127.0.0.1:<port>` and `[::1]:<port>`, enabled and started, so PID 1 holds the port from boot whether the
  person is logged in or not. Once both addresses listen, `/etc/porelo-host/local.json` (`root:root 0644`,
  `{"person":"<login>","matrix_port":<port>}`) is written last; Porelo reads it to tell the person's window the port.
  A host has neither file.
- **What it adds is recorded before it is added**, on a host too, in `/var/lib/porelo/added.jsonl` (`root:root 0644`),
  one line for each thing, beside the lines of Porelo's setup script: every package apt's simulated install names as
  new, dependencies included; the groups it makes; the logins it puts into `porelo-people`; on a host the firewall and
  the SSH policy. A run that stopped halfway leaves a record of all it may have added.

**The way back on a local installation** is the root entry's `remove <feature>... --with-setup`; `down` refuses one.
The features go as on a host, the Matrix port first of all: the file Porelo reads, then the socket and its proxy
service stopped and disabled, the drop-in removed and systemd reloaded. Before any feature goes it stops while a
project's work stands nowhere else or a person's membership keeps the set-up, and when `/etc/porelo-host/local.json`
names another person. Then the mark of a complete set-up, the recorded logins in `porelo-people`, the recorded groups,
the forge-token sudo rule and the kept settings go. Last, once Ansible has ended, the entry takes out the recorded
packages nothing else needs, as apt's simulated autoremove names them, and the record itself; it stops when apt would
change any other package. A package that one of the person's needs meanwhile stays.

**When Porelo is taken off**, the same removal runs with the set-up, but the packages the entry itself runs on stay for
Porelo's setup script ([Taking Porelo off](installation.md#taking-porelo-off)).

**Inside WSL**, WSL writes `/etc/hosts` anew at each start unless told otherwise, so the homeserver's name `up` adds
there may not survive a restart of the distribution.

## Running a role alone

Roles run through the playbooks, which load the time limits' factors and day bounds from `playbooks/vars/limits.yml`
and check their form with `playbooks/tasks/limits.yml`. A play that runs a role of the collection alone does both
itself, by the installed collection's path (`<collections path>/ansible_collections/porelo/host/playbooks/...`, not
the collection's name).

- **Without the file**, the role stops on an undefined `__porelo_host_*` variable.
- **Without the check**, a factor out of its range goes unrefused.
