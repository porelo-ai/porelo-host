"""All contact with the host: files, commands, the clock and the kernel's readings."""

import fcntl
import http.client
import json
import os
import re
import signal
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import forge_client
from .retry import retried

SERVICES = {"porelo", "porelo-forge", "porelo-runner", "porelo-matrix"}
UNITS = {"system.slice", "user.slice", "machine.slice", "init.scope"}
ORGANIZATION = "organization: {address: 'git@central.example:acme/organization.git', forge: central.example}\n"
# A key whose private half was thrown away when it was made, so the stand-in organization is signed by nobody.
NOBODY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILFraP+M35OcLFjqbjgKBCM2EA+3jOGl/hN9CE3dkT7C"
PROBLEMS = (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)
COLOURED = re.compile(r"\x1b\[[0-9;]*m")


def unit_name(name):
    """A unit's file by what it is: an instance without what it was made for, a backup without its time, and no other name."""
    found = re.fullmatch(r"([^@]+?)(@.*?)?\.(service|socket|timer|path|target)(\..*|~)?", name)
    if not found:
        return "another file"
    shown = found[1] + ("@" if found[2] is not None else "") + "." + found[3]
    return shown + " (backup)" if found[4] else shown


class Machine:
    """All contact with the host; tests replace this with files and a command stand-in."""

    dirty = False
    stopping = False
    holding = False

    def __init__(self, collection, root=""):
        """The collection's root is found by the entry file, which knows where it lies, and passed down."""
        self.root = Path(root) if root else Path("/")
        self.collection = collection

    def path(self, name):
        """Resolve a machine path below the fixture directory."""
        return self.root / name.lstrip("/")

    def read(self, name):
        """Read a file; absence is different from an unreadable file."""
        try:
            return self.path(name).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    def euid(self):
        """Ask who runs this, without changing the machine."""
        return os.geteuid()

    def command(self, arguments, timeout, given=None):
        """Bound the whole process group, including Ansible's children; never print its output. What is given goes to
        standard input, never onto the command line."""
        environment = dict(os.environ, ANSIBLE_STDOUT_CALLBACK="porelo.host.lines", ANSIBLE_NOCOLOR="1")
        with subprocess.Popen(
            arguments,
            stdin=subprocess.PIPE if given is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=environment,
            start_new_session=True,
        ) as process:
            try:
                if given is None:
                    output, _ = process.communicate(timeout=timeout)
                else:
                    output, _ = process.communicate(given, timeout=timeout)
            except BaseException:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.communicate()
                raise
            return process.returncode, output

    def forge(self, method, route, body=None):
        """Ask the host's forge as its admin; forge_client holds how."""
        return forge_client.forge(self, method, route, body)

    def fetch(self, url, timeout):
        """Read one published file anonymously, each try bounded by the timeout; a 5xx, a timeout or a broken connection
        is tried again with growing pauses, a 4xx or a certificate that fails is not. An answer other than 200 is an
        OSError."""

        def once():
            try:
                with urllib.request.urlopen(url, timeout=timeout) as answer:
                    return answer.read(), "HTTP 200", False
            except urllib.error.HTTPError as error:
                return error, f"HTTP {error.code}", error.code >= 500
            except urllib.error.URLError as error:
                return error, f"{type(error.reason).__name__}", not isinstance(error.reason, ssl.SSLError)
            except (TimeoutError, ConnectionError, http.client.HTTPException) as error:
                return error, type(error).__name__, True
            except OSError as error:
                return error, type(error).__name__, False

        result = retried(self, url, once)
        if isinstance(result, BaseException):
            raise result
        return result

    def pause(self, seconds):
        """Wait without using wall-clock time in tests."""
        time.sleep(seconds)

    def clock(self):
        """A duration is measured by a monotonic clock."""
        return time.monotonic()

    def kvm(self):
        """Ask KVM's API without loading a module or creating a VM."""
        try:
            with self.path("/dev/kvm").open("rb", buffering=0) as stream:
                return fcntl.ioctl(stream.fileno(), 0xAE00, 0) == 12
        except OSError:
            return False

    def groups(self):
        """The top slices, the service accounts' by name, and their sum as the host; the kernel's root has no file."""
        root = self.path("/sys/fs/cgroup")
        accounts = {}
        for line in (self.read("/etc/passwd") or "").splitlines():
            parts = line.split(":")
            if len(parts) == 7 and parts[0] in SERVICES:
                accounts[f"user.slice/user-{parts[2]}.slice"] = parts[0]
        groups = {}
        for relative, label in {**{unit: unit for unit in sorted(UNITS)}, **accounts}.items():
            directory = root / relative
            if not (directory / "memory.current").exists():
                continue
            values = {}
            for name in ("current", "peak"):
                try:
                    text = (directory / f"memory.{name}").read_text().strip()
                    values[name] = int(text) if re.fullmatch(r"[0-9]+", text) else None
                except OSError:
                    values[name] = None
            # What is in use, as current holds the page cache too, which the kernel gives back when asked.
            anon = re.search(r"(?m)^anon ([0-9]+)$", self.read(f"/sys/fs/cgroup/{relative}/memory.stat") or "")
            values["anon"] = int(anon[1]) if anon else None
            groups[label] = values
        tops = [groups[unit] for unit in UNITS if unit in groups]
        if tops:
            groups["host"] = {"peak": None}
            for name in ("current", "anon"):
                numbers = [top[name] for top in tops]
                groups["host"][name] = None if None in numbers else sum(numbers)
        return groups

    def account(self, name):
        """An account's uid, or None."""
        for line in (self.read("/etc/passwd") or "").splitlines():
            parts = line.split(":")
            if len(parts) == 7 and parts[0] == name and parts[2].isdigit():
                return int(parts[2])
        return None

    def slice_reading(self, uid):
        """An account's slice: memory in use, its peak, and the CPU it has used, each None where the kernel has no file."""
        relative = f"user.slice/user-{uid}.slice"
        values = {}
        for name in ("current", "peak"):
            text = (self.read(f"/sys/fs/cgroup/{relative}/memory.{name}") or "").strip()
            values[name] = int(text) if re.fullmatch(r"[0-9]+", text) else None
        anon = re.search(r"(?m)^anon ([0-9]+)$", self.read(f"/sys/fs/cgroup/{relative}/memory.stat") or "")
        values["anon"] = int(anon[1]) if anon else None
        usage = re.search(r"(?m)^usage_usec ([0-9]+)$", self.read(f"/sys/fs/cgroup/{relative}/cpu.stat") or "")
        values["cpu"] = int(usage[1]) / 1e6 if usage else None
        return values

    def disk(self, path):
        """Filesystem bytes used at a growing path; shared filesystems must not be summed."""
        stats = os.statvfs(self.path(path))
        return (stats.f_blocks - stats.f_bfree) * stats.f_frsize

    def packages(self):
        """Read installed package names and versions from dpkg's database, without a command."""
        text = self.read("/var/lib/dpkg/status")
        if text is None:
            raise ValueError("cannot read installed packages")
        packages = {}
        for paragraph in text.split("\n\n"):
            fields = dict(
                line.split(": ", 1) for line in paragraph.splitlines() if ": " in line and not line[0].isspace()
            )
            name, version = fields.get("Package", ""), fields.get("Version", "")
            if fields.get("Status") == "install ok installed" and re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", name):
                if re.fullmatch(r"[0-9][A-Za-z0-9.+:~_-]*", version):
                    packages[name] = version
        return packages

    def snapshot(self):
        """List names before and after; only the difference is published."""
        # A person's name never enters the result: only what a package or a role makes, by its low uid or known name.
        accounts = set()
        for line in (self.read("/etc/passwd") or "").splitlines():
            parts = line.split(":")
            if len(parts) == 7 and (parts[0] in SERVICES or (parts[2].isdigit() and int(parts[2]) < 1000)):
                accounts.add(parts[0])
        units = set()
        for directory in ("/etc/systemd/system", "/usr/lib/systemd/system", "/usr/lib/systemd/user"):
            units.update(unit_name(p.name) for p in self.path(directory).rglob("*") if p.is_file() or p.is_symlink())
        directories = set()
        for directory in ("/", "/home", "/var/lib"):
            directories.update(
                directory.rstrip("/") + "/" + p.name for p in self.path(directory).iterdir() if p.is_dir()
            )
        return {"packages": set(self.packages()), "units": units, "accounts": accounts, "directories": directories}

    def obstruction(self, fresh):
        """Refuse before creating even a temporary inventory; uncertainty cannot permit destruction."""
        if not fresh:
            return "give --fresh only for a disposable fresh machine"
        if self.euid() != 0:
            return "run as root"
        for directory in ("/etc/porelo-host/people", "/var/lib/porelo-host/people"):
            path = self.path(directory)
            if path.is_symlink() or (path.exists() and not path.is_dir()):
                return "cannot safely inspect person records"
            if path.exists() and any(p.name != "purged" for p in path.iterdir()):
                return "a person record is present"
        # The room database is not a standard-library format; any existing homeserver data is unsafe to remove.
        for line in (self.read("/etc/passwd") or "").splitlines():
            parts = line.split(":")
            if len(parts) == 7 and parts[0] == "porelo-matrix":
                return "an existing homeserver may hold a room"
            if len(parts) == 7 and parts[5].startswith("/"):
                volume = parts[5] + "/.local/share/containers/storage/volumes/porelo-matrix-homeserver"
                if self.path(volume).exists():
                    return "an existing homeserver may hold a room"
        if self.path("/etc/porelo-host/matrix").exists():
            return "an existing homeserver may hold a room"
        # What a down removes with its account or directory: a fresh machine has seen neither.
        for line in (self.read("/etc/passwd") or "").splitlines():
            if line.split(":")[0] in ("porelo-forge", "porelo-runner"):
                return "an existing forge may hold repositories"
        for directory in ("/etc/porelo-host", "/var/lib/porelo-host"):
            if self.path(directory).exists() or self.path(directory).is_symlink():
                return f"{directory} is here, so this machine has seen an up or an interface"
        return None

    def stand_in_organization(self):
        """What the interface hands an up, for an organization that does not exist: the follow only waits for it."""
        key = " ".join((self.read("/etc/ssh/ssh_host_ed25519_key.pub") or "").split()[:2])
        if not key:
            raise ValueError("no ed25519 host key to stand in for")
        machine = self.path("/etc/porelo-host/setup/machine.yml")
        machine.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(machine, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(
                {
                    "organization": {
                        "settings": ORGANIZATION,
                        "known_hosts": f"central.example {key}\n",
                        "pin": f"hostadmin {NOBODY}\n",
                    }
                },
                stream,
            )

    def play(self, inventory, name):
        """Run with only this run's inventory, not the invoking person's inventory."""
        return self.command(
            ["ansible-playbook", "-c", "local", "-i", str(inventory), f"porelo.host.{name}"],
            # A backstop only: up's own tasks are bounded and tried again, so the bound leaves room for all the tries of
            # one apt task (four of 20 minutes and three pauses of a minute); down removes and fetches nothing.
            5400 if name == "up" else 300,
        )
