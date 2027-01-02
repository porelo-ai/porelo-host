# Testing the collection

The collection's roles are tested on a VM made for the run, never in a container and never on a machine another run
uses: a role installs packages, KVM and system services, and only a fresh machine shows what it did.

## The unit tests

Tests are sorted by what they check, and each folder has its own command:

| Folder | Checks | Run |
| --- | --- | --- |
| `tests/unit` | the shipped roles, playbooks and plugins | `build/tools.sh python3 -m pytest -q -n auto tests/unit` |
| `build/tests` | the Build's own tools: `check-snapshot.py`, `tools.sh`, `molecule.sh`, `stage-packages.sh`, `fetch-host-deb.sh`, `measure-tables.py` and the Molecule scenario's static guards | `build/tools.sh python3 -m pytest -q build/tests --ignore=build/tests/rehearsal` |
| `build/tests/rehearsal` | the rehearsal tools `rehearse-move.sh`, `move-check.sh` and `rehearse-steps` | `build/tools.sh python3 -m pytest -q build/tests/rehearsal` |

The first two are the Build's steps. The rehearsal tests are not: run them by hand before changing one of those tools.
`build/tests` is also checked by `black --check -l 120`.

## The Molecule scenario

    PORELO_HOST_MOLECULE_POOL=off build/molecule.sh default

runs the Molecule scenario `extensions/molecule/default` against such a VM, through libvirt on the machine it is
started on (`qemu:///system`, pool `images`, network `default`).

### What the machine needs

- libvirt, `qemu-img`, `virt-install`, `xorriso`, ssh and podman;
- Molecule itself runs from the image `build/tools-image` pins, so nothing of it is installed;
- `dpkg-deb` on the development machine, to inspect the local packages.

### The packages it installs

| Variable | Holds |
| --- | --- |
| `PORELO_HOST_PACKAGES` | the absolute directory holding Porelo's local Debian packages |
| `PORELO_HOST_DEB` | the path to the selected local `porelo-host` Debian package; required |

- A missing or unreadable `PORELO_HOST_DEB` stops before a VM is made.
- Identical duplicate artifacts are accepted once; different artifacts with the same package identity are refused.
- Both program pins come from Debian metadata, independently of the collection version.
- The staged package manifest selects a separate root-owned directory on the VM, and up installs from there.
- A local run takes the package from `PORELO_HOST_DEB`, a hand-over or `build/fetch-host-deb.sh`; GitHub's runner
  fetches the newest one not below the role's floor.

### The default and the pool scenario

The default scenario, without pool acceptance:

    PORELO_HOST_MOLECULE_POOL=off build/molecule.sh default

The pool scenario also needs `PORELO_HOST_MACHINES`, the checked runtime JAR directory, and
`PORELO_HOST_MACHINES_SHA256`, its independently supplied `SHA256SUMS` digest:

    PORELO_HOST_MOLECULE_POOL=on build/molecule.sh default

With the pool on, the scenario `local` has the package's root entry install the VM pool and take it alone out again,
while the forge and KVM stay; it runs no pool acceptance, so it needs no JARs:

    PORELO_HOST_MOLECULE_POOL=on build/molecule.sh local

- The pool run needs KVM and the forge enabled.
- Package version and legacy-program absence verification are active.
- Organization follow and pool/gate acceptance use the package.
- The organization CLI fixture temporarily diverts the installed CLI at its checked system path, then restores it
  even if the follow act fails.
- Manual purge and desktop interaction checks remain skipped because the package supplies no corresponding commands.

### Options

