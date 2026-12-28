# The host playbook

The Ansible collection `porelo.host` turns a server of your own, or one rented by the hour, into a Porelo host and
gives it back.

- **Run from Porelo's interface**: its `host up` and `host down` run the collection on the server itself.
- **Everything a host carries**: Porelo, its agents, a forge for task work, a VM pool and a Matrix homeserver where
  the host's settings ask for them, and a page that shows where Porelo's time goes.
- **People and projects follow the organization**: the host admits whom its organization names and carries its
  projects.
- **Given back without loss**: `down` refuses while a project's work is not at its central forge or someone still
  holds a membership.

For example, on the server, with an inventory naming the host and its network:

    all:
      hosts:
        localhost:
      vars:
        porelo_host_inventory_version: 3
        porelo_host_installation: host
        porelo_host_name: alpha
        porelo_host_features: [matrix, filter, forge]

    ANSIBLE_STDOUT_CALLBACK=porelo.host.lines ansible-playbook -c local -i inventory.yml porelo.host.up

**Installing.** The server runs Ubuntu 26.04 with the `ansible-core` Ubuntu carries (2.20; the collection needs 2.19
or newer); the person's computer needs only ssh. The collection is installed from the tarball a release attaches,

    ansible-galaxy collection install porelo-host-<version>.tar.gz

and every push to `main` that builds also publishes one as a snapshot on the pre-release `snapshot`,
`https://github.com/porelo-ai/porelo-host/releases/download/snapshot/`: `porelo-host-<version>.<run>.tar.gz`, its
`SHA256SUMS` over the newest five, and `latest.json` naming the newest file, its `sha256` and its `commit`;
`build/check-snapshot.py <directory>` checks the three agree. The collection follows Porelo in the version of its own
(`0.5.14-snapshot`, Porelo 0.5.0 with its host program 0.5.1, a snapshot until Porelo releases it; from the snapshots
channel the newest of both unless the inventory names versions).

**How it works.** `up` checks the machine once, read-only, then installs packages, the SSH policy, a firewall, Porelo
from its signed repository and the pinned host program, and then the forge, the VM pool and the homeserver; a second
`up` changes only what differs. `down` refuses while work or memberships remain, then takes those services off and
leaves the firewall on. What keeps a guarantee stays Porelo's: the playbooks call the packaged host program and
Porelo's own commands. Each part has a page of its own:

- [Up and down](lifecycle.md): every step of both playbooks, the resource bounds and running a role alone.
- [The local forge](local-forge.md): task branches and independent builds up to the person's merge and gathered-push
  decisions.
- [SSH access](ssh.md): the key source, revocation input and Unix socket permissions.
- [Matrix access](matrix.md): the shared homeserver, reached through the Matrix transport's Unix socket gate, with no
  host registration token.
- [Telemetry](telemetry.md): the traces, measures and log lines a host keeps, who reads them and what is filtered out.
- [What a program reads](lines.md): the JSON lines of a run and the waiting stop.
- [Which server for what](machines.md): the CPUs, memory and disk to rent, by people, agents, Forgejo and VMs.
