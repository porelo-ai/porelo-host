"""Fixtures shared by the Build's tests of the package tools and the rehearsal tests."""

import json
import os
import sys

import pytest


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
