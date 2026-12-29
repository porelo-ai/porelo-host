# What a program reads from a run

`host up` and `host down`, porelo-frontend's command, run this collection's playbooks on the host with

    ANSIBLE_STDOUT_CALLBACK=porelo.host.lines ansible-playbook -c local -i <inventory> porelo.host.up

and read the run from its standard output, one JSON object per line, in place of Ansible's text. Every line also
carries `at`, the machine's UTC time with milliseconds, `"at": "2026-01-31T08:06:00.123Z"`; the examples leave it out.

## A step's lines

A task's start, then its end, each naming the play and the task:

    {"v": 1, "play": "<play>", "task": "<task>", "state": "started", "msg": ""}
    {"v": 1, "play": "<play>", "task": "<task>", "state": "ok|changed|skipped|failed", "msg": "<words>"}

- **A handler's lines** are a task's.
- **A meta task**, such as `meta: flush_handlers`, writes no line, since Ansible reports no end for it.

## A described step

A task of the playbook carries its words and usual duration in its own variables:

    vars:
      porelo_host_step:
        text: Installing Porelo
        seconds: 90
        part: setup

Its start adds the fields, read as written, without templating:

    {"v": 1, "play": "<play>", "task": "<task>", "state": "started", "msg": "", "text": "Installing Porelo", "seconds": 90, "part": "setup"}

| Field | Form | When invalid or missing |
|---|---|---|
| `text` | a string | all three fields are left out |
| `seconds` | a non-negative integer, never a boolean | it is left out |
| `part` | a string: `setup`, or the feature the step belongs to | it is left out |

A step under a false `when` is not announced: its `started` line carries none of the three. A task without its own
block, including a role's inner task, keeps its usual line. A reader tells a step from an inner task by `text` being
there; inner tasks belong to the step before them.

A step that only includes a role ends for Ansible before the role's tasks run, so its own `ok` line is not its end. A
line of its own says it, when the next step starts or the playbook ends:

    {"v": 1, "state": "step", "task": "<task>", "result": "done|skipped|failed"}

## A step's output

Through [the installation's root entry](installation.md#the-root-entry) each package dpkg unpacks, sets up or removes
during a step is one line, read from dpkg's log, so a long step shows that it moves:

    {"v": 1, "state": "output", "task": "<the step's task>", "text": "configure podman"}

A command's own output is never given but after a failure, since it could hold a secret.

## The run ahead

Before the first task starts, one line lists every described step of all the playbook's plays, in play and task order:

    {"v": 1, "state": "plan", "steps": [{"task": "<task>", "text": "Installing Porelo", "seconds": 90, "part": "setup"}]}

- **`task`** is the name its `started` line carries. The fields follow the same rules as a start.
- **A step under a false `when` is left out**, decided with Ansible's conditions and the run's inventory, play, task
  and extra variables before the first task runs.
- **A condition Ansible cannot decide yet** leaves the step listed with `"when": true`, such as one that needs a value
  a later task supplies.
- **A playbook without described steps** gives no plan line. If every described step is left out, `steps` is empty.
- **`up`'s two plays share one plan**, including the steps after the person's stop.
- **Through the root entry** the plan is the call's own: the steps of what it changes, the entry's own among them, and
  no others; each ends in its `step` line when the run ends with 0.
- **A resumed `up`** runs from the top and ends what is done quickly, so the total duration is an upper bound.

## A note for the person

A step that settles something the person should know, which the run's inventory did not name, says it in one line
of its own, after that step's end:

    {"v": 1, "state": "note", "msg": "<words>"}

- **A note never changes the run's outcome**: the run goes on, and its end and exit stand as without it.
- **It may come at any point of a run**, any number of times, and carries `msg` alone; a reader shows each one
  with the run's result. Today `up` says which version it took where none was named, and the installation's root
  entry says when its change waits for another one to end.

## A failed step's words

A failed step's `msg` carries, after Ansible's words, the command's own words (stderr, else stdout), and for a loop
each failed item's by its label.

| What | Bound |
|---|---|
| Each command's words | their last 1000 characters, with a leading "…" when cut |
| Each loop entry, label and words together | at most 1000 characters (see below) |
| The whole `msg` | at most 4000 characters |

In a loop entry, long labels are shortened and words retain their tail with a leading "…". Within the 4000
characters, a single result keeps the command's words and shortens Ansible's message to the space
left; a loop counts any omitted items. `no_log` hides as before.

## Ignored, unreachable and hidden

- **A failure a task ignores** ends as `ok`, its `msg` beginning with "failed and ignored".
- **A host Ansible cannot reach** ends the task as `failed`, its `msg` beginning with "unreachable".
- **A task with `no_log`** never has its message written: Ansible hides it before the callback sees it, and the
  callback writes "hidden, the task has no_log" where it can tell.

## The stop

`up`'s second play begins with a stop for what only the person can give. When the fact `porelo_host_needs` names
something missing, it stops with one line in place of a failure:

    {"v": 1, "state": "waiting", "needs": ["vault-new", "keys"]}

- **Exit code.** `ansible-playbook` itself exits 2 on a waiting stop, as on any failure, so a program tells the stop
  from a failure by this line, never by the exit code.
- **Going on.** A second `up` after the person's step runs both plays from the top; what is done is done, so it goes
  on where it stopped.
- **At present.** No role of the collection adds a need: `up` prepares the host with no project and no person, so it
  runs through without this line.

## The lines kept in a file

A run whose environment names a file in `PORELO_HOST_LINES_FILE` writes every line there too, as it writes it to
standard output, so a run started as a unit can be followed again from its first line after the connection is lost.
On a host and under [the installation's root entry](installation.md#the-root-entry) the place is
`/var/lib/porelo-host/runs/<run>.lines`, in a directory `root:sudo 2750`: the file is made new, `0640`, so root writes
it and the machine's administrators read it, and no other account. A name that stands already, a link among them, or
a directory that is not the run's account's, that its group or another account may write, or that another account may
enter stops the run before its first line and names the file; an earlier run's lines are never written over. A write
that fails later is said on standard error, and the file is then incomplete. Without the variable no file is written.

## The version

`v` is the contract's version. An added field or state keeps it; a field that changes or goes away raises it. A reader
skips a `state` it does not know, as it skips a field.

## The check before an installation

`roles/check/files/porelo-host-check` answers one JSON object on standard output, with no lines:

    {"v": 1, "ok": <bool>, "complete": <bool>, "findings": [
        {"id": "<stable>", "state": "pass|fail|warn|unknown", "found": <value>, "unit": "<unit or null>",
         "asked": <value>, "do": "<words, empty on a pass>"}]}

- **`complete`** says whether the check ran to its end.
- **`unknown` is what could not be known here, and no one reads it as passed.**

| Exit | Meaning |
|---|---|
| 0 | nothing fails and it ran to its end |
| 1 | otherwise |
| 2 | it could not run at all, with `findings` empty |

`up`'s first task runs the same code and stops with every `fail`, in one line of the usual kind. A login that cannot
run it, or a root still closed by an image's `command=` line, is the interface's own to tell from the login's exit and
output.
