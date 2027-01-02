# Which server for what, in detail

How the figures in [Which server for what](machines.md) were measured, how `up` divides a host's processors and memory,
and the settings that change it.

## A build, measured

One small Java project, built and tested with Maven (`clean test`, 10,600 tests, 1 GB of heap for each Java process,
nothing downloaded), one to eight copies at once, held to a number of CPUs. Measured once each on a server with
16 cores, 32 threads and NVMe drives, with other work beside it, so a few seconds mean nothing.

| CPUs | Builds at once | Time for all | CPU time | Memory |
| --- | --- | --- | --- | --- |
| 1 | 1 | 91 s | 89 s | 1.0 GiB |
| 2 | 1 | 59 s | 105 s | 1.4 GiB |
| 4 | 1 | 57 s | 127 s | 1.4 GiB |
| 8 | 1 | 44 s | 118 s | 1.3 GiB |
| 4 | 2 | 70 s | 261 s | 2.7 GiB |
| 4 | 4 | 149 s | 594 s | 5.2 GiB |
| 8 | 4 | 87 s | 676 s | 5.3 GiB |
| 8 | 8 | 204 s | 1622 s | 11.1 GiB |

- **CPU time** is what the builds used together. **Memory** is the peak without the file cache.
- **On a desktop computer with 16 GB** three builds at once of the project's whole test suite, with the same heap, took
  7.9 GB, nearly 3 GB each. The page counts this higher figure.
- **Not measured:** an agent while it works, a large project but for the native images below, and a build on a slower
  disk.

### Each kind of build

Four kinds, each once alone and once twice at the same time, in the same way as above:

| Build | CPUs | One build | Its CPU time | Its memory | Two at once | Their memory |
| --- | --- | --- | --- | --- | --- | --- |
| Java library, Maven | 2 | 81 s | 144 s | 1.4 GiB | 195 s | 2.7 GiB |
| Java library, Maven | 4 | 55 s | 124 s | 1.3 GiB | 75 s | 2.6 GiB |
| Java library, Maven | 8 | 51 s | 152 s | 1.3 GiB | 99 s | 2.6 GiB |
| The same, Gradle | 2 | 73 s | 118 s | 1.8 GiB | 162 s | 3.6 GiB |
| The same, Gradle | 4 | 44 s | 95 s | 1.6 GiB | 72 s | 3.1 GiB |
| The same, Gradle | 8 | 62 s | 159 s | 1.7 GiB | 95 s | 3.5 GiB |
| TypeScript library, npm | 2 | 22 s | 37 s | 0.9 GiB | 53 s | 1.7 GiB |
| TypeScript library, npm | 4 | 21 s | 40 s | 0.9 GiB | 26 s | 1.7 GiB |
| TypeScript library, npm | 8 | 27 s | 50 s | 0.9 GiB | 28 s | 1.7 GiB |
| Small native image | 2 | 201 s | 397 s | 1.7 GiB | 397 s | 3.3 GiB |
| Small native image | 4 | 100 s | 376 s | 1.7 GiB | 206 s | 3.3 GiB |
| Small native image | 8 | 76 s | 521 s | 1.8 GiB | 131 s | 3.5 GiB |

- **What was built:** the Java library is the one above, once with Maven and once with Gradle. The TypeScript library is
  installed from a local store, checked, tested and packed. The native image is a program of one file with a JSON
  library and an HTTP server.
- **Twice the CPUs do not halve the time:** a library's tests run mostly one after another, so more CPUs let more
  builds run at once rather than one build end sooner. A native image uses all it gets.
- **Disk:** what a build leaves is 13 to 176 MB, without the libraries it downloads.
- **A native image grows with the program.** Two larger programs, of 19,000 and 23,000 types, took 3.6 to 4.1 GiB by
  the native image builder's own figure, with up to 30 GiB of heap allowed. The page counts 5 GB: that image and the
  Maven beside it.
- **Not measured:** Rust, C++, Go, Python, .NET, Flutter and Android.

## Agents, measured

- **An agent in a task, at rest:** about 200 MB with its helpers. Three were started, and no model was asked anything.
  The page counts 0.5 GB, since the largest agent in long use, outside a task, took 0.32 GB.
