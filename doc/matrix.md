# Matrix access

The host's shared homeserver runs as `porelo-matrix`. The Matrix transport package supplies the gate program; the
collection installs its system socket and service units.

## The gate socket

| What | Value |
|---|---|
| Socket | `/run/porelo-matrix/client.sock` |
| Owner | `porelo-matrix:porelo-people`, mode `0660` |
| Directory | mode `0755` |

Every accepted connection starts `/usr/libexec/porelo/transports/porelo-message-transport-matrix gate` as
`porelo-matrix`, with the connected socket on standard input.
The gate authenticates the connecting login through Unix peer credentials.

**Task containers must never receive `client.sock` or its containing directory.** A container's connection would be
identified as its person's connection. The collection adds no mount for this socket.

## The homeserver's listener

- **Listener**: `$XDG_RUNTIME_DIR/porelo-matrix-gate/homeserver.sock`, mode `0600`, in a `0700` directory owned by
  `porelo-matrix`.
- **Configuration**: the role writes `PORELO_MATRIX_GATE=1` into its private `homeserver.conf`, in which the
  transport's unit starts Tuwunel there, with nothing behind its loopback port, and makes the directory at each start.
- **Service environment**: gate services receive the service account's `XDG_RUNTIME_DIR` explicitly and start after
  its user manager.

## Preparation

1. The role removes the TLS settings and runs `gate --prepare` after package installation and before starting the
   homeserver.
2. It runs it once more after the homeserver answers, until `gate --prepare` reports `"administrator": true` and the
   gate holds its admin token.
3. Only then is the preparation recorded in a private `gate.prepared` file.

## Rooms at each follow

- **Keeping a room.** Each follow runs `keep-room --project <project> --persons <logins>` as `porelo-matrix` with the
  unlocked members. It publishes the answered room in the project's member-readable file.
- **A project leaving.** `keep-room` first removes its members; after forge removal succeeds,
  `drop-room --project <project>` drops the room.
- **No admins file** is written.

| Exit | Effect |
|---|---|
| 75 | retried at the next follow |
| 78 | the room is left alone and named in status |

## Admission and purge

- **Admission** issues no Matrix machine or registration credential.
- **Purge** runs `/usr/libexec/porelo/transports/porelo-message-transport-matrix expel <login>` as `porelo-matrix`,
  including after an earlier lock.
- **The administrator's token.** Expel takes the homeserver administrator's token on its stdin alone, as
  `{"secrets":{"PORELO_MATRIX_ADMIN_TOKEN":"<token>"}}`. The helper reads it as `porelo-matrix` from the gate's
  `gate/admin-token` and refuses a missing, empty or multi-word token before expel starts.
- **A transport failure** stops removal without repeating captured output.
- **Deactivation** of the person's `@<login>` and task `@*.<login>` accounts is the transport's.

## Verification

The socket unit, preparation ordering and authorization publication have unit checks. On the test VM, with the
published transport and homeserver:

- a nonmember gets `EACCES`;
- the homeserver has no TCP listener;
- purge deactivates the person's and a task's account: each token that acted before the purge is refused after it.