| Variable | Effect |
| --- | --- |
| `PORELO_HOST_MOLECULE_KEEP=on` | keeps the VM and its files when the run fails, so the failing scenario can be run again on it; a later run refuses until that VM is deleted |
| `PORELO_HOST_MOLECULE_KVM=off` | runs the scenario as a host that asks for no KVM, on a VM whose CPU has `vmx` and `svm` disabled; needs `PORELO_HOST_MOLECULE_POOL=off` |
| `PORELO_HOST_MOLECULE_TRANSPORT` | names a transport executable inside the checkout, as the run sees it, to install in place of the published one |
| `PORELO_HOST_MOLECULE_MEMORY` | the VM's memory in MiB, 7680 by default |
| `PORELO_HOST_IMAGES` | an absolute directory of the forge's pinned images as OCI archives; unset, every image is pulled |

`PORELO_HOST_IMAGES` holds only archives named `<digest>.tar` by the image's sha256 digest, nothing else. The run
copies them into the VM, and `up` loads each one through the base role's `base_image_archives` instead of pulling it
from its registry.

### What a run makes and leaves

- **It makes** one domain and two volumes, its disk and its cloud-init seed, all named `porelo-host-molecule-<run>`.
- **It deletes them** at its end, after a failure and on an interrupt too, and believes that only once libvirt lists
  none of them; otherwise it names what it left and exits 1.
- **It refuses to start** while anything of that name is still there.
- **It keeps a cache**, named by its digest: the Ubuntu 26.04 cloud image in the build's cache folder in the
  developer's home, and its base volume `porelo-host-base-<digest>.qcow2` in the pool.

### The VM

- Ubuntu 26.04 from the cloud image `build/test-image` pins by URL and SHA-256;
- 4 vCPUs and 7.5 GiB (`PORELO_HOST_MOLECULE_MEMORY`);
- the host's CPU passed through so KVM runs inside it, as on a rented host;
- an ssh host key made for the run, the only one accepted.

### What the scenario does

It does what `host up` does on a host: Ubuntu's own `ansible-core`, the collection installed from its tarball, and
`porelo.host.up` run on the machine itself with `-c local`.

- Local packages arrive before the first up.
- The run's machine file is uploaded into the host's setup directory as the interface does; no removed stop wrapper
  is invoked.
- A second converge must change nothing. Once the first `up` is through, apt keeps every installed package at its version
  for the rest of the run, so one published meanwhile changes nothing either.
- A red run names its cause: each step a repeated `up` changed, and, when an act on the host's people fails, what those
  people's accounts and the follow logged since it began, without a line that holds a token.
- `verify` reads on the machine what `up` promises.

### In the Build

The same script runs on GitHub's runner, on `main` and on the project's own pull requests, the runner adding libvirt
by pinned versions first. Its two legs, with KVM and without, start beside the `build` job with the linters, the unit
tests and the tarball rather than after it: they take nothing from that job, so the run ends with the slower leg
instead of both in a row. A red `build` job still fails the run; the legs run on regardless.

Beside them a job on GitHub's ARM runner plays `build/processor.yml`: the roles bring in and start what is pinned for
each processor, the telemetry's five images and the JDK of the forge's jobs. The runner stands for the host there and
takes Ubuntu's own `ansible-core`, since the tools image is for x86-64 alone. It sets up no whole host.

### The pinned images in the Build

The images come from a cache, from their registry or from Artifactory, so the `molecule` job stays green while
codeberg.org, code.forgejo.org or docker.io does not answer.

1. A step reads the pinned references a leg needs: the forge's three and the telemetry's five from the roles'
   `vars/main.yml`, or for the local installation the one of a developer's telemetry.
2. The shared `porelo-fetch/image` action restores `$RUNNER_TEMP/images` from `actions/cache`, keyed by their digests.
3. An image the cache lacks is fetched as an OCI archive whose index keeps the pinned digest, from its registry
   first and then from Artifactory's `porelo-images`, each by the one rule of the shared scripts, and the cache is
   saved right after, before the scenario runs.
4. Each archive is checked against its digest before Molecule gets it as `PORELO_HOST_IMAGES`.

