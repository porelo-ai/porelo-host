# The local forge

The local forge is a private Forgejo on your host. Your agents' tasks push their work there, it builds that work, and
you decide what goes on to your project's central forge.

- **Task branches**: each task's work lands on a branch of its own, `porelo/<task>`, as a pull request.
- **Local builds**: the forge's runner builds that branch, apart from any check the agent ran itself.
- **Two decisions are yours**: you merge the work into the forge's `main`, and later you send `main` to the central
  forge in a gathered push.
- **Snapshots stay local**: your repositories find each other's snapshots in the forge's own package registry.

![Task branches are built on the local forge, merged by the person, and sent to the central forge by a gathered push; central changes return through central/main](images/local-forge.svg)

A traffic cone marks a step not built yet.

In detail: [The local forge in detail](local-forge-details.md).

## Turning the forge on

You want your host to carry a forge for task work.

1. List the forge among the host's features in its inventory:

        porelo_host_features: [matrix, filter, forge]

2. Run `up` as [Up and down](lifecycle.md) shows.

`up` installs Forgejo, its package registry and its runner. The forge is off unless the list names it. A VM pool for
jobs that need a VM is optional: `vm-pool` in the list with `porelo_host_vm_pool` turns it on, and it needs `kvm` listed
as well.

This works for a project whose security class is `online`: its project file names each repository's central forge as
`central`, and the host carries the repositories its organization names.

## Socket gates

You want to look at the forge in your browser.

1. Porelo forwards your browser's local web port over SSH to the host.
2. Open `http://<host>.localhost:<web_port>/`.

You are signed in as your own login on the host, with no password. A gate is the host's guard in front of the forge:
it answers your browser on one socket, Git and other tools with a token on another, and the runner on a third. It
refuses anything that would make a new password or a lasting token.

## Task branches and the local build

You want to see what a task did.

1. The task pushes its work to `porelo/<task>` on the local forge. Each task may push only its own branch. A new task
   that goes on with an ended task's work pushes to that task's branch.
2. Porelo opens a pull request from that branch.
3. The forge's runner builds it, if the repository's workflow runs on task-branch pushes or pull requests.
4. Porelo reads the build's result and the logs of failed jobs and hands them to the task, in `/porelo/files`.

You read the pull request and its build in the forge, in your browser.

## Each push judged when it arrives

You want to know why the forge refused a push.

The host checks every new commit when it first arrives. Each one, merges too, must be signed by a person's key or by a
task's certificate that is valid now. When one is not, the push is refused and the pusher sees Porelo's lines saying
why.

## The first decision: merge into local `main`

You want to accept a task's work.

1. Open the task's pull request in the forge.
2. Read it and its local build.
3. Merge it.

The forge's `main` takes no direct push, and only members of the project's `Owners` or `developers` team can merge.
Your merge is the approval. Only when the project file says `review: "required"`, for the project or for one
repository, do you approve the pull request before you merge it. `porelo project show` shows which review the project
has. The commits reach `main` unchanged, by fast-forward.

## The second decision: the gathered push

You want to send the work you merged to the central forge.

- **In the window:** open the project on the host and choose *Bring it to central…* in its menu.
- **In the terminal:** sign in to the host with your own account and name the project and, if you like, some of its
  repositories. Without names it pushes every repository of the project:

        porelo host push <project> [<repository>...]

Your token for the central forge comes from your vault on the host; it is never asked for. If the vault holds none, the
command names the one that stores it. It then pushes local `main` to each repository's central address, one after the
other, with a plain `git push`.

When the central `main` holds commits your local `main` lacks, the push is refused and nothing is lost. The command
names the newest of them and brings the central `main` to the local forge as the branch `central/main`. A task joins the
two on a branch of its own; you merge that branch as in the first decision and run the push again.

## Seeing where your work stands

You want to know whether a repository still has work to send.

- Read `/etc/porelo-host/organization/central/<project>.json` on the host. For each repository it says `ahead` (with
  the commits), `up-to-date`, `moved-on` (a push would be refused) or `cannot-say` (with why). The file's time says
  when it was measured.
- Ask the host's state from Porelo's interface, which reads `porelo-host org status`. It names each project's
  repositories and why one waits or is held.

## Registering a project

You want the host to carry a project.

1. Name the project for the host in your organization.
2. Wait for the host to follow its organization, or ask it at once:

        sudo -n porelo-host org follow-now

The host makes the project's private organization on the forge, with its admin in the `Owners` team and a publisher
account for its packages. A project the organization no longer names is taken off, but only once all its work has
reached the central forge.

## Keeping a project's persons in step

You want to add a person to a project, or take one off.

1. Change the project's persons in your organization.
2. The host follows: it admits, locks or removes the person, sets their SSH key, and puts them in the forge's `Owners`
   or `developers` team by their role.

A person who leaves a project keeps their other projects. A person left with no project is locked, and purged seven
days later.

## The host's state taken from the organization

You want to know what the host took from your organization.

The host fetches the signed organization from the central forge regularly and applies it. Porelo's interface shows
what it took through `porelo-host org status`: the commit, each person with `active`, `locked`, `pending`, `purged` or
`named`, and what the last fetch refused. When a fetch is refused, the host keeps the state it took before.

## Snapshots from the local registry

You want your repositories to resolve each other's snapshots without publishing them outward.

On a forge host, `up` sets the Actions variables your workflows read, such as `vars.PORELO_PUBLISH` set to `false`.
Snapshots then go to the local registry when your workflow deploys them, and the outward publication steps your
workflows guard with that variable are skipped. The Maven URL is:

- in jobs: `http://localhost:<web_port>/api/packages/<project>/maven`;
- on your computer, through the forwarded web port: `http://127.0.0.1:<web_port>/api/packages/<project>/maven`.

## If the host is lost

You want to give the host back, or you fear losing it.

Work that is only on the host is lost with it: task branches, merged local `main` commits not sent to the central
forge, local build records and local registry snapshots. A green local build or a local merge does not put work on the
central forge.

- Preserve local-only work before teardown, for example with a gathered push.
- `down` refuses while a person still holds a membership. It removes the forge's volumes and credentials and the
  pool's VMs, and exports nothing.
