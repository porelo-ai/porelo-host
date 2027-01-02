# The local forge in detail

How the host's private Forgejo works inside: what the collection installs for it, the socket gates, the registry,
project registration, the organization follow, the push judge, the gathered push and the central forge. What a person
does with it is on [The local forge](local-forge.md).

## What the collection installs

- **The host program.** The collection installs `porelo-host` beside `porelo`, from the same signed source at its
  pinned Debian version.
- **Collection scripts.** Only the pre-receive hook, `porelo-host-check`, `porelo-host-measure` and a pool VM's
  `porelo-pool-give-back` remain collection scripts. `build/porelo-vm` belongs to development and is excluded from the
  installed collection.
- **What the native package supplies.** Organization follow, refresh and pin renewal, forge gates and measurement, and
  pool make, address, delete, revert and give-back. Runtime restoration runs through `org follow`.
- **The pre-receive hook** is installed and mounted at `/usr/local/libexec/porelo/pre-receive`, where the follow links
  each repository.
- **The push judge** is the package's `porelo-host judge-push`, run by the judge's socket unit for each push.

### The person sudo rules

- They name exactly `forge issue-token`, `forge lend-token`, `org follow-now`, `task start *`, `task end *`,
  `task show *` and `test-switches --json`, on separate lines.
- `org follow-now` is allowed with no argument at all (`""` in the rule). It lets a person have the host follow its
  organization at once instead of waiting for the timer.
- There is no arrivals rule.
- They reset the environment, disable kept variables and forbid `setenv`.

Host program units set no extra environment variables or environment files.

### What `down` checks

- Down checks central work and people before stopping services. After pausing the follow it checks work and people
  again before removing anything.
- Pool teardown stops the revert, deletes its VMs through the package, and removes keys only after successful
  deletion.
- Its central guard uses `porelo-host project give-back-check`, which enumerates all projects. `project
  check-central` requires explicit project and repository arguments and is not a zero-argument replacement.

## Socket gates

| Socket | Owner and mode | Who uses it |
|---|---|---|
| `/run/user/<forge uid>/porelo-forge/http.sock` | Forgejo's HTTP, mode `0600` in a `0700` directory of the forge account | The gates |
| `/run/porelo-forge/web.sock` | The forge account and `porelo-people`, mode `0660` in a `0755` directory | Browsers, through Porelo's SSH forward |
| `/run/porelo-forge/git.sock` | The forge account and `porelo-people`, mode `0660` in a `0755` directory | Git and API clients with a token |
| `/run/porelo-forge/runner.sock` | The forge account and the runner account's primary group, mode `0660` in the same `0755` directory | The runner |

Forgejo publishes no TCP port, certificate or SSH server. The Git gate also listens on `127.0.0.1:<git_port>` for the
host's own Git.

### The web gate

- Porelo forwards the browser's local web port over SSH to `web.sock`, at `http://<host>.localhost:<web_port>/`.
- The gate takes the login from Unix peer credentials and `porelo-people` membership, removes supplied identity
  headers, and signs the person in without a password when no Authorization header is present.
- It serves the forge's own site alone: a `Host` other than `name:port` or `127.0.0.1:port` from
  `/etc/porelo-host/forge.conf` gets `403`, so a page that points a name of its own at loopback is never signed in.
- For a method other than GET and HEAD, an `Origin` other than `http://` and that `Host`, or a `Sec-Fetch-Site` other
  than `same-origin` or `none`, also gets `403`, so a form or script of another site in the person's browser changes
  nothing. A client with a token sends neither header and passes.
- A `forge.conf` that does not name both refuses every web request.
- Browser credential settings, password reset and user-administration routes, and API token or password mutations are
  refused.

### Routes every gate refuses

Every forge credential is made by the host, by Forgejo's CLI or Forgejo's own socket.

- On all three sockets the gate refuses token routes, OAuth2 grants, account recovery, password changes and every
  runner management route, whatever credential comes with the request.
- Forgejo's OAuth2 provider is off: its built-in applications would otherwise let a signed-in person grant themselves a
  lasting token.
- The runners' own protocol under `/api/actions/` passes on `runner.sock` alone, where the host's runner registers with
  a registration token from Forgejo's CLI.

The gate matches routes on the path's segments as Forgejo's router splits them, an encoded slash staying inside its
segment. Refused with `400` before any match:

- a dot segment or an empty segment, also one behind an encoded slash;
- a bad escape;
- a decoded control character such as `%0a`;
- an encoded slash beside a character a path does not hold raw, such as `^` or `|`; Go then reads the path decoded,
  slash and all.

### Git, LFS and packages on `web.sock`

Forgejo signs a request in by the gate's `X-WEBAUTH-USER` for Git, LFS, packages and the container registry even with
`ENABLE_REVERSE_PROXY_AUTHENTICATION_API=false`. So:

- `web.sock` passes `/v2`, `/api/packages` and Git's and LFS's HTTP routes only with an Authorization header, never
  with the gate's sign-in.
- Package links under `ROOT_URL`, the web port, lead clients there. Without a header the gate answers such a client
  `401` with a Basic challenge, since Maven and pip send their token only once challenged.
- LFS object links carry the batch call's header already.
- A browser, which sends `Sec-Fetch-*` headers, gets `403` instead and is never prompted for a password.
- The container registry's `/v2/token` and Conan's `authenticate` turn a token into a signed 24-hour token Forgejo
  keeps no record of, which a revocation does not end. Every socket refuses them, so no job or person pushes a
  container image or a Conan package to the host's forge.
- Container, npm, NuGet and other clients that send a Bearer token or their own header do not pass `git.sock`, which
  takes Basic or `token` alone.

### `git.sock` and the host's Git port

