# telemetry

The host's own store for the traces, measures and log lines of Porelo's parts, with a page that shows them: five
containers in one pod without a network, under an account of their own, behind sockets systemd holds.
[Telemetry](../../doc/telemetry.md) says who reaches what, what is kept and what every part that sends must hold to.

- **`tasks_from: main`**, part of `up` on a host, brings in the images, writes the settings and units, opens the
  sockets and waits until the page reaches each store and the intake takes data.
- **`tasks_from: down`**, part of `down`, removes all of it, the account with what was kept included.
- **`tasks_from: local`**, the playbook `porelo.host.telemetry_local`, runs or removes the same in one container on a
  developer's own machine, as that person and without root.

## Its files

| File | What it holds |
|---|---|
| `files/attribute-keys.txt` | every attribute key that is kept, one a line |
| `files/metric-names.txt` | every measure with its unit and kind |
| `files/dashboards/` | the four dashboards |
| `files/*.yaml` | the stores' settings and Grafana's sources, the same on a host and a developer's machine |
| `vars/main.yml` | the pinned images, the containers with their memory, and the token shapes that are masked |

What the containers' slice holds them to together is the `telemetry` part in `roles/check/files/limits.json`, which the
check, the forge and the VM pool take off the host; a test holds the two equal.

## Requirements

Ubuntu 26.04, run as root on the host itself (`-c local`) after `porelo.host.base`, which installs podman and provides
`tasks_from: image` and `controllers`. `local` needs rootless podman and a user manager.

## Variables

| Variable | Default | What it is |
|---|---|---|
| `telemetry_account` | `porelo-telemetry` | The account all five containers run as. |
| `telemetry_web_socket` | `/run/porelo-telemetry/grafana.sock` | The page's socket for the Machine Admins. |
| `telemetry_intake_socket` | `/run/porelo-telemetry/otlp.sock` | The intake's socket for `porelo-people`. |
| `telemetry_web_port` | `3310` | The port a person's machine forwards to the page. |
| `telemetry_intake_port` | `3311` | The port a person's machine forwards to the intake. |
| `telemetry_local_state` | `present` | `local` alone: `absent` takes it off with its data. |
| `telemetry_local_web_port` | `3300` | `local` alone: the page's port on `127.0.0.1`. |

## Behaviour

**Idempotent**: a second run changes nothing. **Check mode** is not tested. **Rollback** is `tasks_from: down`, which
keeps nothing.

## License

GPL-3.0-or-later.
