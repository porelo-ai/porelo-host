# Which server for what

This page helps you choose the server you rent for Porelo. You need no experience with servers: count your agents, read
your size, and rent a server with at least the three numbers of that size.

**If you just want to start:** one person with one or two agents, without Forgejo and without VMs, takes size S: a
server with **4 CPUs, 16 GB of memory and a 150 GB NVMe SSD**, with Ubuntu 26.04.

## Four questions first

1. **How many people** will work on the server? Each gets an account of their own.
2. **How many agents** does the person with the most let work at the same time? Agents that wait for you hardly count.
3. **Should the server build your software itself?** Then it runs Forgejo, a build server of your own. If your code lies
   on a hosted service that builds it, you do not need Forgejo here.
4. **Do you need virtual machines (VMs)** on the server, for instance to test an installer? Most people do not. If you
   do, read [VMs need a special server](#vms-need-a-special-server) before you rent.

## Find your server

### 1. How many agents work at the same time?

Take the person with the most agents at the same time, and multiply that number by the number of people, since everybody
gets the same share of the memory. Five people with up to two agents each are ten.

| Agents at the same time | Agents only | With Forgejo **or** VMs | With Forgejo **and** VMs |
| --- | :---: | :---: | :---: |
| 1 to 2 | ![S](images/server-size-s.svg) | ![M](images/server-size-m.svg) | ![L](images/server-size-l.svg) |
| 3 to 4 | ![M](images/server-size-m.svg) | ![L](images/server-size-l.svg) | ![L](images/server-size-l.svg) |
| 5 to 8 | ![L](images/server-size-l.svg) | ![XL](images/server-size-xl.svg) | ![XL](images/server-size-xl.svg) |
| 9 to 10 | ![XL](images/server-size-xl.svg) | ![XL](images/server-size-xl.svg) | ![XL](images/server-size-xl.svg) |
| 11 to 20 | ![XXL](images/server-size-xxl.svg) | ![XXL](images/server-size-xxl.svg) | ![XXL](images/server-size-xxl.svg) |

### 2. Rent a server of that size

| ![S](images/server-size-s.svg) | ![M](images/server-size-m.svg) | ![L](images/server-size-l.svg) | ![XL](images/server-size-xl.svg) | ![XXL](images/server-size-xxl.svg) |
| :---: | :---: | :---: | :---: | :---: |
| ![CPU](images/server-cpu.svg)<br>**4** CPUs | ![CPU](images/server-cpu.svg)<br>**8** CPUs | ![CPU](images/server-cpu.svg)<br>**16** CPUs | ![CPU](images/server-cpu.svg)<br>**32** CPUs | ![CPU](images/server-cpu.svg)<br>**64** CPUs |
| ![Memory](images/server-memory.svg)<br>**16&nbsp;GB** memory | ![Memory](images/server-memory.svg)<br>**32&nbsp;GB** memory | ![Memory](images/server-memory.svg)<br>**64&nbsp;GB** memory | ![Memory](images/server-memory.svg)<br>**128&nbsp;GB** memory | ![Memory](images/server-memory.svg)<br>**256&nbsp;GB** memory |
| ![Disk](images/server-disk.svg)<br>**150&nbsp;GB** NVMe | ![Disk](images/server-disk.svg)<br>**150&nbsp;GB** NVMe | ![Disk](images/server-disk.svg)<br>**200&nbsp;GB** NVMe | ![Disk](images/server-disk.svg)<br>**250&nbsp;GB** NVMe | ![Disk](images/server-disk.svg)<br>**400&nbsp;GB** NVMe |

For more than 20 agents, [work out your own case](#work-out-your-own-case).
VMs need [a server with hardware virtualization](#vms-need-a-special-server).

- **What an agent is taken to do:** it builds and tests a small Java project with Maven while the others do the same.
  Large projects need more; see [Work out your own case](#work-out-your-own-case).
- **"With Forgejo"** counts two builds at once. **"With Forgejo and VMs"** adds a pool of two small test VMs.
- **If no offer fits exactly, take the larger one, and more memory before more CPUs.** With too few CPUs everything is
  slower; with too little memory a build is ended in the middle.
- **8 GB of memory is too little** for an agent that builds. It is enough to look at Porelo without Forgejo.

**How sure this is:** the sizes are calculated, from a few measured figures and some estimates. No server of these sizes
has been tried under full load. [Where the figures come from](#where-the-figures-come-from) says which is which.

### Tell the server how many people it is for

**Set `porelo_host_people` to your number of people before the first `up`.** Porelo shares the memory evenly among them,
and nobody can use another's part. Without the number, `up` plans one person for every 4 GB or so, and each gets only
that, even if you are alone on a large server.

## Take a fast NVMe SSD

**Choose "NVMe SSD", not "HDD" and not storage reached over the network.** Agents and builds read and write thousands of
small files: the source code, downloaded libraries, the images tasks start from. An NVMe drive answers such small
requests fastest, a hard disk many times slower, and then the CPUs wait for the disk. How much slower Porelo gets on
another disk is not measured.

A disk that fills up stops the work. If the offer lets you add storage later, start with your size's disk; otherwise
take the next larger one.

## VMs need a special server

**VMs work only where the CPU offers hardware virtualization to your server. Many rented virtual servers do not offer
it**, since they are VMs themselves. Without it, Porelo runs well with agents and Forgejo, only VMs do not.

**Before renting:** a dedicated server, a whole machine for you alone, normally offers it. For a virtual server, look in
the description for "nested virtualization". The word "KVM" alone is not enough: it often says only how the provider
runs its own servers. If you are not sure, ask the support: "Can I run virtual machines with KVM inside this server?" The
processor must be of the kind "x86-64"; on "ARM", Porelo offers no VMs.

**After renting,** sign in and run these two commands:

```sh
grep -cE 'vmx|svm' /proc/cpuinfo
ls -l /dev/kvm
```

- **The first** must print a number above 0; `vmx` and `svm` are the feature's names on the two makes of processor. If
  it prints 0, VMs do not work on this server.
- **The second** should show the file. If it says "No such file or directory" although the first number is above 0, ask
  the support before you count on VMs.

Where you can rent by the hour, try this before you decide.

**To get VMs,** `porelo_host_features` lists `kvm`, and `vm-pool` too for the pool of test VMs; see
[the features](installation.md#the-features). `up` then checks the CPU and stops before it installs anything if the CPU
does not offer them. That VMs really start shows only later in `up`.

## Work out your own case

Add up each column, then take the next larger server on offer.

| For | CPUs | Memory | Disk |
| --- | --- | --- | --- |
| the server itself | – | 4 GB | 60 GB |
| each person | – | 0.5 GB | – |
| each agent that works at the same time | 2 | 4 GB | 10 GB |
| Forgejo with two builds at once | 4 | 19 GB | 40 GB |
| VMs you start yourself | 2 | as much as one more person with their agents | 40 GB |
| each test VM of the pool, beside Forgejo | 1 | 2 GB | 20 GB |

- **Add 6 % to the memory**, since a server shows a little less than it is sold with.
- **People with different numbers of agents:** take the highest number for everyone, since the memory is shared evenly.
- **With a pool,** count its VMs' CPUs and disk in place of the 2 CPUs and 40 GB in the row above it, and keep that
  row's memory.
- **A large project:** watch one build of it on your own computer. If it takes 6 GB, count 7 GB for each agent, the
  build and 1 GB for the agent itself. A task may take 8 GB and 4 CPUs unless its project says otherwise.
- **Fewer CPUs are possible.** With 1 CPU for each agent, builds that run at the same time take one and a half times to
  more than twice as long.

### Example: one person, two agents, Forgejo

| | CPUs | Memory | Disk |
| --- | --- | --- | --- |
| the server | – | 4 GB | 60 GB |
| one person | – | 0.5 GB | – |
| two agents | 4 | 8 GB | 20 GB |
| Forgejo | 4 | 19 GB | 40 GB |
| **together** | **8** | **31.5 GB, with 6 % 33 GB** | **120 GB** |

**Take size M: 8 CPUs, 32 GB and 150 GB.** The missing gigabyte does no harm: Forgejo's builds then get about 7 GB each
in place of 8 GB, and your agents keep theirs. With 8 CPUs each of the two builds gets one CPU; with 16 it gets three.

### Example: five people, two agents each, no Forgejo

| | CPUs | Memory | Disk |
| --- | --- | --- | --- |
| the server | – | 4 GB | 60 GB |
| five people | – | 2.5 GB | – |
| ten agents | 20 | 40 GB | 100 GB |
| **together** | **20** | **46.5 GB, with 6 % 49 GB** | **160 GB** |

**The table says XL for ten agents, and the sum shows where you can save:** 32 CPUs, 64 GB and 200 GB are enough here,
since XL also has room for Forgejo and VMs. Set `porelo_host_people: 5`; each person then has about 11 GB for their
agents with 64 GB, and about 23 GB with XL.

## Where the figures come from

| Figure | Kind | From |
| --- | --- | --- |
| Memory of a Maven build, nearly 3 GB | measured | a small Java project, on a desktop computer with 16 GB |
| Memory of the agent itself, up to 1 GB | estimated | |
| 2 CPUs for each agent | measured | the same project on a server: 91 s with 1 CPU, 59 s with 2, 44 s with 8 |
| Memory for the server, Forgejo, its builds and the VMs | calculated | the bounds `up` sets, not what they use |
| What each person gets | calculated | with `up`'s own calculation, for every size and every number of people |
| 0.5 GB for each person | estimated | their own background services |
| Disk of the server itself | calculated | 5 GB measured after `up`; the telemetry may keep about 42 GB more, and reserve |
| Disk for each agent, Forgejo, and VMs of your own | estimated | an image, the source code and its libraries |
| Disk of a pool VM, 20 GB | calculated | the most its disk can grow to |

[Which server for what, in detail](machines-details.md) has the measurements, how `up` divides the memory, and the
settings to change it.
