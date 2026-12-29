# Telemetry

A host keeps the traces, measures and log lines Porelo's parts send, and shows them on a page of its own. Only the
host's Machine Admins read it, since it shows when somebody works on which task and repository. Every person's parts
send to it, nobody changes any of it, and nothing of it leaves the host.

## Looking at it

A host has it with every `up`, whatever features the inventory lists. The host's card names two services:

| Service | Port on your machine | What it is |
|---|---|---|
| `telemetry` | 3310 | the page, opened in a Machine Admin's browser |
| `otlp` | 3311 | where the parts on your machine send their own data |

Without the window, a Machine Admin opens the same page over ssh; anybody else's connection is refused:

    ssh -L 3310:/run/porelo-telemetry/grafana.sock <login>@host.example.org

and then `http://127.0.0.1:3310/`. It opens on the first of four dashboards, linked with each other:

- **Where the time goes**: calls and their times, by service, outside service and route, and for each part of Porelo.
- **Errors and limits**: what failed, who answered 429, and how many calls are left before a service's limit.
- **The slowest calls**: the 20 slowest kinds of call of the last hour and the last day; a row leads to its 20 longest
  traces. Calls that stay open by design, such as watching for news, are left out by their names, never by their length,
  so a call that hangs is shown. The names stand once, in the dashboard's constant `no_wait`.
- **One trace**: a trace by its id with the log lines of all parts, by time; a log line's trace id leads here too. A chain
  sign on a call opens the trace it waited for, in Grafana's *Explore*.

### On a developer's own machine

The same filter, dashboards and read-only page in one container, run as yourself without root; the machine needs
Ansible, this collection and rootless podman:

    ansible-playbook porelo.host.telemetry_local

The page is `http://127.0.0.1:3300/`, the intake `127.0.0.1:4318` (HTTP) and `127.0.0.1:4317` (gRPC), as on a host.
`-e telemetry_local_state=absent` takes it off with everything it kept. It runs under your user manager, so it ends
with your last login unless your account has linger.

## How it runs

Five containers in one pod with no network, under the account `porelo-telemetry`, which holds nothing else:

| Container | What it does | Keeps | Memory at most |
|---|---|---|---|
| OpenTelemetry Collector | takes everything, filters it, hands it on | nothing | 512 MiB |
| Tempo | traces | 7 days, taking 64 KiB a second at most | 512 MiB |
| Loki | log lines | 7 days | 512 MiB |
| Prometheus | measures | 30 days, 5 GB at most | 512 MiB |
| Grafana | the page | its own settings | 768 MiB |

- **The containers together** may take 1.5 GiB and one processor of the host, which their slice holds them to; each one's
  own limit only stops one that runs away. The jobs and pool VMs
  share what is left beside it, and a host whose memory is less than twice that part is refused before anything is
  installed.
- **No registry is asked while it runs**: `up` brings the five images in, pinned by digest, and the units never pull.
- **Counts are exact**: Prometheus counts from the last value before the time asked, up to 49 hours back, and a short
  process's first value counts from zero.
- **A long call is found by its beginning**: Tempo takes a call that began up to 24 hours before it arrived.
- **`down` removes** the pod, its units, sockets and settings, what the organization's follow got for them, and the account
  with everything kept.

### What it needs in practice

Measured on a VM of 7.4 GB that holds a host with Matrix. Idle is some minutes after a reboot. The load stands for three
people at work, for seven minutes: four traces of eight steps and twelve log lines a second, and 14,000 series of measures
once a minute.

| Container | Idle | Under the load |
|---|---|---|
| Collector | 50 MiB | 61 MiB |
| Tempo | 44 MiB | 104 MiB |
| Loki | 43 MiB | 66 MiB |
| Prometheus | 127 MiB | 116 MiB |
| Grafana | 157 MiB | 131 MiB |
| Together | 421 MiB | 478 MiB |

- **Memory** is what a container holds without the file cache. With it the five fill their 1.5 GiB, and the kernel takes
  the cache back when one of them needs the room.
- **The programs' own files** are a good half of that and are read from the disk after a reboot. So no container is held
  close to its own need: with 384 MiB Grafana read its files again without an end and never answered.
- **Tempo clears its unused memory at 400 MiB**, so a person who reads many traces does not end it: 24 readers at once
  got every answer. In the one container of a person's own machine the figure is 800 MiB.
- **Processor time** of all five was 19 seconds in the seven minutes, a twentieth of one processor.
- **Nothing sent was refused.** With 70,000 series Prometheus held 159 MiB.
- **The page answers** some 15 seconds after the host's start.

### Who reaches what

| Way in | Who | What |
|---|---|---|
| `/run/porelo-telemetry/grafana.sock` | the host's Machine Admins, and root | the page and, through it, questions to the three stores |
| `/run/porelo-telemetry/otlp.sock` | the group `porelo-people` | the intake over HTTP |
| `127.0.0.1:4318` and `127.0.0.1:4317` | every process of the host | the intake over HTTP and gRPC |

