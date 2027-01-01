# build

What builds and checks the collection; none of it ships. `pom.xml` builds nothing: it names the shared build tools, so
`../mvnw` takes them from Central by version for the documents' checks. `tools-image` pins the Ansible tools' image by
digest, and `tools.sh` runs a tool from it on this checkout, through podman, which loads the image from an archive
(`HOST_TOOLS_IMAGES`, fetched from its registry and then Artifactory where it is not there) when it lacks it, or
directly with `HOST_TOOLS_IN_IMAGE=1` inside that image, as a Porelo task built from `../porelo.yml` is;
`check-tarball.sh` refuses a collection tarball that holds anything the collection does not ship; `molecule.sh` runs
the Molecule scenario on a VM it makes and deletes, from the cloud image `test-image` pins, fetched by its digest with
Artifactory second. `sanity.sh` runs `ansible-test sanity` offline on a copy of the collection, in an image
`sanity/Containerfile` builds, never pulling, on the tools image `tools.sh --fetch-only` puts into podman from its
archive, with the wheels `sanity/requirements.txt` takes by hash. `ansible-lint.yml` is ansible-lint's settings;
`yamllint-ansible.yml` holds the collection's Ansible YAML to two spaces and `yamllint.yml` every other YAML file to
four, as `.editorconfig` splits them.

`porelo-vm` is the development VM tool shared by `molecule.sh` and `rehearse-move.sh`. It stays in `build/`, outside
the collection tarball, and no host role installs it. The pool VM's give-back script remains in its role.

`stage-packages.sh` requires `PORELO_HOST_DEB`, stages it with `PORELO_HOST_PACKAGES`, rejects conflicting package
identities and records exact versions and checksums. Molecule and the move rehearsal copy this set before the first
up; remote package directories are keyed by its manifest to prevent old artifacts from being reused.

`fetch-host-deb.sh <directory>` fetches the newest published `porelo-host` not below the role's floor, with `porelo` and
`porelo-client` of the same version and the newest `porelo-providers`, from Porelo's repository, signed by the key with
the role's pinned digest and fingerprint, for a Molecule run with no local hand-over, as GitHub's runner has none; it
prints the `porelo-host` package for `PORELO_HOST_DEB`.

`build-collection-deb.py <collection.tar.gz> <output-directory>`, run through `tools.sh`, builds
`porelo-host-collection` as a Debian archive, without installing it. It writes the list of the playbooks' steps the entry
plans with. It reads the version from the tarball's manifest, maps `-snapshot` to Debian's `~snapshot`, rejects links
and paths outside the collection, and gives every payload member root ownership. The package adds the fixed
installation entry and its polkit action from `../packages/porelo-host-collection/`. A release attaches the Debian
package beside the tarball, with its digest in `SHA256SUMS`. With `--installed 0.5.14~snapshot.75`, the numbered
snapshot a machine holds, it builds a hand-over `0.5.14~snapshot.75+local.<UTC stamp>`: dpkg installs it over that
snapshot, and the channel's next one over it. The Build and the release call it without.