- Git and API clients use `git.sock` with a token. On the host, Git, which has no Unix-socket transport, uses the same
  gate on `127.0.0.1:<git_port>`, which `porelo-forge-git.socket` also listens on.
- The first unauthenticated Git request receives `401` and `WWW-Authenticate: Basic`, so Git can ask its credential
  helper.
- The gate drops cookies and identity headers and passes Basic or token Authorization to Forgejo.
- Porelo must set remotes to the local `git_port`; Forgejo's clone URLs use its browser `ROOT_URL`.
- Tasks receive neither socket nor a person's token; their host task gate supplies the task's token.

### The runner's socket and the jobs' network

- `runner.sock` applies the same token-only rules as `git.sock`, except for the runner's own protocol under
  `/api/actions/`, which Forgejo authenticates by the runner's tokens.
- The runner account's `forgejo-runner-proxy.container` mounts only `runner.sock` and forwards two loopback listeners,
  on the web and Git ports, to that socket.
- The runner starts after this proxy and is bound to it; its container, registration container and jobs all join
  `container:forgejo-runner-proxy`.
- Registration uses `http://127.0.0.1:<web_port>`.
- Jobs get a read-only `/etc/hosts` owned by root, which maps `<host>.localhost` to `127.0.0.1`, so checkout uses the
  canonical forge URL with its token.
- The package registry is on `localhost` in the same namespace, as Maven's default mirror blocks plain http to any
  other name.
- The Actions cache uses `127.0.0.1` on its existing ports, `4000` and `4001` by default, in this shared namespace.
- Neither forge nor cache ports are published on the host. Jobs receive no forge socket or forge CA trust mounts.

## The local and the central forge

- **The local forge** is the host's private Forgejo: it holds task branches, runs independent builds and supplies
  snapshots through its local registry.
- **The central forge** holds the work the person sends outward and runs the central publication workflows.

