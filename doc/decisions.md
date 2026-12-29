# Decisions

What was decided for the collection and why, so that it is not decided again. Each row names what holds; the section
says why.

| Subject | What holds | |
|---|---|---|
| The Ansible tools | They run from one image pinned by digest, through podman, here and in the Build but for its ARM job. | [Why](#the-ansible-tools) |
| Where the collection ships | A tarball attached to the repository's GitHub releases; Ansible Galaxy later. | [Why](#where-the-collection-ships) |
| The systems | Ubuntu 26.04 at first; another system is an issue of its own. | [Why](#the-systems) |
| Where the playbook runs | On the host itself, with Ubuntu's own `ansible-core` and `-c local`. | [Why](#where-the-playbook-runs) |
| The order of `up` and `down` | Every need of the stop is known in the first play, around one stop for the person. | [Why](#the-order-of-up-and-down) |
| How the stop's secrets reach the host | Through `porelo host stop-secrets --stdin` as the person, every line checked before any is used; the drive holds none. | [Why](#how-the-stops-secrets-reach-the-host) |
| Whether a host has KVM | Only where its `porelo_host_features` lists `kvm`; only then is its CPU asked. | [Why](#whether-a-host-has-kvm) |
| Where the VM test runs | On a libvirt VM per run everywhere: here, in the GitHub Build and in the Forgejo build. | [Why](#where-the-vm-test-runs) |
| `ansible-test sanity` | Run in the Build on the whole collection, offline, its requirements taken by hash; shellcheck is left out. | [Why](#ansible-test-sanity) |
| Ubuntu's `ansible-core` and CVE-2026-89091 | An accepted risk: the one tarball the host installs is the collection's own. | [Why](#ubuntus-ansible-core-and-cve-2026-89091) |
| The release's publish job unpacks the build's artifact | An accepted risk: `unzip` parses an archive the build job made, beside the token that writes the release. | [Why](#the-releases-publish-job-unpacks-the-builds-artifact) |
| The changelog | `CHANGELOG.md`, Keep a Changelog, as in every Porelo repository; no `antsibull-changelog`. | [Why](#the-changelog) |
| An agent is installed from Porelo's catalogue as it is | Every package named as kind `agent` is installed; the catalogue reads every apt source on the host. | [Why](#an-agent-is-installed-from-porelos-catalogue-as-it-is) |
| Porelo's setup script | `up` runs it for the package key, the source and podman's parts; the collection carries it by one pin, and no host downloads it. | [Why](#porelos-setup-script) |
| Taking Porelo off a server | Accounts go through Porelo's own purge, before any feature; the firewall and SSH only by their own word, SSH only where nobody is locked out. | [Why](#taking-porelo-off-a-server) |
| The forge's accounts | Forgejo and its runner run as `porelo-forge` and `porelo-runner`, never as Porelo's account. | [Why](#the-forges-accounts) |
| Whether the forge runs | A host setting, `forge` in `porelo_host_features`, written by the interface beside the account; Porelo changes nothing for it. | [Why](#whether-the-forge-runs) |
| How a job publishes to the registry | With the account `porelo-publisher-<project>`'s package token, an organization Actions secret, on every branch. | [Why](#how-a-job-publishes-to-the-registry) |
| No push mirrors | The forge pushes nothing to the central forge; the gathered push is a plain `git push` without force. | [Why](#no-push-mirrors) |
| The same workflows on both forges | GitHub's workflows run unchanged on the forge; only variables and secrets differ. | [Why](#the-same-workflows-on-both-forges) |
| The forge's tokens | The forge's routes that turn a token into another, `/v2/token` and Conan's `authenticate`, are refused on every socket; every forge credential is made and revocable by the host. | [Why](#the-forges-tokens) |
| Git and the API on the host's loopback | An accepted risk: every process on the host reaches the forge's gate on `127.0.0.1:<git_port>`; a token is the bound. | [Why](#git-and-the-api-on-the-hosts-loopback) |
| The store's keys on the host | A deliberate exception to no token on a server, once the store is built: a key limited to its bucket, on the host's disk until `down`. | [Why](#the-stores-keys-on-the-host) |
| The telemetry's intake on the host's loopback | An accepted risk: every process on the host may send data without a login; the filter and the stores' limits are the bound. | [Why](#the-telemetrys-intake-on-the-hosts-loopback) |
| A person's SSH forwarding | An accepted risk: `porelo-people` may forward TCP locally beside its sockets, never listen remotely. | [Why](#a-persons-ssh-forwarding) |

## The Ansible tools

`ansible-core`, `ansible-lint`, `yamllint` and `molecule` come from `ghcr.io/ansible/community-ansible-dev-tools`,
named by digest in `build/tools-image` and run by `build/tools.sh`. Nothing of Ansible is installed on a machine that
checks the collection, and the Build and a local check run the same versions. The one exception is the Build's ARM job:
the image is for x86-64 alone, so that job's runner stands for a host and takes Ubuntu's `ansible-core`, as a host does.
A tag alone is refused, since it could be moved to another image under the same name. The image is moved by this
repository's agent; Dependabot moves only the workflows' actions.

## Where the collection ships

Nobody outside the project installs it yet, and Galaxy needs an account for the namespace `porelo`. A tarball on the
GitHub release is enough for the one project that uses it; Galaxy comes once others do.

## The systems

Ubuntu 26.04 is the system the project rents its host with. Each further system, Fedora first, is a file of platform
variables in each role and a Molecule scenario, so it is an issue of its own rather than a branch in every task.

## Where the playbook runs

`host up`, porelo-frontend's command, copies the collection's tarball and the inventory to the host over ssh, installs
`ansible-core` from Ubuntu's packages and runs the playbook there with `-c local`. The person's computer needs only ssh
and `host up`, on Linux and Windows alike: on Windows Ansible's control node does not run, and on neither can podman
be assumed. The `ansible-core` the host's Ubuntu carries is therefore the version the collection is held to.

## The order of `up` and `down`

Every need of the stop, the vault with its keys, is known in the first play, so the person has one stop for all of
them; the host is reached over its ssh alone.

## Where the VM test runs

The roles install packages, KVM and system services, so they are tested on a fresh VM, never in a container. GitHub's
hosted runner `ubuntu-24.04` offers KVM (an AMD CPU with `svm`, `/dev/kvm`, `kvm_amd`), and a probe ran
`build/molecule.sh` green there: the VM answered after 17 s, and the job took about three minutes. Forgejo builds with
the same workflows, so one test runs the same in all three places, with no rented machine. The Build runs it on `main`
and on the project's own pull requests, never on a fork's, whose code would run on this repository's runner. The
packages are listed by version in `packages/ubuntu-26.04.list`, with everything apt installs with them, and those the
runner lacks are installed at those versions, so the image's own packages stay as it ships them; a version the archive
no longer carries stops the Build. The package job every Porelo repository shares (`packages.yml`) proposes the
versions the archive offers now, once a day, after it has installed them in a fresh container, as one pull request of
the organization's own app, so that its Build runs, and GitHub squashes it onto main when the Build is green. The
packages it starts from are in `packages/ubuntu-26.04.roots`.

## `ansible-test sanity`

`build/sanity.sh` runs `ansible-test sanity` on the whole collection, in the Build and locally alike. ansible-test makes
a virtual environment for each test and installs that test's requirements into it with pip, from PyPI and by version
alone, which a pinned build may not do. So the run takes the tools image `build/tools-image` pins, builds on it an
image holding sanity's wheels, each taken by its hash from `build/sanity/requirements.txt`, and pip's bootstrap script,
taken by its hash; pip's own configuration there takes nothing but those wheels, and the run has no network. The
requirements follow the ansible-core of the tools image and are renewed when that image moves.

What sanity leaves standing on purpose is named, each with its reason, in `tests/sanity/ignore-2.21.txt`: the
interpreters of the helpers, scripts and the nftables template, which are no modules (the helpers' `-I` and `env -i`
keep a caller's environment out); `_` for a value thrown away; and the shared
block of `AGENTS.md`, which is kept elsewhere. The `shellcheck` test does not run, since the image holds no
`shellcheck`; the shell helpers are checked by their unit tests alone.

## Ubuntu's `ansible-core` and CVE-2026-89091

**The exposure.** The host runs the plays with Ubuntu 26.04's own `ansible-core` 2.20.1, for which Ubuntu lists
CVE-2026-89091 without a fix: `ansible-galaxy collection install` checks a tarball's member paths without following
symbolic links, so a crafted collection tarball can write outside the directory it is installed into. `host up`
runs exactly that command, as root, on the host.

**Why it stays.** The one tarball the host installs is this collection's own, built by `ansible-galaxy collection
build` from a clean clone at a pushed commit and refused by `build/check-tarball.sh` if it holds a dot file or
anything outside the paths the collection ships. A crafted tarball would have to be ours. Each release attaches
that tarball with a `SHA256SUMS` naming its digest, built once by the release workflow, so a person's `host up` can
take exactly the release's own file and refuse any other.

**What would change the answer.** A tarball from anywhere but this repository's release, an install from Ansible
Galaxy, or Ubuntu shipping a fixed `ansible-core`, which the host then takes as it is.

## The release's publish job unpacks the build's artifact

**The exposure.** `.github/workflows/release.yml`'s job `publish` holds the token that writes the release. It runs
`unzip` on the artifact its job `build` uploaded, and `build` runs a checkout, the tools image and a fetched action. A
`build` made to do harm shapes that archive, so only an unknown flaw in `unzip`'s parsing would let it run code
beside the token.

**Why it stays.** The job runs nothing of the artifact: it checks `SHA256SUMS`, refuses anything but the tarball and
that file, and attaches them; `check-actions` holds the job to runner commands, four env names and expressions only in
`env` and `if`. Downloading the artifact without unpacking it would take an action fetched beside the token, which is
the exposure the split into two jobs removes.

**What would change the answer.** A known flaw in Ubuntu's `unzip` that runs code from an archive, or a way to fetch
the artifact's files one by one with `gh` alone.

## The changelog

One form of changelog across the repositories: entries go under `[Unreleased]` in the same commit as the change.
`antsibull-changelog` would be a second form beside it.

## An agent is installed from Porelo's catalogue as it is

**What holds.** The role installs every package the setup script's catalogue names as kind `agent`. The catalogue
reads every apt source on the host.

**The exposure.** A package in another source on the host that declares `Provides: porelo-agent` is included.

**Why it stays.** On a host, porelo-host itself writes the sources: Ubuntu's archive and Porelo's pinned one.
Predicting apt's choice from `apt-cache policy` was shown unsound.

**What would change the answer.** Porelo's catalogue binding the install to its own source, after which the role
needs no change.

## Porelo's setup script

`up` prepares a machine with `porelo-setup.sh`, so the package key, the package source and podman's parts are set up in
one way on every machine, and one record, `/var/lib/porelo/added.jsonl`, names what each hand added.

- **The collection carries the script**, its address and SHA-256 pinned once in `roles/porelo/vars/main.yml`. The script
  runs as root, so nothing is downloaded and run on a host. An installed porelo that brings one which follows the
  contract is asked first: its package is signed, and it fits that porelo.
- **It is judged before the first change** and again right before it runs: the packaged one must be root's alone to
  write, the carried one must have the pinned digest.
- **It makes no account**: the host program makes each person's, with a range of subordinate ids of its own.
- **It never closes the server**: the host's firewall and SSH policy are the collection's.
- **What stays in `up`** is what the script has no choice for: named versions and raising to the newest, porelo and the
  forges' adapters in one call that lets no package go, handed-over packages, `porelo-host`, the planner, the agents, and
  the filter where the inventory lists it.

## Taking Porelo off a server

- **A person's account goes through `porelo-host person purge`, never through `userdel` here.** Porelo alone can say
  whether commits wait in it, stop its tasks, clear its vault and delete its identities in the forge and the homeserver.
  The purge needs both, so the accounts go before any feature.
- **A host administrator's membership alone does not block.** An organization always has one, so it would keep every
  server for ever, and the taking off is that person's own act. One function in the root entry,
  `holds_the_server`, decides which membership holds a server.
- **SSH may refuse to be undone.** Without the policy sshd reads each account's own `authorized_keys` in its SSH
  folder again; a server whose accounts have no key there would be closed to everybody. The firewall stays unless asked
  too, and with it port 22 must be the one sshd listens on.
- **Root must be able to log in by key before anything changes**, since every other account with a key may go. A key
  file that is only a link to one that goes is no such key, and `sshd`'s lists of users and groups are read as well.
- **What the answer does not name is not taken.** On a new installation a service's account that Porelo did not make
  stops `up`, so that the removal of a feature never deletes somebody else's home. On a server set up before there was a
  record nobody can say who made these accounts: `up` goes on there as ever.
- **A service's account goes only by its number.** `up` notes the number of each such account it made in
  `/var/lib/porelo-host/accounts`. The taking off leaves an account without that note, or with another number, and names
  it as `unrecorded`: somebody may have made it later under the same name. Of what is in it only the containers, volumes
  and settings with the service's own names go.

## The forge's accounts

A task's container must not share a user namespace with what holds the forge's admin and the person's central token,
and a job's code must reach neither. So Forgejo runs as `porelo-forge` and its runner as `porelo-runner`, each with
linger and subordinate ids of its own; only `porelo-runner` is in `kvm`, on a host that asked for KVM, since a job may drive a
VM there.

## Whether a host has KVM

Tasks are rootless containers, and a task, the gate, the forge's server and the homeserver use no KVM. It serves a VM pool and a job that
makes a VM, so a stop on every host's CPU kept every ordinary cloud server out for this collection's own development. The operator
decided: a host says so, by `kvm` in `porelo_host_features`, and a pool without it stops before anything is installed. No later
`up` removes KVM from a host that has it; only `porelo.host.remove` takes it out.

## Whether the forge runs

The forge belongs to the machine, not to a project: `forge` in `porelo_host_features` is written by the interface's
`host up` into the first inventory, beside the account. A project's file asks for nothing, so Porelo needs no change.

## How a job publishes to the registry

A run's own token cannot write the organization's registry: Forgejo answers `401` from its package access check,
measured on Forgejo 17. So registering a project makes the account `porelo-publisher-<project>`, in a team that
writes the organization's packages and nothing else, and sets its token as the organization's Actions secret `PORELO_PUBLISHER_TOKEN`. Every build
publishes its snapshots with it, an unreviewed task branch's too; the token stays in Forgejo and the runner's jobs and
reaches no task.

## No push mirrors

Forgejo's push mirror force-pushes: with commit A on central `main` and B on the host's, a sync answered `200` and A was
gone, measured. So the role configures none. Work leaves through the gathered push, a plain `git push` without force,
which refuses when the central forge moved.

## The same workflows on both forges

A workflow that branches on the forge it runs on is tested on one of them only. So the runner offers GitHub's labels on
an image close to GitHub's, takes actions from github.com by their pins and offers the JDK as `JAVA_HOME_25_X64`, and
the organization holds the variables and placeholder secrets the workflows read; snapshots go to the forge's own Maven
registry. Where the forges still differ, a job sees it: the runner sets `JAVA_TOOL_OPTIONS` for the host's trust store,
and the repositories are private.

## How the stop's secrets reach the host

The vault's passphrase and the machine's keys reach the host only at the stop, as the person gives them:
`porelo host stop-secrets --stdin`, run as the person on the host, reads one base64 line per need from a pipe and passes
each straight into the person's vault. Every line is checked before any is used, so a wrong line leaves nothing half
done. The central forge's token is a credential in the person's vault, declared with `porelo credentials declare` and
found by need, never a file of root's. So no secret passes through a drive, an inventory, a variable, a command line or
Ansible.

## The forge's tokens

`/v2/token` and Conan's `authenticate` turn a token into a signed 24-hour token that Forgejo does not record, so the
host could not revoke it. The gate refuses both on `web.sock`, `git.sock`, `runner.sock` and the loopback port. Container
or Conan publishing on a host becomes an issue of its own when a project needs it.

## Git and the API on the host's loopback

Git cannot speak to a Unix socket, so the forge's gate also listens on `127.0.0.1:<git_port>`, answering only with a
token as `git.sock` does; Forgejo itself never listens on TCP. The exposure: every login, host admin, service account
and daemon on the host reaches that port, where only persons and the forge reach `git.sock`. It stays because without a
token a connection gets 401 and nothing else, and a rootless container with pasta's defaults does not reach the host's
loopback. A rule that narrows the port to the persons' and the forge's uids would change the answer.

## The telemetry's intake on the host's loopback

Porelo's parts run under many accounts, some of them in no common group, and the OpenTelemetry libraries they use speak
to an address, not to a Unix socket. So the collector's intake listens on `127.0.0.1:4318` and `127.0.0.1:4317` and asks
for no login. The exposure: any process on the host can send invented data, which the Machine Admins then see, or so
much that real data is refused. It stays because sending gives nothing back: only a Machine Admin reads, every value
passes the filter, the stores are bounded in memory, time and size, and no forge job reaches the host's loopback. A part
whose decisions rest on this data would change the answer.

## A person's SSH forwarding

OpenSSH 10.2 opens no Unix-socket forward while TCP forwarding is off, and `PermitOpen none` refuses socket paths too.
So `porelo-people` gets `AllowTcpForwarding yes` and `PermitListen none` beside its socket forwards. The exposure: a
person's local TCP forward reaches every address the host reaches, such as the homeserver's empty loopback port, other
hosts on its networks and the internet. It stays because that is what their login shell reaches already, and remote
listeners stay refused. Forwards limited to the gates' sockets would change the answer.

## The store's keys on the host

A server holds no lasting token, as a rule. The project's store, not built yet, is the exception: the hourly copy and the
last copy at `down` run with nobody there, so restic's address, password and S3 key lie in the clear in
`/etc/porelo-host/store/`, root's with mode `0600`, until `down` removes them, readable by the host's root and the
provider's disk images. They come once, by a command a host admin runs as root over SSH with their card. The S3 key may
write and delete in the project's bucket only, so it reaches nothing else. It would change if restic could take its keys
from a sealed store or the vault on a pipe at each run.