- **An agent while it works in a task** was not measured.
- **How many build at once:** of 15 agents on one server a third in the usual hour. At their peak more did.
- **Disk:** the accounts of 15 agents held 103 GB after 17 days, 7 GB on average and 37 GB the largest. The page counts
  10 GB for each.
- **Not in that figure:** a task's own library store and its image. The store took 193 MB after the first build of the
  Java library above with Maven, measured in one task; it goes with the task. An image takes 260 to 890 MB for most
  projects, and 2.4 GB for the largest seen.

## An idle host, measured

- **Shapes:** by default `up` brings the room, so tasks only reads as `room`, and Forgejo as `both`; `none` and
  `forge` have the room turned off, which only the measuring run does.
- **What each has:** tasks' software, no person, no project and no task.
- **These figures are no lower bound:** what `up` takes while it runs is not read, and no KVM or VM pool was on.
- **Smallest tried:** all came up on a VM given 4 GiB, which shows 3910 MiB, with 4 CPUs. No run tried less.
- **Where:** all three files are local VMs on one machine, differing only in memory.

<!-- sizes:start -->

| Machine | Its memory | Shape | In use, idle | Disk used at `/`, idle |
| --- | --- | --- | --- | --- |
| local-vm-16g | 15988 MiB | `none` | 228 to 229 MiB | 3.5 GiB |
| local-vm-16g | 15988 MiB | `room` | 289 to 290 MiB | 3.6 GiB |
| local-vm-16g | 15988 MiB | `forge` | 377 to 379 MiB | 4.3 GiB |
| local-vm-16g | 15988 MiB | `both` | 435 to 446 MiB | 4.5 GiB |
| local-vm-4g | 3910 MiB | `none` | 230 MiB | 3.4 to 3.5 GiB |
| local-vm-4g | 3910 MiB | `room` | 291 MiB | 3.6 GiB |
| local-vm-4g | 3910 MiB | `forge` | 378 to 379 MiB | 4.3 GiB |
| local-vm-4g | 3910 MiB | `both` | 439 to 442 MiB | 4.5 GiB |
| local-vm-8g | 7936 MiB | `none` | 228 MiB | 3.5 GiB |
| local-vm-8g | 7936 MiB | `room` | 289 to 290 MiB | 3.6 GiB |
| local-vm-8g | 7936 MiB | `forge` | 377 to 378 MiB | 4.3 GiB |
| local-vm-8g | 7936 MiB | `both` | 439 to 448 MiB | 4.5 GiB |

<!-- sizes:end -->

## Parallel builds

**The rule today, not yet measured:**

- **Unset:** 2 jobs when two of the smallest, 1 CPU and 768 MiB each, fit within half the host beside the VM pool,
  otherwise 1, each up to 4 CPUs and 8 GiB. So the job count stops at 2.
- **When not even one fits**, `up` refuses.
- **Set otherwise** with `forge_runner_capacity`, `forge_job_cpus` and `forge_job_memory`, within the same half.

**The half is a setting:** `porelo_host_work_share`, the percent of the host's processors and memory the jobs and the
VM pool may take together, from 1 to 100, unset 50.

- Above 50 `up` says so, as Forgejo, the runner and the tasks then keep less than half.
- It protects nothing but the host's own work, so going past it is the operator's choice.
- On a host the telemetry's part, 1.5 GiB and one processor, is taken off first; the share is of what is left.
- Whether 2 and a half are right, and what happens to tasks past them, is "not measured".

## Memory for each person

On a host every person has a fixed bound on what all their logins, daemons and tasks take together, so one person's work
never takes the memory of another or of the host's services. A server without an organization has the same bounds where
its inventory names a number of people. A person's own computer, which names none, has no bounds.

- **`porelo_host_people`** says how many people the host is for, a whole number above 0. Unset, `up` works it out: as
  many as get 4 GiB each, at least one.
- **On a `local` machine** the bounds come with that number alone. An account made after `up` gets the same share, since
  the bound is written for every login. `up` run again without the number takes the bounds away.
