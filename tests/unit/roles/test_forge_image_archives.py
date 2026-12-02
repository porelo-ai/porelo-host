"""Keep the forge's pinned images loadable from archives: before the pull, and only the pinned digest."""

import hashlib
import io
import json
import os
import subprocess
import tarfile
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
ROLE = ROOT / "roles/forge"
FETCH = ROOT / ".github/actions/porelo-fetch"
NAME = "codeberg.org/forgejo/forgejo"
DIGEST = "1" * 64
IMAGE = f"{NAME}:17.0.0-rootless@sha256:{DIGEST}"


def tasks(name):
    return yaml.safe_load((ROLE / "tasks" / name).read_text())


def position(steps, predicate, what):
    found = [index for index, step in enumerate(steps) if predicate(step)]
    assert len(found) == 1, f"{what}: {len(found)} matches"
    return found[0]


def loads(image):
    return lambda step: step.get("vars", {}).get("__forge_archive_image") == "{{ " + image + " }}"


def named(text):
    return lambda step: text in step.get("name", "")


def test_each_pinned_image_is_loaded_before_podman_is_asked_and_before_the_pull():
    """Prevent a pull from a registry that is down when the image's archive is at hand."""
    for file, image, asked, pulled in (
        ("service.yml", "__forge_image", "Ask podman whether Forgejo's image", "Pull Forgejo's image"),
        ("runner.yml", "__forge_runner_image", "Ask podman whether the runner's image", "Pull the runner's image"),
        (
            "runner.yml",
            "__forge_runner_proxy_image",
            "Ask podman whether the runner's proxy image",
            "Pull the runner's proxy image",
        ),
    ):
        steps = tasks(file)
        load = position(steps, loads(image), f"the load of {image}")
        assert load < position(steps, named(asked), asked) < position(steps, named(pulled), pulled)
        assert steps[load]["ansible.builtin.include_tasks"] == "{{ role_path }}/tasks/image.yml"
        assert steps[load]["when"] == "forge_image_archives | length > 0"


def test_skopeo_comes_only_with_archives_and_before_the_first_load():
    """Prevent a host without archives getting a new package, and a load without skopeo."""
    steps = tasks("service.yml")
    install = position(steps, lambda step: step.get("ansible.builtin.apt", {}).get("name") == "skopeo", "skopeo")
    assert steps[install]["when"] == "forge_image_archives | length > 0"
    assert install < position(steps, loads("__forge_image"), "the load of Forgejo's image")


def test_a_host_keeps_its_archives_in_one_directory_unless_it_names_none():
    """Prevent a default that pulls from a registry which may be down, where an archive could have been fetched."""
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    spec = yaml.safe_load((ROLE / "meta/argument_specs.yml").read_text())
    own = yaml.safe_load((ROLE / "vars/main.yml").read_text())["__forge_image_archives_default"]
    assert own == "/var/cache/porelo-host/images"
    assert defaults["forge_image_archives"] == own
    assert spec["argument_specs"]["main"]["options"]["forge_image_archives"]["default"] == own


def test_the_digest_is_checked_before_podman_and_the_load_is_checked_after():
    """Prevent a wrong archive being loaded, and a load whose digest did not survive passing silently."""
    steps = tasks("image.yml")
    check = position(steps, named("Stop on an archive whose image is not the pinned one"), "the check")
    asked = position(steps, named("Ask podman whether the image is there already"), "the question")
    block = position(steps, lambda step: "always" in step, "the load")
    assert asked < check < block, "podman is asked first, so a host that has the image needs nothing else"
    inner = [step["name"] for step in steps[block]["block"]]
    assert inner.index("image | Load the image into the account's podman by its pinned digest") < inner.index(
        "image | Ask podman whether the loaded image answers to its pin"
    )


def archive(directory, digests, digest_name=DIGEST):
    """An OCI archive whose index names the given digests, filed under digest_name as the cache files it."""
    directory.mkdir(exist_ok=True)
    index = json.dumps(
        {
            "schemaVersion": 2,
            "manifests": [
                {"mediaType": "application/vnd.oci.image.index.v1+json", "digest": f"sha256:{d}", "size": 1}
                for d in digests
            ],
        }
    ).encode()
    with tarfile.open(directory / f"{digest_name}.tar", "w") as tar:
        for name, content in (("oci-layout", b'{"imageLayoutVersion": "1.0.0"}'), ("index.json", index)):
            entry = tarfile.TarInfo(name)
            entry.size = len(content)
            tar.addfile(entry, io.BytesIO(content))