Only the newest pins stay cached. A new pin makes a new key, so an old key is never restored again. GitHub removes a
cache entry that no run used for 7 days, so an old digest's entry ages out by itself. No step deletes entries.

### Every other fetch

Each download of the Build, the release and the scripts goes through the shared scripts in
`.github/actions/porelo-fetch`, and `downloads.yml` names every outside host with how it is fetched: the Ubuntu
packages from the shared mirror lists and their cache, the cloud images and the package key by their pinned digests
with Artifactory's `porelo-files` second, and the tools image as an archive loaded by `build/tools.sh`. Maven's
registries have no second source: GitHub's cache holds what a build resolved, and a cold cache while one is down is a
red Build. `porelo-release check-fetches` refuses a bare `curl` or `apt-get` in the Build's files.

The second copies serve this project's builds, tests and releases alone. A role fetches each file from its own address
by its digest; a Molecule run puts the runner's JDK and the pool's images where the roles look before `up`,
and the ARM job its JDK.

### How long it takes

Measured on this project's workstation (16 threads, AMD):

- about a minute from start to clean-up with the image cached;
- 52 s for a run whose `up` has no role yet, of which the VM takes about 15 s to answer ssh;
- the first run on a machine also downloads the image, 825 MB, about 70 s at the measured 12 MB/s.

## Rehearsing a move

An agent's move can be rehearsed before a host is rented, on a VM made the same way on the development machine:

    build/rehearse-move.sh start [--machine-file <file> | --bare] [--cpus <n>] [--memory <GiB>] [--disk <GiB>]
    build/rehearse-move.sh ssh [<command>...]
    build/rehearse-move.sh down
    build/rehearse-move.sh rented <address> --key <file> [--login <user>] [--machine-file <file>] [--order-time <UTC>]
        [--zone <name>] [--pool ubuntu,fedora [--pool-accounts <n>]] [--jobs <n>] [--org <program> --org-key <public key file> --person <login> --person-agent <socket>
        --central-token <program> --project <name> [--repository <name>] [--retire-host <host>]
        [--provider-keys <directory>]]

### `rented`: a move on a rented server

`rented` runs a move on a server the operator rented: it claims the server, checks it, runs `up` and, on every exit,
the host's `down`. It writes one line per step to a report directory outside the checkout, one per run.

**Packages.** With `PORELO_HOST_DEB` set, `up` installs the staged packages. Without it, `up` installs the newest
`porelo` and `porelo-host` the signed snapshots channel's index names, which `up`'s lines say, and it stops if the
index cannot be read or names none.

**Pool and jobs.**

| Option | Sets | Inventory variable |
| --- | --- | --- |
| `--pool` | the systems of a VM pool, ubuntu and fedora at most once each | `porelo_host_vm_pool` |
| `--pool-accounts` | 1 to 8 accounts per pool system, unset 1 | `porelo_host_vm_pool` |
| `--jobs` | the forge's job capacity, 1 to 16 | `forge_runner_capacity` |

With them the check is asked for KVM and the pool, so a server that cannot hold them is refused before `up`. Without
them the host has no pool and the forge its own job count.

### The phase 2 steps

Without the phase 2 options `rented` stops after `up`. With them it also:

- **Root's keys.** Adds the organization operator's public key (`--org-key`, one ssh-ed25519 key; its comment is
  dropped) to root's keys in `/etc/ssh/authorized_keys/root`, the file `up` made, unless root takes it already:
  `org host refresh` logs in as root, and a follow later writes the host admins' keys there.
- **The organization.** Puts the host into the test organization as `rented`, through `<program> org host ...` run
  here (a wrapper that runs `porelo` as the test identity, whose `--version` the report keeps in
  `org-client.version`): it takes `--retire-host` off first, then adds `rented` with the person as its admin, files
  its card (the address, ssh port 22, the host key pinned at the first connection, and the forge as the services
  `forge=3000:browser` and `forge-git=3001:git`), and carries the project.