- **Who counts as already there:** on a host, everybody its organization's follow recorded; on a `local` machine, each
  login Porelo runs for, as [the check](https://github.com/porelo-ai/porelo-host/blob/main/roles/check/README.md) says.
- **How it is divided:** 1 GiB for the system comes off first, then the bounds of the telemetry, the homeserver, the
  forge and its runner with its jobs, and the VM pool. The rest is shared evenly. A `local` machine with `kvm` takes one
  share more, for the VMs people start through the system's libvirt; on a host they start none of their own.
- **What that gives,** calculated for a machine of exactly that memory with a homeserver, no pool and no number set:

  | Memory | With a forge | Without |
  |---|---|---|
  | 8 GiB | too small, 1 person at 1 GiB | 1 person at 4.2 GiB |
  | 16 GiB | 1 person | 3 people |
  | 32 GiB | 2 people | 7 people |
  | 64 GiB | 10 people | 15 people |

- **It is a limit:** a full host makes no further account until the number is raised and `up` ran again. A number below
  the people already there is refused; one worked out below them is raised to them, and `up` says so.
- **A machine too small,** with less than 1 GiB for each person, is set up all the same. The check and `up` say that one
  person's work can end another's there and that tasks may not start.
- **At the bound** the kernel ends one of that person's processes, nobody else's. Files in `/tmp` lie in memory and count.
- **SSH and the services keep theirs:** while memory is short, SSH, the system's services, the forge and the homeserver
  each keep a minimum no person's work can take, and the gates, the push judge and the follow are bounded themselves;
  see [Resource bounds](lifecycle.md#resource-bounds).

## Slow networks and slow machines

Every time limit of the host is a default times one of four factors, each 1.0 unless the inventory sets it:

| Factor | Scales |
| --- | --- |
| `porelo_host_limits_services` | answers from outside: downloads, the push judge, the check's probes |
| `porelo_host_limits_machines` | a program, container or VM starting or running a command |
| `porelo_host_limits_polling` | how long until something is looked at again |
| `porelo_host_limits_retries` | how often, and after what pause, a failed step is tried again |

- **Values:** a factor is a number from 0.1 to 100 with at most two digits after its dot; anything else stops `up` and
  `down` before they change the host.
- **Rounding:** a waited time is rounded up to a whole second, and a number of tries up, never below one.
- **Waiting for a machine** (the forge, the homeserver, a pool VM coming up) looks again after a fixed pause of 2 to
  5 seconds and scales only its number of looks by `porelo_host_limits_machines`, so its whole length follows the
  factor while the pause stays as it is.
- **Where they go:** `up` writes the four as Porelo's limits line,
  `limits: services=1.0,machines=1.0,polling=1.0,retries=1.0`, into `/etc/porelo-host/host.yml`, where the host
  program reads them and hands them on to each Porelo program it starts; the Matrix gate takes the same line as
  `--limits`.
- **Not scaled:** the measuring program's limits and the daily sweep of expired task tokens stay as they are.

### Day bounds and the size of a fetch

Two day bounds, each a whole number from 1 to 3650, and the size of a fetch, a whole number from 1 to 1000, go into the
same file; anything else stops `up` and `down` before they change the host.

| Variable | Bounds | Unset |
| --- | --- | --- |
| `porelo_host_certificate_days` | the longest a task certificate may hold on this host; a person certifies within it | 7 |
| `porelo_host_lent_token_days` | how long the host program keeps a forge token it lent | 1 |
| `porelo_host_fetch_gigabytes` | how many gigabytes one repository's fetch from the central forge may bring, so that it cannot fill the host's disk; raise it for a repository that really is larger | porelo-host's own default, 10 |

`porelo_host_fetch_gigabytes` is written only where the inventory sets it, as `fetch_gigabytes`, and needs a porelo-host
that knows it: with an older one `up` stops before it writes the file and names the first version that does. A host
without the setting needs no newer porelo-host.

**The size is not the only limit.** While a repository is taken over, Git holds memory for each of its objects, and the
follow may take 768 MiB. A repository of 1 GB with 747,000 objects came through, measured; one with many more objects
may not, whatever the size allowed here.

## What `up` tells you early

`up` checks the machine before it installs anything, Ansible itself being the one change before that. In a person's
words, it refuses:

- a system other than Ubuntu 26.04, or a run that is not root;
- an image still finishing its first start, or a package run under way;
- a machine without cgroup v2's controllers delegated by systemd, an IPv4 default route with its address, or an
  ed25519 host key;
- a processor that is neither x86-64 nor 64-bit ARM;
- KVM, a VM pool or gVisor asked for on a processor other than x86-64;
- no `vmx` or `svm`, where you asked for KVM on x86-64;
- a host it cannot reach what it fetches from, or a port it needs taken by anything but this host's own forge;
- a VM pool and jobs asking together more than the host's share, a pool without Forgejo or KVM, or a pool's shape it
  does not know.

Some things only show later, and `up` stops there: that KVM really works, an account's own controllers, root's key.

**It reports free disk and refuses nothing for it:** no measured number holds yet, as idle says nothing of what work
fills. The [check's README](https://github.com/porelo-ai/porelo-host/tree/main/roles/check) has each finding by name.

## Measured machines

Each table below is made from one file.

### Making a table

1. Run the playbook `porelo.host.measure` on a fresh machine that is given back; the
   [role's README](https://github.com/porelo-ai/porelo-host/tree/main/roles/measure) says its options and what it
   changes.
2. Check a result for private names and copy it to `doc/measures/`.
3. Run `python3 build/measure-tables.py`; `--check` refuses tables that differ from the files.

### How a shape is read

- **The shapes:** `none` has neither a forge nor a room, `room` has the Matrix homeserver, `forge` has Forgejo and its
  runner, `both` has them all.
- **Each is measured from a settled state:** each reading is one `up`, a settled read, and one `down`, and all three
  stand here, with no average.
- **What stays:** packages and the JDK stay between readings and between shapes, so a shape's first reading installs
  what it adds and later ones do not.
- **What goes:** a `down` removes the forge's accounts with their images, so every reading of `forge` and `both`
  fetches them again.

### The columns

- **In use** is the kernel's anonymous memory, summed over the top slices: what the machine cannot simply give back.
  It includes the measuring run itself and the login it was started from, and an account's own memory is part of it,
  so the columns do not add up.
- **With page cache** is what its cgroups hold besides, which the kernel gives back when asked, so it says little of
  what a machine needs.
- **A dash:** the shape has no such account.
- **Disk used** is the whole file system's.

### What these do not say

- They are idle numbers on local VMs, with the CPUs each table names and a 20 GiB virtual disk: they show memory and
  disk, not a real host's time.
- They do not read what an `up` itself takes while it runs.
- A job or a task needs more on top: tasks, agents and jobs are "not measured", as each table says, so a size that has
  to hold work does not rest on them.

<!-- measures:start -->

### local-vm-16g

local local-vm-16g: 4 CPUs of AMD Ryzen AI 7 PRO 350 w/ Radeon 860M, 15988 MiB, ubuntu 26.04, `/dev/kvm` answers: True; collection 0.5.11-snapshot, from snapshots.

| Shape | Reading | `up` took | In use | With page cache | Forge's account | Runner's account | Homeserver's account | Disk used at `/` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| before | first |  | 223 MiB | 1617 MiB | - | - | - | 2.7 GiB |
| before | second |  | 226 MiB | 1620 MiB | - | - | - | 2.7 GiB |
| before | third |  | 226 MiB | 1620 MiB | - | - | - | 2.7 GiB |
| none | first | 111 s | 228 MiB | 2489 MiB | - | - | - | 3.5 GiB |
| none | second | 23 s | 228 MiB | 2489 MiB | - | - | - | 3.5 GiB |
| none | third | 29 s | 229 MiB | 2489 MiB | - | - | - | 3.5 GiB |
| room | first | 69 s | 289 MiB | 2724 MiB | - | - | 60 MiB | 3.6 GiB |
| room | second | 81 s | 290 MiB | 2727 MiB | - | - | 60 MiB | 3.6 GiB |
| room | third | 65 s | 289 MiB | 2727 MiB | - | - | 60 MiB | 3.6 GiB |
| forge | first | 103 s | 377 MiB | 3577 MiB | 118 MiB | 29 MiB | - | 4.3 GiB |
| forge | second | 76 s | 379 MiB | 3579 MiB | 119 MiB | 28 MiB | - | 4.3 GiB |
| forge | third | 88 s | 378 MiB | 3581 MiB | 118 MiB | 29 MiB | - | 4.3 GiB |
| both | first | 142 s | 435 MiB | 3766 MiB | 115 MiB | 29 MiB | 59 MiB | 4.5 GiB |
| both | second | 164 s | 440 MiB | 3773 MiB | 120 MiB | 29 MiB | 59 MiB | 4.5 GiB |
| both | third | 123 s | 446 MiB | 3779 MiB | 122 MiB | 29 MiB | 62 MiB | 4.5 GiB |

What the run left: packages.added: aardvark-dns, acl, buildah, catatonit, conmon, containers-storage, cpp, cpp-15, cpp-15-x86-64-linux-gnu, cpp-x86-64-linux-gnu, criu, crun, dns-root-data, dnsmasq-base, fuse-overlayfs, gcc-15-base, golang-github-containers-common, golang-github-containers-image, libcompel1, libcriu2, libisl23, libmpc3, libnet9, libprotobuf-c1, libslirp0, libsubid5, libyajl2, netavark, passt, podman, porelo, porelo-adapter-forgejo, porelo-agent-agy, porelo-agent-claude, porelo-agent-codex, porelo-agent-omp, porelo-agent-pi, porelo-matrix-homeserver, porelo-message-sluice-filter, porelo-message-transport-matrix, python3-protobuf, python3-pycriu, slirp4netns, uidmap; units.added: netavark-dhcp-proxy.service, netavark-dhcp-proxy.socket, netavark-firewalld-reload.service, podman-auto-update.service, podman-auto-update.timer, podman-clean-transient.service, podman-kube@.service, podman-restart.service, podman-user-wait-network-online.service, podman.service, podman.socket, porelo-host-firewall.service, porelo-host-task-sweep.service, porelo-host-task-sweep.timer, porelo-matrix-homeserver.service, porelod.service; accounts.added: dnsmasq.

Not measured: agent, job, task.

### local-vm-4g

local local-vm-4g: 4 CPUs of AMD Ryzen AI 7 PRO 350 w/ Radeon 860M, 3910 MiB, ubuntu 26.04, `/dev/kvm` answers: True; collection 0.5.11-snapshot, from snapshots.

| Shape | Reading | `up` took | In use | With page cache | Forge's account | Runner's account | Homeserver's account | Disk used at `/` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| before | first |  | 223 MiB | 1617 MiB | - | - | - | 2.7 GiB |
| before | second |  | 228 MiB | 1622 MiB | - | - | - | 2.7 GiB |
| before | third |  | 228 MiB | 1623 MiB | - | - | - | 2.7 GiB |
| none | first | 65 s | 230 MiB | 2489 MiB | - | - | - | 3.4 GiB |
| none | second | 26 s | 230 MiB | 2490 MiB | - | - | - | 3.5 GiB |
| none | third | 20 s | 230 MiB | 2491 MiB | - | - | - | 3.5 GiB |
| room | first | 38 s | 291 MiB | 2727 MiB | - | - | 59 MiB | 3.6 GiB |
| room | second | 48 s | 291 MiB | 2726 MiB | - | - | 60 MiB | 3.6 GiB |
| room | third | 48 s | 291 MiB | 2728 MiB | - | - | 59 MiB | 3.6 GiB |
| forge | first | 136 s | 378 MiB | 3391 MiB | 117 MiB | 28 MiB | - | 4.3 GiB |
| forge | second | 131 s | 378 MiB | 3430 MiB | 117 MiB | 29 MiB | - | 4.3 GiB |
| forge | third | 87 s | 379 MiB | 3340 MiB | 118 MiB | 29 MiB | - | 4.3 GiB |
| both | first | 98 s | 440 MiB | 3366 MiB | 121 MiB | 29 MiB | 56 MiB | 4.5 GiB |
| both | second | 147 s | 442 MiB | 3439 MiB | 118 MiB | 29 MiB | 62 MiB | 4.5 GiB |
| both | third | 113 s | 439 MiB | 3403 MiB | 116 MiB | 29 MiB | 60 MiB | 4.5 GiB |

What the run left: packages.added: aardvark-dns, acl, buildah, catatonit, conmon, containers-storage, cpp, cpp-15, cpp-15-x86-64-linux-gnu, cpp-x86-64-linux-gnu, criu, crun, dns-root-data, dnsmasq-base, fuse-overlayfs, gcc-15-base, golang-github-containers-common, golang-github-containers-image, libcompel1, libcriu2, libisl23, libmpc3, libnet9, libprotobuf-c1, libslirp0, libsubid5, libyajl2, netavark, passt, podman, porelo, porelo-adapter-forgejo, porelo-agent-agy, porelo-agent-claude, porelo-agent-codex, porelo-agent-omp, porelo-agent-pi, porelo-matrix-homeserver, porelo-message-sluice-filter, porelo-message-transport-matrix, python3-protobuf, python3-pycriu, slirp4netns, uidmap; units.added: netavark-dhcp-proxy.service, netavark-dhcp-proxy.socket, netavark-firewalld-reload.service, podman-auto-update.service, podman-auto-update.timer, podman-clean-transient.service, podman-kube@.service, podman-restart.service, podman-user-wait-network-online.service, podman.service, podman.socket, porelo-host-firewall.service, porelo-host-task-sweep.service, porelo-host-task-sweep.timer, porelo-matrix-homeserver.service, porelod.service; accounts.added: dnsmasq.

Not measured: agent, job, task.

### local-vm-8g

local local-vm-8g: 4 CPUs of AMD Ryzen AI 7 PRO 350 w/ Radeon 860M, 7936 MiB, ubuntu 26.04, `/dev/kvm` answers: True; collection 0.5.11-snapshot, from snapshots.

| Shape | Reading | `up` took | In use | With page cache | Forge's account | Runner's account | Homeserver's account | Disk used at `/` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| before | first |  | 223 MiB | 1616 MiB | - | - | - | 2.7 GiB |
| before | second |  | 226 MiB | 1619 MiB | - | - | - | 2.7 GiB |
| before | third |  | 226 MiB | 1619 MiB | - | - | - | 2.7 GiB |
| none | first | 70 s | 228 MiB | 2488 MiB | - | - | - | 3.5 GiB |
| none | second | 21 s | 228 MiB | 2489 MiB | - | - | - | 3.5 GiB |
| none | third | 23 s | 228 MiB | 2489 MiB | - | - | - | 3.5 GiB |
| room | first | 39 s | 290 MiB | 2727 MiB | - | - | 59 MiB | 3.6 GiB |
| room | second | 37 s | 290 MiB | 2729 MiB | - | - | 60 MiB | 3.6 GiB |
| room | third | 44 s | 289 MiB | 2725 MiB | - | - | 60 MiB | 3.6 GiB |
| forge | first | 147 s | 377 MiB | 3575 MiB | 118 MiB | 29 MiB | - | 4.3 GiB |
| forge | second | 153 s | 378 MiB | 3580 MiB | 119 MiB | 28 MiB | - | 4.3 GiB |
| forge | third | 92 s | 377 MiB | 3579 MiB | 118 MiB | 29 MiB | - | 4.3 GiB |
| both | first | 105 s | 439 MiB | 3769 MiB | 119 MiB | 28 MiB | 61 MiB | 4.5 GiB |
| both | second | 103 s | 448 MiB | 3816 MiB | 119 MiB | 29 MiB | 60 MiB | 4.5 GiB |
| both | third | 101 s | 446 MiB | 3814 MiB | 119 MiB | 29 MiB | 58 MiB | 4.5 GiB |

What the run left: packages.added: aardvark-dns, acl, buildah, catatonit, conmon, containers-storage, cpp, cpp-15, cpp-15-x86-64-linux-gnu, cpp-x86-64-linux-gnu, criu, crun, dns-root-data, dnsmasq-base, fuse-overlayfs, gcc-15-base, golang-github-containers-common, golang-github-containers-image, libcompel1, libcriu2, libisl23, libmpc3, libnet9, libprotobuf-c1, libslirp0, libsubid5, libyajl2, netavark, passt, podman, porelo, porelo-adapter-forgejo, porelo-agent-agy, porelo-agent-claude, porelo-agent-codex, porelo-agent-omp, porelo-agent-pi, porelo-matrix-homeserver, porelo-message-sluice-filter, porelo-message-transport-matrix, python3-protobuf, python3-pycriu, slirp4netns, uidmap; units.added: netavark-dhcp-proxy.service, netavark-dhcp-proxy.socket, netavark-firewalld-reload.service, podman-auto-update.service, podman-auto-update.timer, podman-clean-transient.service, podman-kube@.service, podman-restart.service, podman-user-wait-network-online.service, podman.service, podman.socket, porelo-host-firewall.service, porelo-host-task-sweep.service, porelo-host-task-sweep.timer, porelo-matrix-homeserver.service, porelod.service; accounts.added: dnsmasq; directories.added: /var/lib/fwupd.

Not measured: agent, job, task.

<!-- measures:end -->