- **The page follows the role**: `porelo-telemetry-readers.service` keeps the accounts of the group
  `porelo-host-admins`, which the organization's follow fills, as an access list on the page's socket. It runs after
  every follow, at every start of the socket and at the end of `up`. A change ends every open page and holds at once for
  SSH sessions that stand already, so nobody has to sign in again.
- **Root alone reads** before the first follow, while the host has no Machine Admin, and whenever that unit fails. It
  then stands as failed, and the next run that succeeds opens the page again.
- **Not through the stores' files either**: a member of the group `libvirt` could read them through the system's
  libvirt, so nobody but an administrator of the host belongs in it.
- **Nothing listens on another address**, and the stores and Grafana listen on no port of the host at all. systemd
  holds the sockets and hands each connection to the account's own.
- **Whoever reads is a viewer**: there is no login, no administrator and no way to change a dashboard or a source.
- **A viewer's question reaches a store's whole read interface**, and one of its addresses asks the store to stop. It
  is back within seconds and keeps what it had.
- **Tempo's own switches are out of reach**: the page asks it under a path of its own, where its answers alone stand.
- **A forge job reaches none of it**: jobs run in a network of their own.

## What is kept

The collector is the one way to the stores, and everything passes its whole filter:

1. **Keys**: only the attributes of `roles/telemetry/files/attribute-keys.txt` pass, on spans, their events, resources,
   measures and log lines. Every other key is dropped without a word.
2. **Tokens**: the known shapes (GitHub, GitLab, model providers, JSON web tokens, Matrix, `Bearer` and `Basic`
   headers and others, listed in `roles/telemetry/vars/main.yml`) are masked with `****` in every value, name, status
   text, unit, description and log line.
3. **Plain values alone**: a list, a map and a trace state are dropped, since no mask reaches into them.
4. **A filter that fails** refuses the data rather than letting it through unmasked.

**What it cannot do:** a token without a shape of its own, as Forgejo's 40 hexadecimal digits are, reads like any
checksum and is not masked. So no part puts a credential, a request's text or a person's text anywhere in its data.

### Rules for every part that sends

1. **A key or measure goes into the lists first**; each part's own test compares its names with a copy of them.
2. **The collector judges keys, not what stands in them.** A name an agent chose is sent only when the server's list
   or the grant holds it, else as `unknown`.
3. **No attribute on a span's link**: the collector can neither check nor mask it.
4. **No text of a request, a user or an error** in a span's name or status message.
5. **A process that keeps running** sends its measures as running totals with `service.instance.id`, since a host runs
   one porelod for each person. A short process sends only what it added (delta), without that key; the collector adds
   those up.
6. **The unit is part of a measure's name in Prometheus**: a gauge with unit `1` ends in `_ratio`, so a count has a unit
   such as `{request}`.
7. **An attribute's value is a text or a number.**
8. **A measure in seconds takes the steps** 0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10, 30,
   60 and 300: a call longer than the highest step reads as that step. `sluice.judge.duration` alone has steps in
   milliseconds.

### Who sets which key

| Keys | Set by |
|---|---|
| `service.name`, `service.version`, `service.instance.id`, `telemetry.sdk.*` | every part, on its resource |
| `host.name` | the window |
| `error.type` | every part, on a failed span |
| `http.request.method`, `url.template`, `http.response.status_code`, `server.address`, `server.port`, `http.request.body.size`, `http.response.body.size`, `http.request.resend_count`, `porelo.target`, `porelo.http.tries`, `porelo.http.queued_seconds`, `porelo.http.held_seconds`, `porelo.http.retry_after_seconds`, `porelo.ratelimit.remaining` | the shared HTTP building block's observer, for every outgoing request |
| `porelo.repository`, `porelo.board`, `porelo.graphql.operation`, `porelo.graphql.cost` | the forge clients; the first two also the planner, `porelo.board` and `porelo.graphql.cost` also the adapters' cache |
| `http.route` | the server span of the planner, and the measure `http.server.request.duration` |
| `rpc.system`, `rpc.service`, `rpc.method`, `porelo.call.outcome` | porelod, the planner, porelo-mcp and the window, for calls between Porelo's parts |
| `porelo.command`, `process.executable.name`, `process.exit.code` | the command line, porelod's started programs, the Matrix transport |
| `porelo.task` | porelod, the task's gateway, porelo-mcp; on spans only, never on a measure |
| `mcp.method.name`, `gen_ai.tool.name` | the task's gateway, porelo-mcp |
| `network.transport`, `porelo.mcp.mode` | porelo-mcp |
| `porelo.planner.*` | the planner |
| `porelo.cache.*` | the issue trackers' adapters |
| `porelo.action`, `porelo.window.page` | the window |
| `sluice.outcome` | the message filter |

`roles/telemetry/files/metric-names.txt` lists each measure with its unit and kind; the dashboards ask for these alone.