def podman_log(state):
    return (state / "podman").read_text() if (state / "podman").exists() else ""


def fakes(tmp_path, there, image=IMAGE):
    """podman and skopeo that only record: the image is there when `there`, or once skopeo copied it."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    state = tmp_path / "state"
    state.mkdir()
    if there:
        (state / "loaded").touch()
    (bin_dir / "podman").write_text(
        # As the real one, `podman unshare <command>` runs the command inside the account's user namespace.
        f'#!/bin/sh\necho "$*" >> {state}/podman\n'
        f'if [ "$1" = unshare ]; then shift; exec "$@"; fi\n'
        f'[ -e {state}/loaded ] && [ "$*" = "image exists {image}" ]\n'
    )
    (bin_dir / "skopeo").write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" > {state}/skopeo\n'
        f'[ -f "${{4#oci-archive:}}" ] || exit 1\n[ -z "$LOADS" ] || touch {state}/loaded\n'
    )
    for tool in ("podman", "skopeo"):
        (bin_dir / tool).chmod(0o755)
    return bin_dir, state


def run(tmp_path, bin_dir, loads_image=True, image=IMAGE, **extra):
    return subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(HERE / "plays/image_archive.yml"),
            "-e",
            json.dumps(
                {
                    "ansible_become": False,
                    "forge_image_archives": str(tmp_path / "images"),
                    "__forge_archive_image": image,
                    "__porelo_host_fetch": str(FETCH),
                    **extra,
                }
            ),
        ],
        env=dict(
            os.environ,
            ANSIBLE_NOCOLOR="1",
            PATH=f"{bin_dir}:{os.environ['PATH']}",
            LOADS="yes" if loads_image else "",
        ),
        capture_output=True,
        text=True,
        check=False,
    )


def test_an_archive_of_another_digest_is_refused_before_podman_is_asked(tmp_path):
    """Prevent an archive filed under the pin but holding another image from being loaded."""
    archive(tmp_path / "images", ["2" * 64])
    bin_dir, state = fakes(tmp_path, there=False)
    done = run(tmp_path, bin_dir)
    output = done.stdout + done.stderr
    assert done.returncode != 0, output
    assert f"not the pinned sha256:{DIGEST}" in output and "2" * 64 in output
    assert "unshare" not in podman_log(state) and not (state / "skopeo").exists()


@pytest.mark.parametrize("writable", ["directory", "archive"])
def test_an_archive_another_account_can_write_is_refused_before_it_is_read(tmp_path, writable):
    """Prevent another account swapping the archive, or a link to a secret, between its check and root's copy."""
    archive(tmp_path / "images", [DIGEST])
    target = tmp_path / "images" if writable == "directory" else tmp_path / "images" / f"{DIGEST}.tar"
    target.chmod(target.stat().st_mode | 0o002)
    bin_dir, state = fakes(tmp_path, there=False)
    done = run(tmp_path, bin_dir)
    output = done.stdout + done.stderr
    assert done.returncode != 0, output
    assert "another account can write" in output, output
    assert "unshare" not in podman_log(state) and not (state / "skopeo").exists()


def test_an_archive_naming_several_images_is_refused(tmp_path):
    """Prevent skopeo choosing among images when only the pinned one may be loaded."""
    archive(tmp_path / "images", [DIGEST, "2" * 64])
    bin_dir, state = fakes(tmp_path, there=False)
    done = run(tmp_path, bin_dir)
    assert done.returncode != 0, done.stdout + done.stderr
    assert not (state / "skopeo").exists()


LAYER = b"the layer"


def real_archive(directory):
    """What a registry serves for one image, a manifest and its layer; returns the manifest's digest."""
    manifest = json.dumps({"schemaVersion": 2, "layers": [{"digest": "sha256:" + hashlib.sha256(LAYER).hexdigest()}]})
    directory.mkdir(exist_ok=True)
    (directory / "manifest.bin").write_bytes(manifest.encode())
    (directory / "layer.bin").write_bytes(LAYER)
    return hashlib.sha256(manifest.encode()).hexdigest()


