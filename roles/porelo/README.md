# porelo

`tasks_from: prepare` prepares the machine with Porelo's own setup script: the package key, the package source and
podman's parts. Where an installed porelo brings a script that follows the contract Setup, that one runs; otherwise the
one the collection carries, only with the SHA-256 pinned in `vars/main.yml`. No step fetches a script on the host.

`tasks_from: install` installs the exact Debian versions `porelo_version` and `porelo_host_version` of `porelo` and
`porelo-host` from the same signed apt repository and distribution. On the snapshots channel both are empty unless the
inventory names them, and an empty one installs the newest the channel's signed index holds; the releases channel lists
no `porelo-host` yet, so there `up` refuses first unless the version is named or local packages bring it; `up` names the
versions it took on a note line. A dpkg version comparison refuses a host program older than the named version, or else
older than `0.5.1~snapshot.718`, the oldest published one with the verbs the collection calls, identity export and
import and starts hold and release among them, with the follow refused while a down's hold stands, and which reads the
central forge's adapter from the organization's settings, and names both versions. Snapshot pins must name the complete
Debian build version.
The person's planner, `porelo-planner`, comes from the same repository: pinned by `porelo_planner_version`, or else the
snapshots channel's newest. The releases channel publishes no planner yet, so there up installs none unless the
inventory names a version or local packages bring one, and says so on its note line. Its package installs the planner and its user unit
`porelo-planner.service`, enabled for no account: the collection never enables it, for a person or with
`systemctl --global`. A person switches it on in their own account; it then runs from the host's boot without a login,
since the host program lets every admitted person's account linger. A locked person's account keeps its linger until
the purge, but its user manager, and with it the planner, does not start at the next boot.
With `porelo_local_packages` set to a root-owned package directory on the host, up refreshes the repository for
dependencies and installs that local batch before comparing versions. The version variables still pin the programs they name.

The follow service and runtime restoration call `porelo-host org follow`. Immediate refresh and pin renewal use
`org refresh` and `org renew-pin`, with their input on standard input. No person helper, stop helper or token wrapper
is installed.
The packaged `forge issue-token`, `forge lend-token`, `org follow-now`, `task start *`, `task end *`,
`task show *` and `test-switches --json` commands have seven separate sudo rules; `org follow-now`, which sudo allows with no argument at all (`""`), has the host follow its
organization at once instead of at the timer's next pass. Command defaults reset the environment, disable `env_keep`
and forbid `setenv`; `task sweep` runs from the daily timer. Arrivals use a published file's read ACL, with no sudo
rule.
Both install and down remove the former programs, including the development VM tool. This role has no script exception.
Units calling the host program set no extra environment variables, environment files or inherited environment names.

