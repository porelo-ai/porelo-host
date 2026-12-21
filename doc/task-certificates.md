# Task certificates and host tokens

The host program accepts a task certificate through `sudo porelo-host task start <task>`, records it, and answers the
task's forge token. Porelo's task start is the consumer.

## What the host checks

- **Input:** standard input is bounded at 16 KiB and contains one Ed25519 SSH user certificate.
- **Task name:** it matches `[a-z0-9][a-z0-9._-]{0,63}`.
- **Signature:** OpenSSH reads the certificate from a private temporary file and verifies its signature.
- **Signer:** its signing CA must be the calling person's current, unrevoked key in
  `/etc/porelo-host/organization/applied.json`.
- **Principal:** its one principal is `task:<project>:<task>`, with `default` for a task without a project.
- **Validity:** it must include the current time and have a finite end.
- **Project:** it must be one the person is a member of on this host.

## Porelo's own check

Before anything is recorded, Porelo judges the same certificate by its own rules, given the certificate on stdin:

    porelo task check-certificate --task <task> --login <login> --keys <file> --krl <file> --json

- **Where it runs:** in a throwaway systemd unit with a dynamic user, no network and no home.
- **Its only files:** the person's key in force and the host's KRL, staged under `/run/porelo-host/sync` and removed
  afterwards.
- **What it checks:** the key id `porelo task <task> by <login>`, the one principal, the five default extensions,
  no critical option, and the validity bound of the start.
- **The release field:** beside the five default extensions a certificate may carry the field `release@porelo`, which
  names what a key certified ahead was released for; a certificate without it is accepted as before, one whose field
  cannot be read is refused, and so is any other extension. The field's form is Porelo's.
- **A refusal** is shown on stderr and refuses the task.
- **An answer for another task key, signer or project** than the host read is refused with exit 69.

## The record

The certificate is recorded once in `/var/lib/porelo-host/tasks/<login>/<project>/<task>.json`, the project taken from
its principal, owned by root with mode 0600 inside mode 0700 directories.

- An uncertified start in test mode is recorded under the project `default`.
- One person's tasks of one name in two projects keep two records and two tokens.
- The record includes its canonical certificate line, task key fingerprint, signer, principals, key ID and validity.
  The certificate comment is discarded.
- Another certificate cannot replace the record, and a fingerprint cannot name two tasks.
- Retrying the same certificate replaces the token for that task.
- When the forge's token cannot be made, the record this start wrote is taken away again; one that was there before
  stays.
- A record of the older layout, `tasks/<login>/<task>.json` with the token `porelo-task-<task>`, is still listed,
  shown, swept and ended, and never moved.

## The branch a task goes on in

`porelo-host task start <task> --goes-on-in porelo/<name>` starts a task that goes on in the branch of an ended one, as
when its pull request is still open. The option is given at most once. The record keeps the branch in `goes_on_in`, also
once the task has ended, and `task show` answers it. Until the task ends, its person's account may push that branch, and
none of the new task's own name.

The start is refused with exit 65 and one line on stderr, before anything is recorded, unless:

- an ended task of the same person in the same project had that name, and every recorded task of that name in the
  project, ended or live, is that person's;
- no live task of the project has that name, whoever's it is, since the branch names no person. A task whose certificate
  expired is live until `task end` ended it, and one started without a certificate stays live after it;
- no other live record of the project names that branch.

While a live record names `porelo/<name>`, no task called `<name>` starts in the project. The same certificate sent
again is refused when the branch differs: another one, one where it had none, or none where it had one. Both exit 65.
An option that is no `porelo/<name>`, names the new task's own branch or is given twice exits 64.

## The task's token

- **With Forgejo**, a successful start answers the task's token alone on stdout, with no newline. The consumer must
  capture this answer directly in the host gate, outside the task container; never display or log it. The helper
  writes no token file.
- **Without Forgejo** it records the certificate and answers no token.
- **Its name** is `porelo-task-<project>_<task>`.
- **Its owner and scopes:** task tokens belong to `porelo-<login>`, have distinct names and use `write:repository` and
  `read:package`, the latter so a task resolves its project's snapshots.
- **Porelo's task start** keeps the answered token in the task's vault entry for its gate, which pushes as
  `porelo-<login>` on the host's loopback. The host keeps no lasting gate token.

## Commands

