# Which server for what

This page helps you choose the server you rent for Porelo. You need no experience with servers: count your agents, read
your size, and rent a server with at least the three numbers of that size.

**If you just want to start:** one person with one or two agents, without Forgejo and without VMs, takes size S: a
server with **4 CPUs, 16 GB of memory and a 150 GB NVMe SSD**, with Ubuntu 26.04.

## Four questions first

1. **How many people** will work on the server? Each gets an account of their own.
2. **How many agents** does the person with the most let work at the same time, and **how many of them build** at the
   same time? A build compiles and tests your software. If you do not know, take a third of the agents.
3. **Should the server build your software itself?** Then it runs Forgejo, a build server of your own. If your code lies
   on a hosted service that builds it, you do not need Forgejo here.
4. **Do you need virtual machines (VMs)** on the server, for instance to test an installer, and how many, of what size?
   Most people need none. If you do, read [VMs need a special server](#vms-need-a-special-server) before you rent.

## Find your server

### 1. How many agents work at the same time?

Take the person with the most agents at the same time, and multiply that number by the number of people, since everybody
gets the same share of the memory. Five people with up to two agents each are ten.

The table says the most agents each size carries for **one person**, while a third of them build. Go down to your row
and take the first size whose number is large enough.

| | ![S](images/server-size-s.svg) | ![M](images/server-size-m.svg) | ![L](images/server-size-l.svg) | ![XL](images/server-size-xl.svg) | ![XXL](images/server-size-xxl.svg) |
| --- | :---: | :---: | :---: | :---: | :---: |
| Agents only | 6 | 12 | 24 | 48 | 94 |
| With Forgejo | – | 5 | 18 | 42 | 90 |
| With two VMs | – | – | 16 | 38 | 78 |
| With Forgejo and two VMs | – | – | 12 | 31 | 72 |

**For two to five people the numbers hold too, except these:**

- **S, agents only:** for up to two people.
- **M with Forgejo:** 4 agents for two people; too small for three or more.
- **L with Forgejo:** 15 agents for five people.
- **L with two VMs:** for up to two people. **L with Forgejo and two VMs:** for one person alone.
- **XL with Forgejo and two VMs:** for up to four people.

### 2. Rent a server of that size

| ![S](images/server-size-s.svg) | ![M](images/server-size-m.svg) | ![L](images/server-size-l.svg) | ![XL](images/server-size-xl.svg) | ![XXL](images/server-size-xxl.svg) |
| :---: | :---: | :---: | :---: | :---: |
| ![CPU](images/server-cpu.svg)<br>**4** CPUs | ![CPU](images/server-cpu.svg)<br>**8** CPUs | ![CPU](images/server-cpu.svg)<br>**16** CPUs | ![CPU](images/server-cpu.svg)<br>**32** CPUs | ![CPU](images/server-cpu.svg)<br>**64** CPUs |
| ![Memory](images/server-memory.svg)<br>**16&nbsp;GB** memory | ![Memory](images/server-memory.svg)<br>**32&nbsp;GB** memory | ![Memory](images/server-memory.svg)<br>**64&nbsp;GB** memory | ![Memory](images/server-memory.svg)<br>**128&nbsp;GB** memory | ![Memory](images/server-memory.svg)<br>**256&nbsp;GB** memory |
| ![Disk](images/server-disk.svg)<br>**150&nbsp;GB** NVMe | ![Disk](images/server-disk.svg)<br>**200&nbsp;GB** NVMe | ![Disk](images/server-disk.svg)<br>**300&nbsp;GB** NVMe | ![Disk](images/server-disk.svg)<br>**600&nbsp;GB** NVMe | ![Disk](images/server-disk.svg)<br>**1,000&nbsp;GB** NVMe |

For more agents, more builds or other VMs, [work out your own case](#work-out-your-own-case).
VMs need [a server with hardware virtualization](#vms-need-a-special-server).

- **The builds decide the size.** An agent itself counts 0.5 GB of memory and no CPU; how much one takes while it works
  was not measured. If more than a third of your agents build at the same time, work out your own case.
- **A build is taken to be one of a small project.** Large projects need more; the same section says how much.
- **"With Forgejo"** counts two builds of its own at once. **A VM** counts 2 CPUs and 8 GB.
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

### 1. Add up each column

| For | CPUs | Memory | Disk |
| --- | --- | --- | --- |
| the server itself | – | 4 GB | 60 GB |
| each person | – | 0.5 GB | – |
| each agent that works at the same time | – | 0.5 GB | 10 GB |
| each build at the same time | 2 | 3 GB | – |
| Forgejo with two builds of its own at once | 4 | 11.25 GB | 40 GB |
| a repository being taken over from the central forge | – | – | your largest one's size |
| each VM you start yourself | its own, usually 2 | its own, usually 8 GB, and 0.25 GB | 40 GB |
| each test VM of the pool, beside Forgejo | 1 | 2 GB | 20 GB |

- **Add 6 % to the memory**, since a server shows a little less than it is sold with.
- **A repository taken over from the central forge** needs its size twice until it stands in Forgejo, then once. Without
  [another number](machines-details.md#day-bounds-and-the-size-of-a-fetch) a host takes over none larger than 10 GB.
- **Builds at the same time:** a third of the agents, rounded up and at least one, if you do not know better.
- **People with different numbers of agents:** take the highest number for everyone, since the memory is shared evenly.
- **A native image of a larger Java program (Graal):** count 5 GB for each build. That fits the two larger programs
  that were measured. The small projects measured, with Maven, Gradle, TypeScript and a small native image, stayed below
  3 GB.
- **A large project:** watch one build of it on your own computer. If it takes 6 GB, count 6 GB for each build. A task may
  take 8 GB and 4 CPUs unless its project says otherwise.
- **Fewer CPUs are possible.** With 1 CPU for each build, builds that run at the same time take one and a half times to
  more than twice as long.

Take the next larger size, and check it with the second step.

### 2. Check that each person's share is large enough

Porelo keeps a part of the memory for the server and shares the rest evenly among the people. With VMs it makes one share
more, for all VMs together. This is the memory it shares:

| | ![S](images/server-size-s.svg) | ![M](images/server-size-m.svg) | ![L](images/server-size-l.svg) | ![XL](images/server-size-xl.svg) | ![XXL](images/server-size-xxl.svg) |
| --- | :---: | :---: | :---: | :---: | :---: |
| Without Forgejo | 11.4 GB | 26.6 GB | 57 GB | 117.8 GB | 239.4 GB |
| With Forgejo | 1.6 GB | 9.2 GB | 38 GB | 98.8 GB | 220.4 GB |

1. **One share** is that figure divided by the number of people, or by the number of people and one more if you have VMs.
2. **A person needs** 0.5 GB, 0.5 GB for each of their agents and 3 GB for each of their builds, or what you counted for
   a build in the first step. It must fit into one share. Divide the agents and the builds by the people and round both
   up, since one build cannot be shared out.
3. **All VMs together** must fit into one share too.

If one of them does not fit, take the next larger size. With test VMs of the pool, take their memory off the figure first.

### Example: one person, two agents, Forgejo

| | CPUs | Memory | Disk |
| --- | --- | --- | --- |
| the server | – | 4 GB | 60 GB |
| one person | – | 0.5 GB | – |
| two agents | – | 1 GB | 20 GB |
| one build | 2 | 3 GB | – |
| Forgejo | 4 | 11.25 GB | 40 GB |
| **together** | **6** | **19.75 GB, with 6 % 21 GB** | **120 GB** |

**Take size M: 8 CPUs, 32 GB and 200 GB.** The one share is 9.2 GB, and the person needs 4.5 GB of it.

### Example: five people, two agents each, no Forgejo

| | CPUs | Memory | Disk |
| --- | --- | --- | --- |
| the server | – | 4 GB | 60 GB |
| five people | – | 2.5 GB | – |
| ten agents | – | 5 GB | 100 GB |
| four builds | 8 | 12 GB | – |
| **together** | **8** | **23.5 GB, with 6 % 25 GB** | **160 GB** |

**Take size M: 8 CPUs, 32 GB and 200 GB,** and set `porelo_host_people: 5`. Each share is about 5.3 GB. That is room for a
person's two agents and one build at a time, not for two builds of the same person at once: for that take size L.

### Example: one person, 15 agents, two VMs, no Forgejo

| | CPUs | Memory | Disk |
| --- | --- | --- | --- |
| the server | – | 4 GB | 60 GB |
| one person | – | 0.5 GB | – |
| 15 agents | – | 7.5 GB | 150 GB |
| five builds | 10 | 15 GB | – |
| two VMs | 4 | 16.5 GB | 80 GB |
| **together** | **14** | **43.5 GB, with 6 % 46 GB** | **290 GB** |

**Take size L: 16 CPUs, 64 GB and 300 GB,** and set `porelo_host_people: 1`. The person and the VMs get 28.5 GB each. Six
builds at once need 26 GB and fit into the person's share. **Nine need 35 GB and do not**: a build may then be ended in
the middle.

## Where the figures come from

| Figure | Kind | From |
| --- | --- | --- |
| Memory of a build, 3 GB | measured | small projects; the highest was nearly 3 GB, on a desktop computer with 16 GB |
| Memory of each kind of build | measured | one small project of each kind, on a server |
| Memory of a larger native image, 5 GB | calculated | 3.6 to 4.1 GiB measured for two larger programs, and the Maven beside it |
| Memory of an agent, 0.5 GB | calculated | about 0.2 GB measured for an agent at rest in a task, and 0.32 GB for the largest agent in long use, outside a task |
| A third of the agents build at once | measured | 15 agents on one server: the usual hour, not the peak |
| 2 CPUs for each build | measured | a small Java project on a server: 91 s with 1 CPU, 59 s with 2, 44 s with 8 |
| 8 GB and 2 CPUs for each VM | estimated | |
| Memory for the server, Forgejo, its builds and the VMs | calculated | the bounds `up` sets, not what they use |
| What each person gets | calculated | with `up`'s own calculation, for every size and every number of people |
| 0.5 GB for each person | estimated | their own background services |
| Disk of the server itself | calculated | 5 GB measured after `up`; the telemetry may keep about 42 GB more, and reserve |
| Disk for each agent, 10 GB | measured, with reserve | 7 GB on average for 15 agents after 17 days, the largest 37 GB |
| Disk for Forgejo and VMs of your own | estimated | |
| Disk of a pool VM, 20 GB | calculated | the most its disk can grow to |

[Which server for what, in detail](machines-details.md) has the measurements, how `up` divides the memory, and the
settings to change it.
