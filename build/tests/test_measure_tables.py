"""Guard the machine page: tables are built only from measured files, and a stale page is refused."""

import importlib.machinery
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TABLES = ROOT / "build/measure-tables.py"


def load(path=TABLES):
    """Load the tables script without running it."""
    loader = importlib.machinery.SourceFileLoader(path.stem.replace("-", "_"), str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    # A cache beside a tool's files would ship with it.
    writes = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = writes
    return module


# Publishing stale or fabricated tables can lead to an undersized rented machine.
def test_tables_name_the_source_and_nulls_and_reject_a_stale_page(tmp_path):
    module = load()
    measures = tmp_path / "measures"
    measures.mkdir()
    fixture = Path(__file__).parent / "measure/result.json"
    (measures / "fixture.json").write_text(fixture.read_text())
    page = tmp_path / "machines.md"
    page.write_text("# Machines\n\n<!-- measures:start -->\n<!-- measures:end -->\n")
    assert module.main(["--check"], measures, page) == 1
    assert module.main([], measures, page) == 0
    assert "fixture" in page.read_text() and "not measured" in page.read_text()
    assert module.main(["--check"], measures, page) == 0
    report = json.loads((measures / "fixture.json").read_text())
    report["facts"].append({"field": "up.time", "value": 9, "unit": "seconds", "step": "idle.forge", "sample": "first"})
    (measures / "fixture.json").write_text(json.dumps(report))
    assert module.main(["--check"], measures, page) == 1


def test_a_shapes_row_shows_each_reading_in_use_and_with_the_cache_and_no_more_than_the_file_says(tmp_path):
    """Prevent a page giving a figure no run read, or the cache reading as what a host needs."""
    module = load()
    mib = 1024**2

    def fact(field, value, step, sample=None, subject=None, unit="bytes", why=None):
        row = {"field": field, "value": value, "unit": unit, "step": step}
        row.update({key: item for key, item in (("sample", sample), ("subject", subject), ("why", why)) if item})
        return row

    facts = [
        fact("cpu.count", 4, "machine", unit="count"),
        fact("memory.total", 8192 * mib, "machine"),
        fact("provider", "local", "machine", unit="text"),
        fact("offer", "small", "machine", unit="text"),
        fact("up.time", 111.4, "idle.forge", "first", unit="seconds"),
        fact("memory.anon", 700 * mib, "idle.forge", "first", "host"),
        fact("memory.current", 2000 * mib, "idle.forge", "first", "host"),
        fact("memory.anon", 300 * mib, "idle.forge", "first", "porelo-forge"),
        fact("disk.used", 3 * 1024 * mib, "idle.forge", "first", "/"),
        fact("up.time", None, "idle.forge", "second", unit="seconds", why="a stop"),
        fact("work", None, "job", "first", unit="text", why="not measured"),
        fact("changes.accounts.added", ["porelo"], "after", unit="names"),
    ]
    (tmp_path / "small.json").write_text(json.dumps({"v": 1, "facts": facts}))
    page = module.tables(tmp_path)
    assert "### small" in page and "4 CPUs" in page and "8192 MiB" in page
    assert "| forge | first | 111 s | 700 MiB | 2000 MiB | 300 MiB | - | - | 3.0 GiB |" in page
    assert "| forge | second | not measured: a stop |" in page
    assert "porelo" in page and "job" in page


def test_the_machine_page_is_built_from_the_files():
    module = load()
    assert module.main(["--check"]) == 0, "regenerate the machine page after changing a result file"


# A result with an unknown version must not be silently read as compatible measurements.
def test_tables_refuse_a_schema_they_do_not_know(tmp_path):
    module = load()
    (tmp_path / "bad.json").write_text('{"v": 99, "facts": []}')
    with pytest.raises(ValueError):
        module.tables(tmp_path)


def test_the_summary_says_each_machines_range_by_shape_and_no_figure_a_reading_lacks(tmp_path):
    """Prevent the sizing table giving a number no reading holds, or hiding that a reading was not settled."""
    module = load()
    mib = 1024**2

    def fact(field, value, step, sample=None, subject=None, why=None):
        row = {"field": field, "value": value, "unit": "bytes", "step": step}
        row.update({key: item for key, item in (("sample", sample), ("subject", subject), ("why", why)) if item})
        return row

    facts = [
        fact("memory.total", 4096 * mib, "machine"),
        fact("memory.anon", 300 * mib, "idle.room", "first", "host"),
        fact("memory.anon", 310 * mib, "idle.room", "second", "host"),
        fact("memory.anon", None, "idle.room", "third", "host", "memory did not settle"),
        fact("disk.used", 4 * 1024 * mib, "idle.room", "first", "/"),
        fact("disk.used", 4 * 1024 * mib, "idle.room", "second", "/"),
        fact("memory.anon", 500 * mib, "idle.forge", "first", "host"),
        fact("memory.anon", None, "idle.forge", "second", "host", "a stop"),
        fact("memory.anon", None, "idle.forge", "third", "host", "a stop"),
        fact("memory.anon", None, "idle.none", "first", "host", "the check refused"),
        fact("disk.used", None, "idle.none", "first", "/", "the check refused"),
    ]
    (tmp_path / "small.json").write_text(json.dumps({"v": 1, "facts": facts}))
    summary = module.summary(tmp_path)
    assert "| small | 4096 MiB | `room` | 300 to 310 MiB, 2 of 3 readings | 4.0 GiB, 2 of 3 readings |" in summary
    assert "| `forge` | 500 MiB, 1 of 3 readings |" in summary
    assert "| `none` | not measured: the check refused | not measured: the check refused |" in summary
    assert "| small | 4096 MiB | `both` | not measured | not measured |" in summary


def test_the_page_keeps_the_summary_built_and_refuses_it_stale(tmp_path):
    """Prevent the sizing table drifting from the files beside the full ones."""
    module = load()
    assert module.SIZES_START in (ROOT / "doc/machines-details.md").read_text()
    measures = tmp_path / "measures"
    measures.mkdir()
    fixture = Path(__file__).parent / "measure/result.json"
    (measures / "fixture.json").write_text(fixture.read_text())
    page = tmp_path / "machines.md"
    page.write_text(f"{module.SIZES_START}\n{module.SIZES_END}\n<!-- measures:start -->\n<!-- measures:end -->\n")
    assert module.main([], measures, page) == 0
    assert "fixture" in page.read_text().split(module.SIZES_END)[0]
    assert module.main(["--check"], measures, page) == 0