| Command | Does |
| --- | --- |
| `sudo porelo-host task start <task> [--goes-on-in porelo/<name>]` | checks, records and answers the task's token, as above |
| `sudo porelo-host task end <project> <task>` | deletes only that project's task token and keeps the certificate record, marked ended |
| `sudo porelo-host task show <fingerprint>` | answers the JSON record to any unlocked admitted person, or root; missing records are refused |
| `porelo-host task sweep` | root's daily deletion of tokens whose recorded certificates have expired |
| `sudo porelo-host forge issue-token` | answers the person's own token, replacing the ones before |
| `sudo porelo-host forge lend-token` | answers a lend for one of Porelo's commands |

Other non-token answers are JSON lines, and refusals go to stderr with nonzero status.

## The daily sweep

The daily persistent `porelo-host-task-sweep.timer` runs root's `porelo-host task sweep`, deleting tokens whose
recorded certificates have expired.

- It skips hosts without `forge.conf`.
- One person's API failure does not prevent the remaining deletions; any failure still returns nonzero.
- Expiration cleanup can lag until the daily sweep runs.

## The person's token and lends

Admission creates the person's forge users without tokens.

- **`sudo porelo-host forge issue-token`** replaces all tokens of the calling person's forge login but its lends
  younger than a day, and answers one token alone on stdout: the person's token, which their vault keeps as the
  credential `host-<forge>-person`, held by the person for the host forge's address `http://127.0.0.1:<git_port>/`.
- **`sudo porelo-host forge lend-token`** makes a lend beside it, a token for one of Porelo's commands named
  `porelo-host-lend-<UTC time>-<uuid>`, deletes only the login's lends a day old or older, and answers it the same way.
- **A lend left over** until then reaches no more than the person's own token, of the same login and scopes, and lies
  in no file. So Porelo's gate commands and task starts leave the vault's token valid, and two commands at once each
  keep their own.
- **Its scopes** are `write:repository`, `write:issue`, `write:organization` and `read:user`; organization and user
  access support the person's own forge calls.
- **Who asks for which:** the person's own tools take their token from `sudo -n porelo-host forge issue-token`, which
  replaces the one before; Porelo's own commands on the host's forge ask `sudo -n porelo-host forge lend-token` for a
  lend.
- The collection installs no push wrapper or vault token wrapper, and no stop waits for an identity's token.

## What a scope does not restrict

- The existing token-generation command supplies API scopes with no repository or organization selector.
- Repository write and package read reach every organization whose teams name that forge identity, a task of the
  default project's too.
- The gate must restrict use to the project and repository certified for the task; a token scope alone does not
  provide that gate restriction.
- The pinned server's additional token restriction options remain unverified.

## Revocation

- **Lock, the last membership's removal, purge and revocation** delete every token.
- **Organization revocation** locks the account, ends its sessions and deletes every token of the person's forge
  users after recording the applied state. An API failure is reported and the next organization intake retries it.
- **A failed service revocation** leaves the local record locked, so a follow cannot restore host access.
- Lock, last-membership removal and purge retain their all-token revocation paths.
- Lock and purge remove legacy token delivery directories without following links.

## Test mode

A measuring or test host has no person who could certify a task. For such a host alone, root sets test switches.

### The file

- The person entry of the `porelo` role writes `porelo_host_test_switches` to `/etc/porelo-host/test-mode.json`, and
  `down` always takes it away.
- The file is a regular file owned by root, mode 0600, holding `{"v": 1, "switches": [...], "why": "..."}`.
- `switches` is an open set: the host program acts only on the names it knows. The role refuses a name the host
  program does not know.
- A file that is missing, of another `v`, unreadable, a link or not root's means no switch at all.
- While a switch is on, `up` says it on a note line of its own, `TEST MODE`.

### The switches

A person asks for the switches with `sudo porelo-host test-switches --json`, which answers `{"switches": [...]}`.

- **`start-uncertified`**, the first switch: while it is on, `porelo-host task start <task>` with an empty standard
  input starts the task without a certificate. Porelo warns and asks first, and `--yes` answers for it.
- Without the switch, the host refuses such a start with 65, whatever Porelo asks. The host program's side is
  Porelo's.
- The measuring role sets `start-uncertified` in its own inventory only, so its throwaway developers start their stub
  tasks; it writes no person record.