The organization's integration uses private return-socket directories with the daemon link
and the `porelo-people` group; the verified organization state belongs in
`/etc/porelo-host/organization/applied.json`, see
[the host's state taken from the organization](../../doc/local-forge.md#the-hosts-state-taken-from-the-organization);
`/etc/porelo-host/people/<user>.conf` records each person's `member=host-admin` and `member=<project> project-admin|developer`
memberships, `locked=` state, the one card's `ssh=` key and `expires=`, with an optional lock `reason=`.
`tasks_from: people`
runs at the start of `down` and refuses before
anything is stopped while any record in `/etc/porelo-host/people/` holds a project membership, naming each person and
their memberships with `"Take the project off"` and `"Purge"`. A host admin's own membership does not stop it: down is
the host admin's act, and an organization never lacks one.

`tasks_from: give_back_check` is down's refusal before anything is stopped: it asks `porelo-host project
give-back-check` and, unless `porelo_host_give_back_people` is false, the people check; then it pauses the follow,
waiting for an active one, and asks both again. On a refusal it resumes the follow and fails with the refusal's text.
The first of the two questions is `tasks_from: central_work`, which the forge's removal asks too; it is left out where
an earlier removal closed the forge and stopped. With `porelo_host_give_back_hold` true, as `down` sets it, it holds
every admitted person's starts and stops their running tasks (`porelo-host starts hold`) before the second answer, and
a refusal or a failed hold releases them again (`porelo-host starts release`). While the hold stands, every follow is
refused with exit 75, which the follow unit counts as a skipped pass. `tasks_from: person` releases the down's hold
first on the next `up`, before it starts the follow.

Root's `porelo-host-follow.timer` runs `org follow` a minute after boot and then five minutes after each run ended,
times `porelo_host_limits_polling`. It fetches the organization using
the host's deploy key in an isolated unit with network access, reconciles cards and project memberships, and publishes
`organization/projects/<project>.json`, naming the host, with a read ACL for each unlocked member, and `organization/persons/<login>.json`, holding that person's projects as
`{"projects": [...]}`, with a read ACL for that person alone, gone with their last membership, so `porelo project list`
names their projects before a first start there. Accounts with no
membership or host admin role are locked when the host takes the change, within five minutes or at once on `org refresh`
or a person's `sudo -n porelo-host org follow-now`, and purged on
the first follow seven days after the recorded lock day; readmission
before then restores the existing account, completing subordinate IDs and linger after an interrupted admission.
Purge deletes the person's Forgejo users and their tokens, including the task gate's user.
A person still listed in a project, locked there or holding a revoked card,
is locked and never purged. A card replaced under another key takes the login back, while the old key stays on the KRL
for good. A host with an imported identity that holds at least one repository follows without a token. On any other,
nothing is followed until `org refresh`, given the host admin's central token once on
standard input, has had `porelo org add-read-key` add the host's read key; the token is kept nowhere, and until then
`org status` answers `"organization":"waiting-for-token"`. Each follow also compares the projects in the taken
state with the host's project records. With a forge, it registers each new project under an unlocked project admin
and that admin's current signing key. The follow takes each repository the state names with the read key the host
carries for it, without a token. The project stands as `waiting-for-token` until the host holds them all; one it carries
no key for, or whose key the central forge refuses, needs `org refresh` with the host admin's central token on standard
input. The token is kept in memory for that refresh alone. Empty standard input follows immediately without one. A token
first adds the host's organization key where the host has added none yet, and adds it again where the host's own key no
longer reaches the organization. Where that key works, a token is taken only while a project, a repository or a held
take-off waits for one, or before any follow recorded anything, with a forge or without; otherwise refresh changes
nothing and exits 65 with "nothing on this host waits for a token; org refresh requires empty standard input". A
project or repository signed since the last pass is seen only after the next one, so `org follow` runs first.
A host without a forge admits the members without running a forge command.

Taking a project off runs the project helper's removal after membership revocation. An unpushed commit keeps the
project `held`; `org status` names its repositories and commits, and each follow checks again with root's read-only
deploy keys. A missing key or unavailable comparison keeps the project
and names the failed check. No central write
token is needed for that comparison. A follow that fails part-way has still taken the state: it takes members' read
access away first, and the next follow retries the rest. Root's `0600` `organization/host-projects.json` retains
unfinished registration, migration and room work independently of the accepted revision. Status includes these
projects and each person's scheduled `purge_on` day.

At `up`, the root-owned `0600` machine file's `organization` mapping supplies `settings` (the unparsed text of
`organization.yml`), `known_hosts` (the central forge's SSH host key lines) and `pin` (one `login key` line per admin
key, including backups). Where the settings name the central forge's
adapter (`settings.forge_adapter`), `up` installs `porelo-adapter-<name>`, raised in the same step as Porelo where no
`porelo_version` is named, and stops before it writes any of these files when the installed `porelo` or `porelo-host` is
too old to read that name. Without it, `up` says in a note that the host cannot add read keys. They become root-only
files under `/etc/porelo-host/organization/`; repeated setup preserves
the pin advanced by a successful follow. Setup generates `read/organization` once as an Ed25519 key and returns its
public half as `organization_read_key` in `host.json`. `org renew-pin` takes replacement login/key lines on standard input. The directory and its `projects` and `persons`
subdirectories permit traversal so member ACLs work; credentials and applied state remain root-only.

**A re-rented host keeps its identity.** Its preparation puts the identity Porelo's vault keeps for it beside the
machine file, as root's `0600` `identity.json`. Before any read key is made or the follow runs, `up` hands that file
to `porelo-host identity import` on standard input. The import writes the organization's and the repositories' read keys
in the host program's own form. On a fresh host it also replaces cloud-init's first-boot SSH host keys. `up` then
removes the file, whether the import passed or not, and reloads sshd when the import answered `imported`. So the read
keys stay registered at the central forge between rentals, and a person's `known_hosts` stays valid. No key text
becomes a variable, an output or a command line. Without the file, `up` makes a new identity as above. `down` leaves
the identity in the vault and removes nothing at the central forge; giving a host up for good is Porelo's
`porelo host give-up`.

Follow makes no Matrix room for a project, and no account runs a homeserver of its own. A plan's chat is on the host's
one homeserver behind its gate, in the rooms Porelo and the Matrix transport keep for its conversations. No Matrix
admins file is written.

Matrix admission stores no machine or registration token. Purge runs `porelo-message-transport-matrix expel <login>`
as `porelo-matrix`, including after a prior lock, with the homeserver administrator's token from
`porelo/matrix/gate/admin-token` in the `porelo-matrix` account's config folder on stdin alone. Every command run as another account
starts in `/` with that account's own `HOME`. See [Matrix access](../../doc/matrix.md) for the gate boundary.

The program provides `forge issue-token`, `forge lend-token`, `task start <task> [--goes-on-in porelo/<name>]`,
`task end <project> <task>`,
`task show <fingerprint>` and root's `task sweep`. The person role configures their sudo rules and the daily persistent
`porelo-host-task-sweep.timer` once its runtime and follow commands are available.
Certificates stay in root's private task records; token answers leave through stdout alone. See the
[task certificate contract](../../doc/task-certificates.md) for validation, Porelo's own check and token scopes.
The push judge's replacement is unavailable. Arrivals are published with a project member read ACL; see
[each push judged](../../doc/local-forge.md#each-push-judged-when-it-arrives).

**The host's test mode.** The person entry writes `/etc/porelo-host/test-mode.json` from `porelo_host_test_switches`,
for measuring and test hosts alone, and `down` always takes it away. See [test mode](../../doc/task-certificates.md#test-mode).

The account-bound entry points (`main`, `project`, `down`) remain on disk for an explicit `porelo_account`
when called directly; `up` and `down` do not call them.

## Requirements

Ubuntu 26.04, run as root on the host itself (`-c local`).

## Variables

| Variable | Default | What it is |
|---|---|---|
| `porelo_distribution` | `{{ porelo_host_distribution \| default('releases') }}` | Which of Porelo's published distributions (`releases` or `snapshots`) the host installs from. |
| `porelo_version` | `0.5.0`; on snapshots empty | Exact Debian version of Porelo; empty takes the channel's newest. |
| `porelo_host_version` | empty | Exact Debian version of the host program, from the same source; empty takes the snapshots channel's newest. The releases channel lists no `porelo-host` yet: there `up` refuses an empty one before it installs anything, unless `porelo_local_packages` brings it. |
| `porelo_planner_version` | empty | Exact Debian version of the person's planner; empty takes the snapshots channel's newest and installs none from the releases channel, which publishes none yet. |
| `porelo_local_packages` | empty | Root's directory of local Debian packages; empty selects the signed repository. |
| `porelo_local_setup_script` | empty | A setup script of Porelo's handed over on the host, in place of the one the collection carries. |
| `porelo_local_setup_sha256` | empty | The SHA-256 the handed-over setup script must have. |
| `porelo_prepare_check` | `false` | Whether `prepare` only judges the script that would run, and changes nothing. |
| `porelo_account` | required (account entry points only) | The account Porelo's tasks run as when an account entry point is called directly. |
| `porelo_machine_file` | `/etc/porelo-host/setup/machine.yml` | The machine file read by `project` and `down` when called directly. |
| `porelo_host_give_back_people` | `true` | Whether `give_back_check` also refuses while a person holds a membership. |
| `porelo_host_taking_off` | `false` | Whether Porelo is taken off a server that is kept; the root entry alone sets it. |
| `porelo_host_accounts` | `[]` | The recorded people whose accounts go then; anybody else recorded stops the run. |
| `porelo_host_give_back_hold` | `false` | Whether `give_back_check` holds every admitted person's starts and stops their running tasks; `down` sets it. |

## Example

    - name: Install Porelo's pinned programs
      hosts: localhost
      connection: local
      tasks:
        - name: Install Porelo
          ansible.builtin.include_role:
            name: porelo.host.porelo
            tasks_from: install

## Behaviour

**Idempotent**: a second run changes nothing, measured by Molecule's idempotence step. **Check mode**: the reading tasks
run in it too; a check run is not tested yet. **Rollback** is not offered; `down` stops the tasks and clears the vault,
and the packages stay with the host.

## License

GPL-3.0-or-later.

SSH policy and initial key/KRL installation belong to `base`. The person helper creates
`/run/porelo-host/people/<login>` (0700, owned by the person) with the link `porelod.sock` to the person's
`/run/user/<uid>/porelo/porelod.sock`, and a per-person tmpfiles rule for both at admission; lock and purge remove
them. Lock terminates sessions and stops the user manager even if a service hook refuses.
The follow applies card keys and expiries, rebuilds the KRL and locks revoked accounts, and applies each project's
person roles and locks to its forge teams and allowed signers. Other projects,
sessions and tokens stay until a host lock or last-membership removal. A project can restore a membership-only lock;
it cannot undo a host lock. `porelo-people` holds exactly unlocked admitted logins. Purge permanently records the login
in root's `0600` `/etc/porelo-host/people/purged` and refuses later admission.

Allowed signers live in `/etc/porelo-host/signers/<project>.allowed` (root-owned `0644`): each unlocked person has
a plain-key line and a task CA line restricted to namespace `git` and principals `task:*`. Rotation keeps the old key
with `valid-before` for history. Project signing keys remain verification anchors and are never commit signers.
See [person synchronization](../../doc/local-forge.md#keeping-a-projects-persons-in-step) and
[SSH access](../../doc/ssh.md). Device records are refused by the person helper.