- **The follow.** Has `org host refresh` hand the organization's token to the host, and waits for the follow to admit
  the person to the project, read from `porelo-host org status --json`. Then it keeps what the
  person's own client answers to `porelo project show --refresh --json` in the report, since their Porelo on the host is
  in no organization.
- **The repository** (`repository`). Without `--repository` the run takes the first repository that answer names, since
  Porelo refuses a task in the project's own repository while the project names others; a project that names no other
  gives its own.
- **The person's vault.** Logs in as the person through their agent alone (`--person-agent`, no key files), gives
  the stop a new vault on standard input from a passphrase made for the run, mints the person's forge token, and
  declares the central token that `--central-token` prints as the person's credential `central-forge`, a token for
  github.com at the adapter the organization's settings on the host name (`settings.forge_adapter`), which the host's
  push finds by need; settings without it fail the step. Neither secret is on a command line or in the report.
- **The host program** (`host-program`). Checks as root that the host runs the packaged `porelo-host` and that no
  old host program is installed, nor named by a unit or a sudo rule.
- **The story tests**, described below.
- **The steps others build**, each one executable under `build/rehearse-steps/`, in the order `tasks`, `busy-room`,
  `judge`, `window`. A step not on the branch is `SKIP <name> not built yet`, and `busy-room` and `judge`, which use
  the tasks `tasks` starts, are skipped when `tasks` is.
- **Central.** Pulls and pushes the project with central, and keeps `porelo host central-state --json` in the report.
- **A refused token** (`refused-token`). Has the person push by the project file's name, by the central name and by
  an unknown name (64), then with a wrong central token in the vault, which must end in
  `refused authentication (HTTP 401)`, and puts the real token back.
- **Leaving** (`org-follow`). Before `down`, takes the project off `rented` and has the host follow that as root
  while the organization still lists it, so the persons' project memberships are gone, since `down` refuses a host
  where any are left; then takes `rented` out of the organization, and names it if that fails.
- **The read keys** (`read-keys`). Takes this run's read keys off the organization's repository and every repository of
  the project, by their addresses at central, and lists them again. It knows them from every answer `project show` gave
  in the run, so a run that ended before push-pull leaves none, nor does a resumed one; without an answer the step
  fails and says that keys may be left.

### The story tests

The story tests play each story once as a person would, each one executable `build/rehearse-steps/story-*`, by the
same contract as a step. A story's last line goes to `<report>/stories` with its exit and to the steps as
`STORY <name> <line>`, and never ends the rehearsal. The line is one of:

- `<story> passed`;
- `<story> waiting on <issue>, ...` (77);
- `<story> failed at <step>: ...`.

| Story | Plays |
| --- | --- |
| `story-st31` | a key pasted at `vault put`'s prompt through a terminal, and a provider Pi does not know |
| `story-st41` | a sample Maven checkout drafted by `project init`, read again once its parent is in the local repository |
| `story-st320` | fresh checkouts of porelo-buildtools, porelo-planner and porelo from `PORELO_STORY_FORGE`, default `https://github.com/porelo-ai`, read for where the work tools and the native-image checks live |
| `story-st326` | the packages of porelo-agy, porelo-codex, porelo-message-matrix, the window and porelo downloaded from the host's own repository and unpacked, each THIRD-PARTY-NOTICES held to the package's bill, and the IntelliJ plugin's zip from `PORELO_STORY_PLUGINS`, default the snapshots channel's `latest/updatePlugins.xml` |
| `story-st40` | only on a host with the forge and a machine pool: porelo's and the four agent adapters' workflows read for a provider named and a leg that asks for no kind, their newest legs on main on the host's forge, in the organization `PORELO_STORY_FORGE_ORG` or the project's, and on GitHub through its public API |

### Holding the host

With `PORELO_REHEARSAL_HOLD_FILE` set:

