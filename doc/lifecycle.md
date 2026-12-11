# Up and down

The collection's two playbooks, `porelo.host.up` and `porelo.host.down`, run on the host itself with `-c local` and
the [JSON line callback](lines.md) `porelo.host.lines`.

## `porelo.host.up`, in two plays

It prepares the host once with no project and no person.

The first play:

1. **`check`**: one read-only look at the machine, reporting everything it lacks at once.
2. **`base`**: packages, KVM with libvirt only where `porelo_host_kvm` asks for it, podman, the SSH policy and a
   firewall allowing only port 22 on public interfaces.
3. **`porelo`'s install**: Porelo's signed repository and packages, which make Porelo's account with linger and
   subordinate ids, the pinned host program, the person's planner where the channel publishes it or its version is
   named, and every agent the repository publishes. The host starts nothing of its own for a person: a planner the
   person switched on runs in their account from the boot, and starts only what a run or plan the person ordered
   provides; after a restart of the host, nothing goes on before the person lets it.

The second play:

1. **The [waiting stop](lines.md#the-stop)**, which no role of the collection asks for at present.
2. **`forge` and `vm_pool`**, where the host settings ask for them.
3. **The Matrix homeserver**, unless `porelo_host_room` is off.
4. **`porelo`'s person part**: the people's sudo rules, the organization's follow and the daily task token sweep,
   after the identity a re-rented host brings.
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

- **The runner's unset job count, CPU and memory bounds** fit the host's share for work beside the VM pool,
  `porelo_host_work_share` percent of it, 1 to 100 and unset 50, as the forge role's README says.
- **`OMP_NUM_THREADS`** defaults to a job's CPU quota.

What `up` refuses or notes:

- **Jobs above the share.** Before writing the runner's configuration, `up` refuses jobs that, with the VM pool, would
  take more than that share: capacity × CPUs per job above its part of the processors, or capacity × memory per job
  plus the pool's memory above its part of `MemTotal`, naming both sides and the setting.
- **A share above 50.** `up` writes a note that the host's own work keeps less than half.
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
    - `porelo-host down --give-back-anyway` gives the host back knowingly, its work lost.
3. **Refuses while any person record in `/etc/porelo-host/people/` still holds a project membership** (a host admin's
   own does not count), naming each person and their memberships with `"Take the project off"` and `"Purge"`.
4. **Once no membership remains**, it takes the homeserver, the VM pool and the forge off the host, and takes the
   person's key and the host summary off last.
5. **The firewall stays on**, so that a machine kept after `down` does not expose the next service unasked; `down`
   ends by saying so, with the command that takes it off.

Every step takes down only what is there, so `down` after a failed `up` works too. A `down` that fails after its
hold leaves the hold standing, and with it every follow refused, until the next `up`, whose person step releases it
with `porelo-host starts release` first, before the follow timer starts and before `porelo-host org follow`; the same
release by hand lets follows run again without an `up`. The release takes only the down's reason: a lock's hold, an
emergency stop's and the one after a host's restart stay, the last until the person's own `porelo lift restart`. An
`up` on a host that was never taken down releases nothing.

## Running a role alone

Roles run through the playbooks, which load the time limits' factors and day bounds from `playbooks/vars/limits.yml`
and check their form with `playbooks/tasks/limits.yml`. A play that runs a role of the collection alone does both
itself, by the installed collection's path (`<collections path>/ansible_collections/porelo/host/playbooks/...`, not
the collection's name).

- **Without the file**, the role stops on an undefined `__porelo_host_*` variable.
- **Without the check**, a factor out of its range goes unrefused.
