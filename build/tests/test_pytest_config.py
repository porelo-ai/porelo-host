"""Every pytest run takes its switches from pytest.ini, so none leaves a collections/ tree or a cache behind."""

import configparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SWITCHES = "-p no:cacheprovider -p no:pytest-ansible"


def test_pytest_ini_leaves_the_plugin_and_the_cache_out():
    ini = configparser.ConfigParser()
    ini.read(ROOT / "pytest.ini")
    assert ini.get("pytest", "addopts", fallback="").split() == SWITCHES.split()


def test_no_pytest_call_repeats_the_switches():
    # One form only: a copy in a call would hide a pytest.ini that lost them.
    for name in (".github/workflows/build.yml", "doc/testing.md", "CONTRIBUTING.md"):
        text = (ROOT / name).read_text()
        assert "-m pytest" in text, name
        assert "no:pytest-ansible" not in text and "no:cacheprovider" not in text, name


def test_the_collection_does_not_ship_pytest_ini():
    assert "  - pytest.ini\n" in (ROOT / "galaxy.yml").read_text()
