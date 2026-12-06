"""Fixtures shared by the Build's tests of the package tools and the rehearsal tests."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def stage(tmp_path):
    """Run build/stage-packages.sh into tmp_path/staged; the function returns the run and that folder."""

    def run(environment):
        dest = tmp_path / "staged"
        done = subprocess.run(
            ["sh", str(ROOT / "build/stage-packages.sh"), str(dest)],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        return done, dest

    return run


@pytest.fixture
def package_inputs(tmp_path):
    bins = tmp_path / "bin"
    bins.mkdir()
    reader = bins / "dpkg-deb"
    reader.write_text(
        f"#!{sys.executable}\nimport json, pathlib, sys\n"
        "assert sys.argv[1] == '--field'\n"
        "print(json.loads(pathlib.Path(sys.argv[2]).read_text())[sys.argv[3]])\n"
    )
    reader.chmod(0o755)
    packages = tmp_path / "packages"
    packages.mkdir()
    (packages / "porelo.deb").write_text(json.dumps({"Package": "porelo", "Version": "0.5.1~snapshot.1"}))
    host = tmp_path / "host package.deb"
    host.write_text(json.dumps({"Package": "porelo-host", "Version": "0.5.1~snapshot.2"}))
    environment = {
        **os.environ,
        "PATH": f"{bins}:{os.environ['PATH']}",
        "PORELO_HOST_PACKAGES": str(packages),
        "PORELO_HOST_DEB": str(host),
    }
    return host, environment
