# porelo-host

<img src="doc/images/crazy-chicken.svg" width="350" alt="Crazy chicken - just hatched">

> **Crazy chicken - just hatched.** Interfaces, formats and even the purpose may change any day. Use it only to try ideas, never to build on.

## What it is

This Ansible collection turns a server of your own, or one rented by the hour, into a Porelo host and gives it back.

- **Run from Porelo's interface**: its `host up` and `host down` run the collection on the server itself.
- **Everything a host carries**: Porelo, every published agent, a forge for task work, a VM pool and a Matrix
  homeserver where the host's settings ask for them.
- **People and projects follow the organization**: the host admits whom its organization names and carries its
  projects.
- **Given back without loss**: `down` refuses while a project's work is not at its central forge or someone still
  holds a membership, and copies nothing off.

For example, on the server, with an inventory naming the host and its network:

```yaml
all:
    hosts:
        localhost:
    vars:
        porelo_host_inventory_version: 3
        porelo_host_installation: host
        porelo_host_name: alpha
        porelo_host_features: [matrix, filter, forge]
```

```sh
ANSIBLE_STDOUT_CALLBACK=porelo.host.lines ansible-playbook -c local -i inventory.yml porelo.host.up
```

## Installing

The server runs Ubuntu 26.04 with the `ansible-core` Ubuntu carries (2.20; the collection needs 2.19 or newer); the
person's computer needs only ssh. The collection is installed from the tarball a release attaches:

```sh
ansible-galaxy collection install porelo-host-<version>.tar.gz
```

Which Porelo version it installs, and the snapshot every build of `main` publishes, are in the
[overview](doc/index.md).

## How it works

`up` prepares the host once with no project and no person - packages, SSH, the firewall, Porelo and its account, the
host program, every published agent, the forge, the VM pool and the homeserver where the host asks for them - and
starts the host's follow of its organization, which admits people and carries projects. `down` refuses while a
project's work is not at its central forge or a person still holds a membership, then takes the forge, the homeserver
and the VM pool off. What keeps a guarantee stays Porelo's: the playbooks call the packaged host program and Porelo's
own commands.

[Up and down](doc/lifecycle.md) gives every step, the resource bounds and how to run a role alone. The
[local forge](doc/local-forge.md) explains how task work is built and accepted locally, and which steps toward central
publication remain unbuilt.

**Documentation: [porelo-ai.github.io](https://porelo-ai.github.io)**, all of Porelo's documentation in one site.

[Contributing](CONTRIBUTING.md), and [reporting a vulnerability](SECURITY.md).