These are separate destinations, with separate credentials. The arrangement uses a project whose security class is
`online`. Its project file names each repository's central forge as `central` and no host: the host derives its own
forge for the repositories it carries, as the organization's state names them, tasks push there, and the gathered push
takes their work on to `central`. A project or repository this host does not carry works against `central` directly.
See Porelo's [project file](https://github.com/porelo-ai/porelo/blob/main/doc/project-file.md) for the schema and
[security boundary](https://github.com/porelo-ai/porelo/blob/main/doc/security.md) for what the gate permits when the
task pushes.

## Task branches and the local build

### Task pushes

- An `online` task pushes through its gate to `porelo/<task>` on the local forge immediately. The host lends the Git
  credential; the task holds no credential for that Git destination. A refusal by the local forge fails the task's
  push.
- The task's account, `porelo-<login>`, may push and force-push only `porelo/<task>` of its person's own tasks: an
  amend replaces its own branch, and the host refuses any other ref from that account, the branch of another task or
  person, `main` or a tag.
- **A new task can go on in an ended task's branch.** Its live record then names that one branch, and the task's
  account may push and force-push it, and no branch of the new task's own name, until the new task ends. Every other
  ref stays refused. [The branch a task goes on in](task-certificates.md#the-branch-a-task-goes-on-in) says when the
  host refuses such a start.
- The host sees the account that pushes, not the task. Within one person's tasks, Porelo's task gate holds a task to
  its own branch, or to the one it goes on in.

### The local build

The local build runs on the forge's runner, independently of checks the agent runs inside the task. The repository's
workflow determines its triggers and checks; it must run on task-branch pushes or pull requests before there is a local
build to review.

### The forge and the runner

- The forge is off by default. `forge` in `porelo_host_features` turns on Forgejo, its registry and its runner.
- Forgejo Actions is enabled by the role.
- The forge and runner use separate system accounts and rootless containers, apart from Porelo's account. Their
  resource bounds are in [Up and down](lifecycle.md).

### The VM pool

- Defining `porelo_host_vm_pool` turns it on, with `systems` chosen from `ubuntu` and `fedora`, and `accounts` from 1
  to 8 for each system.
- It requires `forge` and `kvm` in `porelo_host_features`, and gives each run account a VM of its own: `up` stops before it
  installs anything on a pool without that setting. Without that setting, no pool is made; a runner job does not need a
  VM unless its workflow asks for one.
- Jobs receive its description read-only at `/etc/porelo-host/pool/pool.json` and its run key as the Actions secret
  `PORELO_POOL_SSH` of their project's organization, every project's, whenever it was added.
- Every job there is told the file as `PORELO_MACHINES_POOL`, from which `porelo-machines acceptance` takes a pool
  account when no `--pool` is given; on GitHub the variable does not exist, so the same workflow rents a server.
- Giving a VM back powers it off; the host reverts its base snapshot so a run's changes do not reach the next run.

See the [pool role](https://github.com/porelo-ai/porelo-host/blob/main/roles/vm_pool/README.md) for its contract.

### Reading builds

- Porelo reads build verdicts and failed-job logs through the `forgejo` build reader on the host, outside every task,
  and delivers them into the task's `/porelo/files`.
- Where the forge is enabled, `up` installs `porelo-adapter-forgejo`, which provides
  `/usr/libexec/porelo/builds/forgejo`, on a host and on a local installation, and names it as `adapter=` in
  `/etc/porelo-host/forge.conf`. Where the inventory names no `porelo_version`, `up` raises Porelo and the adapter in
  one step, and stops with nothing removed while the channel holds a Porelo the installed adapter does not fit and no
  newer adapter.
- A host also gets the adapter its organization's settings name for the central forge (`settings.forge_adapter`),
  through which it adds its read keys there; an installed Porelo too old to read that name stops `up` first.
- The host keeps no lasting token for it or for the task gates. Each task's gate pushes as `porelo-<login>`, a member
  of the project's `developers` team, with the token the host made for that task at its start.
- That token also reads, and never writes, the packages of every organization `porelo-<login>` is in, so a task can
  resolve its project's snapshots with it. Forgejo's scopes name no organization: only Porelo's task gate can hold a
  task to its own project's.
- The reader uses the person's own forge token, and receives it from the vault for each call, independently of any
  task access to declared services.
- Tasks receive no forge socket; the host passes their branch with the task token outside the container. No
  forge-specific `/etc/hosts` block is installed.

The project's build configuration names `forge: forgejo` and a token credential, with its API transport reaching
`git.sock`; see the [adapter
documentation](https://github.com/porelo-ai/porelo-adapters/blob/main/doc/index.md#forgejo-actions) and Porelo's
[build-reader contract](https://github.com/porelo-ai/porelo/blob/main/doc/build-readers.md).

## The local registry and publication settings

The local registry lets repositories resolve each other's snapshots without first publishing them outward. With
repositories configured, `up` creates a package-only publisher account, supplies its token as an organization Actions
secret and sets the local Actions variables below. The central values are what the central forge's workflows read;
`up` sets the local forge's values only.

| Variable or secret | Local forge, set by `up` | Central forge configuration |
|---|---|---|
| `vars.PORELO_PUBLISH` | `false` | `true` |
| `vars.PORELO_DEPLOY_PROFILE` | `forge-release` | `central-sonatype-release` |
| `vars.MAVEN_SNAPSHOTS_URL` | Forge Maven URL below | [Sonatype snapshots][snapshots] |
| `vars.MAVEN_UPSTREAM_SNAPSHOTS_URL` | [Sonatype snapshots][snapshots], read without a token for the snapshots of repositories the host does not build, under a repository id that no `<server>` names; set when the organization is registered, so one registered before it lacks it | Unset |
| `secrets.PORELO_PACKAGES_READ_TOKEN` | The local publisher's `read:package` token, for resolving from the private registry | A placeholder, as Sonatype's snapshots are read anonymously |
| `secrets.PORELO_PUBLISHER_TOKEN` | The local publisher's package token, for the step that deploys | A placeholder for anonymous Sonatype snapshot reads; central deployment uses its own credentials |
| `vars.JF_URL` | `https://jfrog.invalid`, a placeholder: the variables API takes no empty value, and no real service answers it | The Artifactory instance that `PORELO_PUBLISH` uploads go to |
| `secrets.JF_ACCESS_TOKEN` | `porelo-host-placeholder`, created only when the secret is absent; an existing value is kept | The Artifactory access token for those uploads |

[snapshots]: https://central.sonatype.com/repository/maven-snapshots/

### Addresses

- The default organization is `porelo`. The forge's browser address is `http://<host>.localhost:<web_port>/`.
- In jobs, the Forge Maven URL is `http://localhost:<web_port>/api/packages/<project>/maven`.
- On the laptop, through the forwarded web port, it is `http://127.0.0.1:<web_port>/api/packages/<project>/maven`,
  since the web gate serves only the forge's own name and `127.0.0.1`, and Maven blocks plain HTTP to any other.
- Registry clients in jobs use the shared loopback proxy with token authentication. External HTTPS uses the job image's
  own certificate authorities; no forge CA bundle or JVM trust store is injected.
- The organization and its repositories are private, so a step that fetches again after a checkout without credentials
  fails, where GitHub's public repository needs none.

### What `PORELO_PUBLISH=false` does

- **It still deploys snapshots to the forge's registry** when the workflow's deploy conditions hold.
  `PORELO_DEPLOY_PROFILE` selects that destination. For example, the buildtools workflow deploys on `main` pushes and
  version tags; its deployment job is not switched off by `PORELO_PUBLISH`.
- Registry credentials also allow a workflow to publish a task branch's snapshot, but do not make every task-branch
  push deploy one.
- It skips the outward publication and central-only jobs that workflows guard with that variable, such as Artifactory
  uploads and deleting central workflow runs. In buildtools it also skips rebuilding the machine snapshots used by the
  machine provider.
- It does not disable the local build or every artifact upload.

The same variable names on both forges let workflows select their destinations without editing the workflow between
them.

## Registering a project

Root's organization follow registers projects named in the taken state and removes projects no longer named. On a
forge host it calls `porelo-host project add <project> <admin> --signed-by 'ssh-ed25519 <base64>'` with an unlocked
project admin and that admin's current signing key from the state. The root helper remains available for manual
registration. Follow lends the helper its existing configuration lock through a validated inherited file descriptor, so
registration and removal stay inside the follow's exclusive lock.

### What registration checks

- The project name is 1 to 40 lowercase letters or digits, with hyphens allowed inside.
- The admin's user name must have an unlocked plain root-only record `/etc/porelo-host/people/<admin>.conf` holding at
  least one membership, and an existing forge login, and the [applied
  organization](#the-hosts-state-taken-from-the-organization) must name the project for that admin.
- The signing key is the project's SSH Ed25519 public key, in the form Porelo's `project.yml` uses in `signers`: one
  argument containing `ssh-ed25519 <base64>`, with one space and no comment. Its canonical base64 decodes to the
  51-byte SSH wire format: the `ssh-ed25519` string header and a 32-byte public key. The bytes re-encode to exactly the
  supplied base64.
- Registration pins the supplied key unchanged in `signed_by`; it does not follow a project or import its key.
- An existing record, organization, user or publisher name is refused before registration changes the forge.
- The helper accepts no environment overrides for its paths or authority.

### What registration creates

- The private organization named by the project, with the admin in its `Owners` team.
- The account `porelo-publisher-<project>`. Its `publishers` team writes that organization's packages only, with no
  code access or repository creation.
- Its `write:package` token becomes the organization's Actions secret `PORELO_PUBLISHER_TOKEN`, and a second token,
  `read:package` alone, becomes `PORELO_PACKAGES_READ_TOKEN`.
- Where the host has a VM pool, its run key becomes `PORELO_POOL_SSH`.
- A failure while setting any of them removes the organization and the publisher. The generated password is
  discarded; no credential reaches stdout or a record.

### Records

- `/etc/porelo-host/projects/<project>.conf`, root's with mode `0600`, holds `admin`, `signed_by` and `publisher` as
  `key=value` lines.
- Registration adds `member=<project> project-admin` in fixed order to `/etc/porelo-host/people/<admin>.conf`.
- Both record directories are root's with mode `0700`.

Success prints one compact JSON line, in this field order:
`{"project":"<project>","admin":"<admin>","organization":"<project>","publisher":"porelo-publisher-<project>"}`.

### Removing a project

`porelo-host project remove <project>` first lists every repository and package version, then compares before it
deletes:

- A project has a separate read-only deploy key for each repository taken from the central forge, under root's private
  `/etc/porelo-host/organization/read/projects/<project>/`.
- Removal fetches every central ref with those keys and the organization's pinned SSH host keys, then compares all
  commits reachable from local refs, including task branches and tags.
- A missing read key, mismatched central address, unavailable forge or incomplete comparison prevents removal before
  any deletion.
- Unpushed work keeps the project `held` in `org status`, naming its repositories and commits; the next follow tries
  again. Memberships and member file access are revoked even while the forge is held.
- The comparison pushes nothing and uses no central write token.
- Taking a project off deletes the host's private read keys but not their public deploy keys at the central forge, as
  no central token is at hand then: they are read-only and can no longer be used, and a person with admin rights on the
  central repository removes them by hand. Success's JSON names each one in `left_at_central`, by address and title,
  and the follow writes that to its journal. Putting the project on the same host again replaces that key.
- A repository without a confirmed read key keeps its project from being removed. Root compares single repositories
  with `porelo-host project check-central <project> <repository>...`, which takes a central token on standard input or
  asks for it without showing it.

Once the check passes:

1. Removal deletes the repositories and package versions, then the organization and publisher.
2. It drops `member=<project> …` from every person record in `/etc/porelo-host/people/` and removes the project record.
3. The follow locks each person left with no membership.

Success prints `{"project":"<project>","removed":true}`. Resuming after a failure:

- A private `removing=true` record marks deletion after its preflight, so an interrupted run can finish a publisher or
  local cleanup after the organization is gone.
- The read-key manifest is removed after its keys, so cleanup can resume too.
- Registration attempts cleanup of its own new identities if an API operation fails.
- Deletion spans separate API operations; a failure after deletion starts retains its progress and returns nonzero for
  the next follow to resume.

`down` removes the helper and project records with the forge.

### Refusals and exit codes

Every refusal goes to stderr as `porelo-host-project: <words>`, with no success line on stdout. Its exit code is:

| Code | Meaning |
|---|---|
| `64` | Invalid input, including a malformed signing key or a missing or canceled central-token input |
| `65` | The records or forge refuse, including a taken name, a corrupt project record, an unknown project or unpushed commits |
| `69` | A needed dependency or setting is missing, unavailable or not root's, including a caller who is not root |
| `73` | A directory, record, temporary file or command output cannot be written or removed |

## Keeping a project's persons in step

The person lifecycle runs through `porelo-host org follow`. It requires the exclusive flock on
`/etc/porelo-host/forge.conf`; who is on the host and who is locked changes only in the organization.

### Admission

- The follow takes each person's one current key from the applied organization.
- The account's GECOS field names `umask=0022`, which `pam_umask` reads ahead of `USERGROUPS_ENAB`'s `002`, so the
  person's directories carry no group write; an account admitted before gets it on its next `add`.
- Once admitted, root starts the person's user manager and runs `porelo setup` as the person with nothing on stdin,
  which registers the hooks and starts `porelod` for good, so the tunnel's `porelod.sock` answers before the person's
  first task. A daemon that does not start leaves the admission standing and says so on stderr: `porelo setup` as the
  person starts it.
- Admission joins the group before linger starts the manager.
- Logins match `[a-z][a-z0-9-]{0,31}` and cannot be `porelo` or start with `porelo-`. A purged login is permanently
  refused through root's mode `0600` `/etc/porelo-host/people/purged`, including on a later organization intake.

### A person who joins `porelo-people` later

A person who joins `porelo-people` later, when a project of theirs is first carried, has a user manager started without
it, and so a `porelod` that cannot open the Matrix gate's socket.

- Each follow finds such a manager by its groups and restarts it with `porelod`.
- Unless a container of the person runs, a task's among them; then it says so on stderr and restarts it at the first
  follow after the person's containers have ended.
- A restart that fails is said on stderr too, and the follow goes on.

### Reconciling with the taken state

The follow reconciles each project's persons with the [state it took](#the-hosts-state-taken-from-the-organization):

1. A person record holds ordered `member=` lines, `locked=`, `ssh=` and `expires=`, with an optional `reason=` for
   a host, membership or key lock. Each admitted person's one card key replaces
   `/etc/ssh/authorized_keys/<login>`, with `expiry-time` when the card expires. There are no device names or VPN
   fields. `porelo-people` contains exactly the admitted logins that the host has not locked.
2. A project's lock, revocation, expired card or removal takes the person out of that project's memberships,
   forge teams and signers. Other memberships, the account, sessions and tokens stay.
    - Follow keeps no Matrix room for a project: a plan's chat is on the host's one homeserver behind its gate.
    - An unlocked membership restores that project's access.
    - A host lock, the current key in the host KRL, organization revocation or removal of the last membership locks the
      account, ends sessions and deletes forge tokens. A project cannot undo a host lock.
3. Forgejo reconciliation uses its private socket API. Persons join `Owners` or `developers` by their role; gate and
   legacy agent identities join `developers`. Removal reaches every team in that organization and leaves other
   organizations alone. Even an unchanged commit reconciles access again, so a failed service change is retried at the
   next follow.

### Signers files

- Each project's `/etc/porelo-host/signers/<project>.allowed` and `.certifiers` are root-owned mode `0644`, in a mode
  `0755` directory.
- Porelo derives them from the taken state's signing keys: persons' Git signing keys in `.allowed`, and task
  certificate authorities restricted to `task:<project>:*` in `.certifiers`.
- Porelo bounds replaced keys by their validity periods. Locked or removed persons have no lines in that project.
- A task's certificate names the one principal `task:<project>:<task>`, which the host and Porelo's
  `task check-certificate` both hold it to at its start.

## The host's state taken from the organization

### Fetching and refreshing

- The required organization follow fetches the signed organization from the central forge five minutes after each
  follow ended, times `porelo_host_limits_polling`.
- Its immediate refresh needs empty stdin, and takes the host admin's central token on standard input to add the
  organization's read key after setup or to take the repositories that wait for that token.
- Setup supplies the initial admin pin and organization deploy key; a taken state advances the pin.
- Project files are readable through per-member ACLs, and membership loss locks an account for seven days before
  automatic purge.
- `org renew-pin` takes replacement login/key lines on standard input.

See the porelo role's README for the machine file handover and host summary.

The host's read key on the organization's repository stays at the central forge by itself. Porelo titles it by its
fingerprint, so a host set up anew adds its new key beside the old one, which can still read until the repository's
owner removes it. `porelo host give-up <host>`, run by a person who keeps the host's identity in their vault, removes
the host's own read keys at the central forge, this one and each project's, and then the saved identity. `down` does
not.

### What is applied

- Each project and person entry is checked alone: a bad or duplicated project is named with state `refused` in the
  answer's projects and left out while the rest applies; unusable person cards are named on stderr.
- A revoked key stays revoked; a replacement card under another key can readmit the login.
- When the host card is signed by another key Porelo accepted as the pinned key's successor, the pin moves to the
  person holding that key, a handover.
- `/etc/porelo-host/organization/applied.json` (`0600`) records the commit, the host card, the projects, the persons
  and every revoked login; the persons' keys and revocations feed SSH's keys and the KRL.
- An entry that names a login revoked counts even where its card is unusable for another fault, and its last key stays
  recorded for the KRL.

### The pin and the host admins

- The pin holds the machine's host admins first, then the keys of the organization's Organization Admins when `org
  fetch` names them, so a host admin they replace is replaced at the next follow, with no step of the former admin's.
  The role gets no account and no root here.
- A machine's only admin who withdrew or lost their card can leave its `admins` empty, though Porelo's `org host admin
  remove` keeps the last one. The host refuses that state and keeps the last it took; an Organization Admin ends it by
  adding a new admin.
- When an owner has replaced a host admin's card, no key the host holds signed that change, so every fetch is refused.
  The way out is on the machine: root gives the host admins' keys, one `login key` line each, on standard input of the
  required root-only pin renewal, which replaces the pin and the keys in the state taken, and answers as `org status`.
- A host's own record refuses a rolled-back tip as well; to start over after a real rollback, root empties the state
  directory of the unit `porelo-host-org-fetch`.

### `org status`

`porelo-host org status`, root's alone and read-only, answers the interface over root's SSH without it reading root's
files:

    {"host":"<host>","refused":"<words>"|null,"commit":"<commit>"|null,"pinned":"SHA256:..."|null,"persons":[...]}

- `refused` is what the last fetch refused, for the host admin to judge: the host keeps the state it took and does not
  read this as being taken out of the organization, since a removal looks the same as a commit nobody allowed.
- Each person, sorted by login, has `login`, `state`, `host_admin` (the organization names them a host admin) and
  `projects` (`project`, `role`).
- The state is `active`, `locked`, `pending` (a lock or purge to retry), `purged`, or `named` for a login the applied
  organization names that the host has not admitted; only `active` is an admission.
- It reads under the host's shared lock, so it never sees a lock, removal or follow half done.

What it says about each project's repositories is in [Repository rows in `org status`](#repository-rows-in-org-status).

## Each push judged when it arrives

The first accepted push of a commit to the host's forge is its arrival, and there it is judged.

### The hook

- Each repository of a project's organization links `hooks/pre-receive.d/porelo` to the hook mounted read-only into
  Forgejo's container, which runs it after Forgejo's own pre-receive hook.
- Forgejo 17 keeps its hooks in one directory its git's `core.hooksPath` names (`/var/lib/gitea/home/hooks`), whose
  `pre-receive` runs Forgejo's check and then each repository's `hooks/pre-receive.d`.
- The hook sends the push's lines, the repository and its quarantine to `/run/porelo-verify/verify.sock` in the
  container, whose directory is the host's `/run/porelo-host/verify` mounted read-only, and shows the answer to the
  pusher. No answer, or any answer but 200, refuses the push.
- A push that only deletes refs brings no commit and passes unjudged.

### The judge

- Behind the socket, which only the forge account may connect to, `porelo-host judge-push` answers only that account's
  peer.
- It maps the paths into the forge volume, and refuses one outside the pushed repository, of an organization no
  project registered or through a link on the way.
- It runs `porelo commit verify --json` in a throwaway unit as the forge account, with no network and no home but that
  repository read-only.
- Porelo gets the project's keys, each with its validity period (`--signers`), their `cert-authority` lines for the
  project's own tasks (`--certifiers`) and the KRL. A push whose commits carry their certificates is judged with
  these alone.
- Only a commit signed with a task's key alone, without its certificate, needs the certificate the host recorded for
  it. The check first runs with none; where it refuses a commit for the lack of one, it runs a second time, within the
  same time limit, with only the certificates the host recorded for the project, valid now, of the keys that refusal
  named (`--certificates`), never each valid one of the project, so the number of the project's certificates does not
  stop a push.
- Pushes are judged side by side, each with its own staging directory; a follow waits for them and they for it.
- Every new commit, merges too, must be signed so that it holds now: by a person's key, by a task certificate valid
  now, or by a task key whose recorded certificate holds now.
- Porelo's 65 refuses the push with its lines; any other failure refuses it too.

### The arrivals record

- Each accepted commit's verdict, with the arrival time Porelo read and the signer's fingerprint, is appended to root's
  `/var/lib/porelo-host/arrivals/<project>/<repository>.jsonl`.
- The follow must publish a file with a read ACL for the project's members; no privileged arrivals command is granted.
- A verdict records what Porelo accepted when the push arrived, not that the forge kept it: a push the forge refuses
  after both hooks leaves its verdict there, and the same commit pushed again is judged again.
- Removing the project takes its arrivals along, so a project brought again under the name starts its record anew.
- A person reads the record under the same shared lock the pushes take, never while a follow, a lock or a removal is
  half done.

### Arming a repository

A repository's migration is not an arrival. The follow arms each repository:

1. It links the hook first.
2. It records the history the repository holds as `migrated`, not judged here. Of a repository taken with its read key
   that is only what came from the central forge.
3. Last it writes an `armed` line.

A commit pushed between the link and the listing is judged and kept once. Only later pushes are arrivals. A repository
made on the forge another way is armed by the next follow, and is not judged before; one whose history was not recorded
is listed again at each follow until it is.

The arming stops, recording nothing, when:

- the hook link names anything but the mounted hook;
- the mounted hook is not executable;
- a link stands for the repository's hooks;
- Forgejo's shared `pre-receive` is missing or runs no repository's hooks;
- a repository names a `core.hooksPath` of its own.

## The person's two decisions

### Merging into local `main`

First, the person accepts the work by merging `porelo/<task>` into local `main`.

- The pull request's author is the task's own account `porelo-<login>`: Porelo opens it with the token the task's start
  made, since Forgejo counts no approval by a pull request's own author.
- The person reads the pull request and its local build and merges it in Forgejo.
- On every configured repository, local `main` is protected: direct pushes are disabled, and only members of `Owners`
  or `developers` can merge the pull request. Administrator merge overrides are disabled.
- A project that names no `review` gets `optional`: no approval is required, and the person's merge is the approval.
  Under `review: "required"` one approval by another member of `Owners` or `developers` is required; the person
  approves the task's pull request, since its author is the task's account.
- The pull request reaches `main` by fast-forward only, so its own commits arrive unchanged and the forge adds no
  commit of its own.
- Status checks are not required; the person reads the build before merging.
- Repeating `up` keeps a matching protection rule and corrects different settings.

### Steps not built yet

The blue arrows in the [picture](local-forge.md) place forge observation on the host. Build reading works; the
additional review and lifecycle steps are not built:

- Start a reviewer after a green build: not built yet.
- Run a task in the reviewer role: not built yet.
- Read pull-request comments, send replies and wake the developer task: not built yet.
- End the task after the person merges its pull request: not built yet.

### The gathered push

Second, the person sends accepted local `main` to the central forge. This is a separate decision about sending the
merged work outward. It is Porelo's own command, run in the person's account on the host:

    porelo host push <project> [<repository>...]

The window does the same with *Bring it to central…* in the project's menu. Every detail stands with the command in
[Porelo's commands](https://github.com/porelo-ai/porelo/blob/main/doc/commands-details.md#host-push).

- **Which repositories.** Without repository names it pushes every repository `porelo-host/push/<project>.conf` in the
  config folder names, in the config's order; with names, those, refusing an unknown or duplicate name before any
  token is read.
- **The config.** It is a plain file of the person's, not a link, mode `0600`, in a `0700` directory of theirs, written
  by the host's follow, as that person, from the project's repositories on the forge and their confirmed addresses at
  the central forge. Anything else is refused naming what was found.
- **The local token.** It reads local `main` with the person's own local forge token from `sudo -n
  /usr/sbin/porelo-host forge issue-token`, which refuses a locked person or one no project holds.
- **The central token.** It is the person's own token for pushing at the central forge, read from their vault on the
  host. The command never asks for it: where the vault holds none, it names the `porelo credentials declare` command
  that stores it.
- **The push.** Before the first push, every chosen repository's central address is asked whether the token may write.
  Then it pushes local `main` to each with a plain `git push` without force, the next only once the one before was
  taken.
- **Trust.** The config's `central-ca` names the authority the central forge is trusted by
  (`porelo_host_forge_central_ca`, the system's CA bundle by default). The local forge uses no TLS or CA. `up` retains
  `/etc/porelo-host/forge/central-ca.conf` (`0644`) for the packaged central check; `down` removes it.

### Local Git and API access

- Every API request goes through `/run/porelo-forge/git.sock` to `http://localhost/api/v1/`, with the token header on a
  pipe.
- Git has no HTTP Unix-socket transport, so local Git reaches the forge on `127.0.0.1:<git_port>`, a second listener of
  `porelo-forge-git.socket` behind the same token-only gate: a request without a token gets `401` and nothing reaches
  Forgejo, which itself never listens on TCP.
- Every process on the host reaches that port, so the token is the bound; a rootless container with pasta's defaults
  does not reach the host's loopback, and runner jobs see the runner proxy's own loopback.
- Git receives the local token as a header in its environment, never a URL or argument.
- Central Git transfers still use HTTPS and the configured central CA.

### When central `main` moved on

When central `main` holds commits local `main` lacks, the push is refused and nothing is lost on either forge.

1. The command counts those commits, names the newest 20 and brings central `main` to the local forge as the branch
   `central/main`.
2. A task joins them on a branch of its own: it starts from `central/main` and merges local `main` into it with a
   commit worded by the shared rule on commit messages.
3. That branch receives a local build and the person's merge decision, and local `main` reaches it by fast-forward,
   before the person runs the push again.

The repositories named after a refused one are not pushed, and the command says which. Starting that merge task
automatically is not built.

## Credentials belong to their destination

- The collection makes no forge account or token for an agent: a task pushes with its own task token as its person's
  forge user, `porelo-<login>` (see [task certificates](task-certificates.md)).
- Each admitted person's web login is their own account name. In a project they own or join they belong to its
  `Owners` or `developers` team. Their browser reaches the forge through the [web gate](#the-web-gate), which derives
  their login from the host account. There is no forge certificate exchange or password-setting helper.
- The registry publisher is a separate account. Its package token stays with Forgejo and runner jobs as
  `PORELO_PUBLISHER_TOKEN`; it is not handed to tasks.
- The host build reader's credential and a task's declared service credentials have their own routes, described in
  [Porelo's credential documentation](https://github.com/porelo-ai/porelo/blob/main/doc/credentials.md).
- The host itself keeps no token for the central forge. A person's own one lies in their vault, encrypted.

### Measuring against central

`porelo-host project measure-central <project>`, run by root with no central token, publishes how each repository's
approved `main` stands against the central forge, as one JSON object with `project`, `read_at` and `repositories`.

| `state` | Meaning |
|---|---|
| `ahead` | With `commits` |
| `up-to-date` | Up to date |
| `moved-on` | The central forge moved on or the two went apart, so a push would be refused |
| `cannot-say` | With `why`: `no-read-key`, `unreachable`, `no-central-main`, `not-on-host` or `local` |

- No repositories at all means the host could not say.
- The follow reads it with the repository's read key by `git ls-remote`, clones nothing, and writes
  `/etc/porelo-host/organization/central/<project>.json` with a read ACL for each unlocked member.
- A member reads that file directly; its timestamp says when it was measured.
- The push itself still decides.

### The central token

- The gathered push reads the person's central token from their own vault on the host. Git receives it only as a header
  in its environment, never on a command line, and the command's output names no token.
- The host takes a repository with the read key it carries for it, in any follow and without a token. It needs the token
  only for a repository it carries no key for, or whose key the central forge refuses. That token arrives only on
  `org refresh` standard input. A project stands as `waiting-for-token` until the host holds every repository.
- Refresh with a token first adds the host's organization key where the host has added none yet. On a host that
  already follows, one with an imported identity among them, it first fetches the organization with the host's own
  key, and only where that fetch cannot reach the organization does it add the key again with the token.
- Where that fetch works, the key is left alone, and the token is taken only while something waits for one - a project,
  a repository or a take-off held on the host - or before any follow has recorded anything, on a host with a forge of
  its own as on one without. Otherwise refresh changes nothing and exits 65 with "nothing on this host waits for a
  token; org refresh requires empty standard input".
- A host with an imported identity that holds at least one repository follows without a token.
- A project or repository signed since the last pass is seen only after the next one, so `org follow` runs first.

### Migrating a repository

- A repository whose read key the host carries is fetched from the central forge with that key alone, all its branches
  and tags, and pushed to the host's forge. That starts no workflow run, and the central forge's API is not asked. One
  that does not fit into a follow's time is tried again by the next follow.
- For any other, refresh passes the token once to the root project helper on a pipe; the helper adds a read-only deploy
  key to the central repository and migrates the repository the organization state names through Forgejo's private
  socket API, with the token in the request body alone.
- The central forge is reached through the adapter the organization's settings name (`settings.forge_adapter`), which
  `up` installs; where they name none, `up` says so in a note and the host adds no read key.
- With a token, HTTPS and git SSH project addresses are normalized to the central forge's HTTPS clone address. A
  repository taken with its read key is fetched over SSH, at the recorded address and port.
- The central forge must match the organization's adapter settings, which this helper reads as an indented
  `repository:` setting, optionally single- or double-quoted; other spellings are refused before sending the token.
- An existing matching migration and deploy key are kept on retry.
- A refusal stands as the project's `why` in `org status` until a later try ends, in the helper's last line and with
  its exit code, and reaches the journal; its other output never does.
- The follow then writes members' push configs for the repositories with a confirmed address at the central forge. It
  leaves out any other and names it.

### Deploy keys at the central forge

- The key's title is `porelo host <host> project <project>`.
- A read-only key of exactly that title with another public half was this host's before, and the token that adds the
  new key deletes it; one with write access is refused and kept.
- A key of another host stays, since that host may still hold the project for unpushed work and compare with it, and so
  does one titled `porelo-host-<project>`, as earlier versions made it, which names no host. The repository's owner
  removes those.
- Removing a project deletes its local private read keys; the recorded address retains an explicit SSH port for the
  removal comparison.
- The repository name `repositories.json` is reserved for the read-key manifest.
- The public keys registered at the central forge stay until somebody who may administer the repositories removes them:
  `porelo host give-up <host>` does it for a whole host given up for good.

### Reading the project's signed file

At each follow the host also reads the project's signed file:

1. The helper asks for the project's own central `main` with its read key.
2. It makes a bare copy that only the forge's account can read if that commit or the signers changed.
3. An isolated `porelo project verify` with no network answers from that copy.

### Which repositories are taken

- The file's `repositories.<name>.central` names what else is taken: with the token at hand, all of them in the same
  follow, each with its own read key.
- One named later waits for a token and says so, unless the host carries its read key; one refused is named in `why`,
  and the rest go on; one taken out of the file stays with its work.
- Where the host's card in the organization's state names some of the file's repositories (`repositories: [...]` on its
  project; absent, null or empty carries all), only those are taken; the project's own repository is taken in any
  case, as its file lives there.
- A name the file does not list stands in the project's `why`.
- The forge names each after its central repository.

### Taking a repository off

One taken before and named no longer is taken off by `porelo-host project take-off <project>`, which reads
`{"repository", "token"}` on standard input.

- Work on the host's copy that its central repository has not keeps it there, as `held`, and each follow tries again.
- Its deploy key at the central forge goes first, deleted with the token at hand, which reaches the organization's
  forge alone, and believed by its absence after, or else named in `left_at_central` and the journal for its owner to
  remove.
- Then the host's copy, its read key and its arrivals go.
- What fails on the way leaves the copy held for the next follow.
- The members' push configurations leave it in the same follow.
- The project's own repository is never taken off, however a row spells its address.

### The review rule on `main`

- Each `main` takes the review that `porelo project verify` answers for it: `optional`, also for a project file that
  names no review, lets the author merge their own with no approval; `required`, set by
  `repositories.<name>.review` or `project.review`, needs one approval by another member of `Owners` or `developers`,
  which a push dismisses.
- Either way nobody pushes straight to `main`, and only owners and developers merge.
- A rule changed by hand is set back at the next follow; a file that cannot be read keeps the last values.
- A line `main's review is ...` reaches the output of the run that changed the rule, the journal for a timer's follow,
  and no other run.

### Repository rows in `org status`

`org status` names, under each project's `repositories`, every row of the signed file last read, with `repository`,
`state` and `why`. The list is empty until a file was read.

| `state` | Meaning |
|---|---|
| `taken` | Taken; also carries `central`, how its `main` on the host's forge stood against central at the last follow |
| `waiting` | With what stands in its way |
| `no-central` | A row this host can give no copy and no task until the file names an address, a choice of the file that gives the project no `why` |
| `not-carried` | A row the host's card leaves to another host, which gives none either |
| `held` | A row named no longer whose work has not reached its central repository |

- `central` has the measuring answer's shape: `ahead` with `commits`, `up-to-date`, `moved-on`, or `cannot-say` with
  `why`. No answer, or one that does not read, is `cannot-say` with `unreachable`, never at central.
- The project's `why` says like reasons of its waiting rows once, as `<names>: <reason>`, the names comma separated.

### Bringing central's `main` in

- `porelo host pull <project> [<repository>...]` brings central `main` to the local forge as `central/main`, in the
  person's own account with the token from their vault. It writes only where central holds commits local `main` lacks,
  and never changes local `main`, which takes them by a pull request.
- The project's own repository is the exception, as tasks read `project.yml` there: once Porelo's `project verify` has
  accepted central's file, the follow brings local `main` forward to it, past the branch rule and the push judge, as
  `main` stays closed to every push.
- It goes to the commit Porelo judges the file by: the newer of the file's last change and the last commit that signs
  it anew (`Porelo-Signs-Anew: project.yml`) on `main`'s first-parent line.

### The project's own repository

**A project that lists repositories** works only in those, so nothing on the host runs what its own repository holds.

- There `project.yml` changes only at the central forge, signed, by Porelo or by hand: that repository's `main` takes
  no merge on the host, and the follow brings it up to central's commit, whatever else that commit changes.
- Other branches can still be pushed there, and lead nowhere.
- The exceptions run what the repository holds, so there `main` goes by the signed change as below: a workflow under
  `.forgejo`, `.gitea` or `.github`, which the forge would start, and a file naming an `image.snippet_file`, from which
  a task's image is built. So is a row whose central address names that repository, whatever the file calls the row.

**A project that lists none** works in its own repository, which keeps its merges.

- There `main` moves only to the newest change of `project.yml`, and only if nothing else differs, so a central writer
  brings no other work past the judge.
- So if a project stops listing repositories, what its `main` took meanwhile stands, under its admin's signed change.

If it cannot move, as local `main` holds commits central lacks or other files differ, it stays, and `org status`'s
`why` says a task here reads an older project file, until a gathered push or a person's pull request joins them.

### What a task here reads

- A repository's address on the host is `http://127.0.0.1:<git_port>/<project>/<name>.git`, with `git_port` from the
  host card and `<name>` the repository's name at the central forge, which the project file's `central` names. The host
  derives the address, and no project file holds it.
- Beside it the host's file for the project names the Builds a task here reads: `builds`, `{"adapter": "forgejo",
  "address": "http://127.0.0.1:<git_port>/", "api": "http://127.0.0.1:<git_port>/api/v1", "logs": "failure"}`; the
  person's token at that address is found by need, the credential `host-<forge>-person` in Porelo-Vault. A guarded
  project's `project.yml` names nothing of the host.
- Without `fetch_from` there is no `builds`, and a forge.conf whose `name` does not read leaves it out with a line
  saying so.

### Tokens for the person's tools

- After admission and with Porelo-Vault open, the person or their tool needs the packaged client integration before
  reading the forge over git.
- Root's token endpoint is `sudo -n /usr/sbin/porelo-host forge issue-token`; a command's independent lend uses
  `sudo -n /usr/sbin/porelo-host forge lend-token`, preserving concurrent lends. Tokens leave on stdout alone.
- The collection installs no vault token wrapper or shared shell helper.

## If the host is lost

- Work that exists only on the host is lost with it: task branches, accepted local `main` commits not sent centrally,
  local build records and local registry snapshots. A green local build or a local merge does not put that work on the
  central forge.
- `down` removes the forge's volumes and credentials and the pool's VMs, snapshots and keys.
- It refuses while a person still holds a membership, and a person's tasks stop when the follow purges them; their
  containers and workspaces stay on the host.
- None of these teardown roles exports the local forge, its registry or task workspaces anywhere. Preserve local-only
  work before teardown.