- **After push-pull** the run makes that file and keeps the host up until it is removed, so another run on the same
  host goes on first; the hard stop still ends the hold and runs `down`.
- **After a failed step** from `up` on, it also holds the host (`HOLD failure`), so it is fixed on the same server.
  Removing the file runs `down`. The hard stop ends a failure hold as any other.
- **Resuming.** Writing `<hold file>.resume` instead makes the run start this checkout's script again (`RESUME`),
  which reruns `up` and then the failed step and the steps after it (the project step too when a later one failed,
  since the rerun `up` is followed again), and holds again on a new failure.
- **The resume file** is a plain file of the run's own account. It is empty or names new packages: one
  `PORELO_HOST_DEB=<absolute path>` line and, beside it only, one `PORELO_HOST_PACKAGES=<absolute path>` line. Any
  other line, or a script that is not executable, is refused with `FAIL resume`, the host staying held.

### The contract of a step

A step under `build/rehearse-steps/<name>` runs once, in its own process, with standard input at `/dev/null`, the
checkout root as its directory and umask 077.

- **Its exit is its answer:** 0 is `OK`, 77 is `SKIP` with its last printed line as the reason, anything else `FAIL`,
  held like any failed step.
- **Its output:** both its streams go to `<report>/<name>.log`.
- **The read keys** at central are no step's to take off: the run's own `read-keys` step does it.

It is given, in the environment alone and nothing secret:

| Variable | Holds |
| --- | --- |
| `REHEARSAL_STEP` | the step's name |
| `REHEARSAL_HOST` | the address |
| `REHEARSAL_HOST_NAME` | `rented` |
| `REHEARSAL_HOST_KEY`, `REHEARSAL_KNOWN_HOSTS` | the host key pinned at the first connection |
| `REHEARSAL_PERSON` | the person |
| `REHEARSAL_PERSON_AGENT` | the person's agent socket, the only identity |
| `REHEARSAL_ORG` | the program running `porelo` here as the test identity |
| `REHEARSAL_CENTRAL_TOKEN` | the path of the program that prints the central token, never the token: a step runs it into a pipe only |
| `REHEARSAL_PROJECT`, `REHEARSAL_REPOSITORY` | the project and its repository |
| `REHEARSAL_CONVERSATION` | `rehearsal`, the project's one conversation `tasks` starts its pi tasks in and `busy-room` rehearses the room of |
| `REHEARSAL_PROVIDER_KEYS` | the directory of the providers' test keys, read into a pipe only |
| `REHEARSAL_REPORT` | the report directory, where it writes only `<name>.*` |
| `REHEARSAL_DEADLINE` | the hard stop in Unix seconds |
| `REHEARSAL_PERSON_SSH` | `build/rehearse-person-ssh.sh`, which runs one command on the host as the person, each argument quoted, standard input forwarded |
| `REHEARSAL_SSH` | `build/rehearse-root-ssh.sh`, the same as root, through the person's agent alone, whose key the run put among root's keys, and with the SSH session's variables dropped |

- **The run's own environment** reaches a step too, such as the window step's `REHEARSAL_WINDOW_VM`,
  `REHEARSAL_WINDOW_VM_KEY` and `REHEARSAL_WINDOW_CHECKOUT`. On a build box it names the JDK and Maven settings the
  busy room builds with (`JAVA_HOME`, `MAVEN_ARGS` without `-o`).
- **`$REHEARSAL_REPORT/org-status.json`** holds the host's last `porelo-host org status --json` answer, written by the
  `project` step when the follow admitted the person: who is an active person of the project, read by `busy-room` to
  tell the project's own people from strangers.
- **`busy-room`** rehearses the room of the conversation `REHEARSAL_CONVERSATION`, which `tasks` started its pi
  tasks in. It is kept in porelo-message-matrix and copied here as it is. It clones that repository's main into its
  own scratch directory from `REHEARSAL_MATRIX_SOURCE` (a URL, path or bundle; by default its GitHub address), so no
  checkout on the machine is written, and a main that cannot be cloned fails the step.

