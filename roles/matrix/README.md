# Role `matrix`

The host's shared Matrix homeserver: `porelo-matrix-homeserver` and `porelo-message-transport-matrix` installed from
Porelo's apt repository and run under an account of its own (`porelo-matrix`) with linger, subordinate UID and GID
ranges, and delegated cgroup controllers checked by `porelo.host.base`'s `controllers` entry point. Nothing of a person
or project reaches this role.

The system socket `/run/porelo-matrix/client.sock` belongs to `matrix_account:porelo-people`, mode `0660`, in a
`0755` directory. Each connection starts `/usr/libexec/porelo/adapters/matrix/adapter gate` as `matrix_account`, with
the connected socket on standard input and `NoNewPrivileges=yes`. The gate program belongs to the transport package.
Task containers must never receive this socket: its peer credentials would identify the person running the container.

`porelo/matrix/homeserver.conf` in the config folder is private (`0600` inside `0700` directories). The role sets
`PORELO_MATRIX_GATE=1`, in which the transport's unit starts Tuwunel on
`$XDG_RUNTIME_DIR/porelo-matrix-gate/homeserver.sock` (mode `600`), with nothing behind its loopback port, removes
the TLS settings, and keeps `PORELO_MATRIX_SERVER_NAME` equal to `matrix_name`. The transport's unit makes the
private `0700` socket directory at each start. After installing the homeserver package, the role runs
`matrix_transport_command gate --prepare` as `matrix_account` before starting the homeserver. A private
`gate.prepared` marker records successful preparation, so later runs do not repeat it.

The role removes its old TLS files and the old host admin token. It neither publishes a TCP address nor issues
machine tokens. Project sync writes the gate's authorization files as described in [Matrix access](../../doc/matrix.md).
`tasks_from: down` stops and removes the gate units and admins files, stops and disables the homeserver, removes
its containers and database volume, disables linger, stops its user manager, and deletes its account and home.

On a local installation (`porelo_host_installation: local`) the role reads the machine's name rather than setting
it, and after the gate gives the person's login (`porelo_host_person`) its Matrix port, as
[Up and down](../../doc/lifecycle.md#a-local-installation) says: the drop-in
`porelo-matrix-client@<login>.socket.d/porelo-host.conf` on the transport's template socket, listening on
`127.0.0.1` and `::1`, then `/etc/porelo-host/local.json`. `tasks_from: down` takes both away first, also when the
Matrix feature is removed alone. The transport's package must ship the template pair `porelo-matrix-client@.socket`
and `porelo-matrix-client@.service`.

With `matrix_standing` the role puts the gate over a homeserver that already runs in the person's account, named by
`matrix_account`: it makes no account, calls `gate --prepare --adopt` before and after the restart into gate mode, and
`tasks_from: down` takes the gate off again and leaves the homeserver, its data and the account.

## Requirements

Ubuntu 26.04, run as root on the host itself (`-c local`), after Porelo's apt repository is configured. The installed
transport must provide `gate`, `gate --prepare`, `expel <login>` and `describe`, whose `sockets` names the one socket
the host's summary forwards to.

## Variables

| Variable | Default | What it is |
|---|---|---|
| `matrix_account` | `porelo-matrix` | The account the host's Matrix homeserver runs as. |
| `matrix_name` | `matrix.{{ porelo_host_name }}.porelo.internal` | The homeserver's server name. |
| `matrix_transport_command` | `/usr/libexec/porelo/adapters/matrix/adapter` | The transport command used for gate preparation and for its `describe`, whose socket the host's summary names. The gate unit runs the adapter at its package's fixed path. |
| `matrix_client_port` | `8448` | The port a person's machine forwards to the gate's socket, named in the host's summary. |
| `matrix_standing` | `false` | Whether the homeserver stood in `matrix_account` before Porelo. |
| `matrix_standing_enabled` | `true` | Whether its unit was enabled before; a removal restores that. |
| `matrix_standing_running` | `true` | Whether it ran before; a removal restores that. |
| `matrix_standing_linger` | `true` | Whether the account had linger before; a removal restores that. |

## License

GPL-3.0-or-later.