def fetching_fakes(tmp_path, serving, image):
    """skopeo that serves the prepared image only from the sources named in `serving`, as inspect and as copy into a
    folder, and records every source asked; a sleep that waits for nothing, so the pinned rule's pauses cost no time."""
    bin_dir, state = fakes(tmp_path, there=False, image=image)
    served = tmp_path / "served"
    layer = hashlib.sha256(LAYER).hexdigest()
    (bin_dir / "skopeo").write_text(
        "#!/bin/sh\n"
        'for arg in "$@"; do case $arg in docker://*) from=${arg#docker://} ;; dir:*) dst=${arg#dir:} ;; esac; done\n'
        'if [ "$1" = inspect ] || [ -n "$from" ]; then\n'
        f'  [ "$1" != inspect ] || echo "$from" >> {state}/asked\n'
        f'  case " {" ".join(serving)} " in *" $from "*) ;; *) exit 1 ;; esac\n'
        f'  [ "$1" != inspect ] || {{ cat {served}/manifest.bin; exit 0; }}\n'
        f'  mkdir -p "$dst" && cp {served}/manifest.bin "$dst/manifest.json" && cp {served}/layer.bin "$dst/{layer}"\n'
        "  exit $?\n"
        "fi\n"
        f'printf "%s\\n" "$@" > {state}/skopeo\n[ -z "$LOADS" ] || touch {state}/loaded\n'
    )
    (bin_dir / "sleep").write_text("#!/bin/sh\n")
    (bin_dir / "sleep").chmod(0o755)
    return bin_dir, state


def test_a_missing_archive_is_fetched_from_the_registry_and_then_loaded(tmp_path):
    """Prevent a host whose images are not cached pulling from a registry the fetch could have bypassed."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [f"{NAME}@sha256:{digest}"], image)
    done = run(tmp_path, bin_dir, image=image)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "images" / f"{digest}.tar").is_file()
    assert (state / "asked").read_text().splitlines() == [f"{NAME}@sha256:{digest}"]
    assert (state / "skopeo").exists(), "the fetched archive is then loaded"


def test_a_registry_that_fails_gives_way_to_porelo_images_by_the_same_digest(tmp_path):
    """Prevent an up stopping on a registry that is down while porelo-images holds the image."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [f"fuinorg-porelo-images.jfrog.io/{NAME}@sha256:{digest}"], image)
    done = run(tmp_path, bin_dir, image=image)
    assert done.returncode == 0, done.stdout + done.stderr
    asked = (state / "asked").read_text().splitlines()
    assert (
        asked[0] == f"{NAME}@sha256:{digest}" and asked[-1] == f"fuinorg-porelo-images.jfrog.io/{NAME}@sha256:{digest}"
    )
    assert (tmp_path / "images" / f"{digest}.tar").is_file()


def test_an_image_served_by_neither_source_stops_the_up_naming_both(tmp_path):
    """Prevent a silent pull from a third place when both sources fail."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [], image)
    done = run(tmp_path, bin_dir, image=image)
    output = done.stdout + done.stderr
    assert done.returncode != 0, output
    assert "is served by neither" in output and "fuinorg-porelo-images.jfrog.io" in output
    assert "unshare" not in podman_log(state)


def test_the_pinned_archive_is_loaded_under_its_name_and_digest_and_its_copy_removed(tmp_path):
    """Prevent a load that keeps no repository digest, which the pull after it would not see."""
    archive(tmp_path / "images", [DIGEST])
    bin_dir, state = fakes(tmp_path, there=False)
    done = run(tmp_path, bin_dir)
    assert done.returncode == 0, done.stdout + done.stderr
    argv = (state / "skopeo").read_text().splitlines()
    assert argv[:3] == ["copy", "--quiet", "--preserve-digests"]
    assert argv[4] == f"containers-storage:{NAME}@sha256:{DIGEST}"
    copy = Path(argv[3].removeprefix("oci-archive:"))
    assert copy.name == "image.tar" and copy.parent.parent == Path("/var/tmp") and not copy.parent.exists()
    # skopeo inside podman's user namespace, since Ubuntu lets podman, not skopeo, open one for the account.
    load = "unshare skopeo " + " ".join(argv)
    assert (state / "podman").read_text().splitlines() == [f"image exists {IMAGE}", load, f"image exists {IMAGE}"]


def test_a_load_whose_digest_podman_does_not_find_fails(tmp_path):
    """Prevent the pull quietly fetching what the archive should have brought."""
    archive(tmp_path / "images", [DIGEST])
    bin_dir, state = fakes(tmp_path, there=False)
    done = run(tmp_path, bin_dir, loads_image=False)
    assert done.returncode != 0, done.stdout + done.stderr
    assert (state / "skopeo").exists()
    copy = Path((state / "skopeo").read_text().splitlines()[3].removeprefix("oci-archive:"))
    assert not copy.parent.exists()


def test_an_image_already_there_is_not_loaded_again(tmp_path):
    """Prevent a second up changing anything, as Molecule's idempotence asks."""
    archive(tmp_path / "images", [DIGEST])
    bin_dir, state = fakes(tmp_path, there=True)
    done = run(tmp_path, bin_dir)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (state / "skopeo").exists()
    assert "changed=0" in done.stdout