### The `tasks` step's all-repositories task

Besides its three pi tasks, `tasks` starts a fourth, `rehearsal-all`, with porelo's `--all-repositories`, prompt-less
and detached on the host. Once its container is up, it checks that:

- the task sees every repository the kept `porelo project show` answer names, and its own (`repositories.own`), as a non-empty
  `/workspace/<repository>/` without `.git`;
- a write to `/workspace` and to each repository there is refused by the file system, while one to the task's `/tmp`
  goes through;
- no git configuration of the task names a remote, and no variable of its environment is named for a gate or a push;
- after its stop and removal no task, container, volume or workspace directory of it is left.

Each check fails when it cannot reach the task, never reading that as a pass. One that fails keeps the task for a look
on the held host; a resumed run removes it before it starts it anew. A start that porelo refuses fails the step.

### What the steps read of porelo

`judge`, `tasks`, `story-st31` and `build/move-check.sh` read porelo's answers through `--json` or the exit code alone,
never its printed text: `task status --json` (`running`, `container`, `securityClass`, `forgeBranch`, `project`,
`repository`), `task list --json` (each row of `tasks` by its `task`), `project show --json` (`repositories.own`),
a refused `task start --detach --json` (`refused`, `exit`, `provider`) and `talk log --json` (a line whose `event` is
`sent` and whose `detail`, the transport, is `matrix`); `vault put` by its exit code. `story-st31` still looks for
the warning an open porelo issue tracks in `vault put`'s words, since that warning is what it waits on. A field that is
absent, null or empty fails the step, naming the field and the command; `judge` exits 77 only for a task whose class is present and
not online, which has no forge builds.

### `start`: a rehearsal VM

`start` makes one domain `porelo-host-rehearsal-<time>`, by default with 8 vCPUs, 16 GiB and an 80 GiB disk. It
installs the collection built from the checkout and runs `porelo.host.up` on the VM with the forge on, no VM pool and
no KVM asked; `up`'s lines stay on the VM in `/root/rehearsal-up.lines`.

- **Without `--machine-file`** the organization is Molecule's stand-in on the host's own forge, and nothing outside the
  machine is touched.
- **With it** the file is the machine file a person's interface writes for a real organization, and the follow puts the
  host's read keys on that organization's repositories, where they stay until the repositories' owner removes them:
  such a run keeps no identity that `porelo host give-up` could take them off by.
- **It refuses** while any rehearsal's domain or volume is still there. A failed or interrupted `start` deletes what it
  made and exits 1 naming anything libvirt still lists.
- **`up` is believed only by its lines:** none failed, none waiting, and its summary of the host written.
- **The move check** requires `PORELO_HOST_PACKAGE_VERSION` to name the pinned Debian host version and reads
  `porelo-host --version` with a clean environment. A different version fails the check; source-script text is not
  evidence.

### `--bare`: a server as a provider hands it over

`--bare` stops once the VM answers ssh, as a provider hands a server over, and prints its host key's fingerprint. Its
own account's key is also pinned where the host's sshd reads keys after `up`, so `ssh` keeps its way in.

1. A person prepares it in the interface's *Prepare a server* on its address.
2. The bootstrap line the dialog shows runs in the VM's own account, reached with `build/rehearse-move.sh ssh`.
3. From then on the interface logs in as root and runs `up` itself.

Such a host is taken down by the interface; `down` here then only deletes the VM.

### `ssh` and `down`

- `ssh` logs in as the VM's admin with the run's own key and host key.
- `down` runs `porelo.host.down` on a running VM first, as on a rented host, and keeps the VM when that fails. It then
  deletes the VM, its disk and its seed by the name its `start` recorded, believes that only once libvirt lists no
  rehearsal, and removes the run's files under `target/rehearsal`.