def test_an_image_podman_has_needs_no_archive_and_no_network(tmp_path):
    """Prevent an existing host fetching, or failing on a registry that is down, for an image it already has."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [], image)
    (state / "loaded").touch()
    done = run(tmp_path, bin_dir, image=image)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (state / "asked").exists() and not (tmp_path / "images").exists()


def test_a_directory_another_account_can_write_stops_before_anything_is_fetched_or_changed(tmp_path):
    """Prevent a fetch into a directory another account can swap files in, and a chmod of one the caller named."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [f"{NAME}@sha256:{digest}"], image)
    (tmp_path / "images").mkdir(mode=0o770)
    (tmp_path / "images").chmod(0o770)
    done = run(tmp_path, bin_dir, image=image)
    assert done.returncode != 0 and "another account can write" in done.stdout + done.stderr
    assert not (state / "asked").exists()
    assert (tmp_path / "images").stat().st_mode & 0o777 == 0o770 and not list((tmp_path / "images").iterdir())


def test_a_caller_directory_is_never_chmodded_where_it_is_there(tmp_path):
    """Prevent the role changing the mode of a directory it was handed."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [f"{NAME}@sha256:{digest}"], image)
    (tmp_path / "images").mkdir()
    (tmp_path / "images").chmod(0o750)
    done = run(tmp_path, bin_dir, image=image)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "images").stat().st_mode & 0o777 == 0o750


def test_a_directory_that_came_as_a_link_meanwhile_gets_no_archive(tmp_path):
    """Prevent root fetching into, and copying from, a place another account put there after the first look."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [f"{NAME}@sha256:{digest}"], image)
    (tmp_path / "theirs").mkdir()
    (bin_dir / "id").write_text(
        f'#!/bin/sh\n[ -e {tmp_path}/images ] || ln -s {tmp_path}/theirs {tmp_path}/images\n/usr/bin/id "$@"\n'
    )
    (bin_dir / "id").chmod(0o755)
    done = run(tmp_path, bin_dir, image=image)
    assert (tmp_path / "images").is_symlink()
    assert done.returncode != 0 and "another account can write" in done.stdout + done.stderr
    assert not (state / "asked").exists() and not list((tmp_path / "theirs").iterdir())


def damaged(tmp_path, digest):
    (tmp_path / "images").mkdir(exist_ok=True)
    (tmp_path / "images" / f"{digest}.tar").write_bytes(b"not an archive")


def test_a_damaged_archive_in_the_roles_own_directory_is_fetched_again(tmp_path):
    """Prevent a damaged cache blocking every up for good."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [f"{NAME}@sha256:{digest}"], image)
    damaged(tmp_path, digest)
    done = run(tmp_path, bin_dir, image=image, __forge_image_archives_default=str(tmp_path / "images"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert (state / "asked").exists()


def test_a_damaged_archive_in_a_directory_the_caller_named_stays_refused(tmp_path):
    """Prevent the role replacing what a caller handed in."""
    digest = real_archive(tmp_path / "served")
    image = f"{NAME}:17.0.0-rootless@sha256:{digest}"
    bin_dir, state = fetching_fakes(tmp_path, [f"{NAME}@sha256:{digest}"], image)
    damaged(tmp_path, digest)
    done = run(tmp_path, bin_dir, image=image)
    assert done.returncode != 0
    assert not (state / "asked").exists()
