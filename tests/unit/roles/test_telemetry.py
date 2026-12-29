"""What the host's telemetry must hold to: the collector's filter, no way in from outside, one memory figure."""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
ROLE = ROOT / "roles/telemetry"
KEYS = (ROLE / "files/attribute-keys.txt").read_text().split()
PART = json.loads((ROOT / "roles/check/files/limits.json").read_text())["telemetry"]


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    """Every template of the role, made by Ansible itself from the role's own variables."""
    out = tmp_path_factory.mktemp("telemetry")
    done = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(Path(__file__).parent / "plays/telemetry.yml"),
            "-e",
            json.dumps({"out": str(out)}),
        ],
        env={**os.environ, "ANSIBLE_NOCOLOR": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return out


@pytest.fixture(params=["host", "local"])
def collector(rendered, request):
    return yaml.safe_load((rendered / f"collector-{request.param}.yaml").read_text())


def test_nothing_reaches_a_store_but_through_the_whole_filter(collector):
    """Prevent a token or a person's text reaching a store by a pipeline that leaves the filter out."""
    pipelines = collector["service"]["pipelines"]
    assert set(pipelines) == {"traces", "metrics", "logs"}
    for name, pipeline in pipelines.items():
        assert pipeline["processors"][:4] == [
            "memory_limiter",
            "transform/plain",
            "redaction",
            "transform/tokens",
        ], name
        assert pipeline["processors"][4:] == (["delta_to_cumulative"] if name == "metrics" else [])
        assert pipeline["exporters"] == [f"otlp_http/{name}"]
    # A filter that skips a broken statement would let the text through that the statement was to mask.
    assert {collector["processors"][name]["error_mode"] for name in ("transform/plain", "transform/tokens")} == {
        "propagate"
    }


def test_only_the_lists_keys_pass(collector):
    """Prevent a key nobody agreed on being kept, and the list's own keys being dropped."""
    redaction = collector["processors"]["redaction"]
    assert redaction["allow_all_keys"] is False
    assert redaction["allowed_keys"] == KEYS
    assert len(KEYS) == len(set(KEYS)) > 50 and "service.name" in KEYS
    assert not {"ignored_keys", "allowed_values"} & redaction.keys()


TOKENS = [
    "Bearer abcdefgh12345678",
    "basic dXNlcjpwYXNzd29yZA==",
    "ghp_" + "a1" * 18,
    "github_pat_" + "A1_" * 12,
    "glpat-" + "x9" * 10,
    "sk-ant-" + "Z8" * 12,
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJl",
    "AKIA" + "ABCD1234" * 2,
    "AIza" + "b2" * 18,
    "syt_" + "bWlj_" * 4,
]


@pytest.mark.parametrize("token", TOKENS, ids=lambda token: token[:6])
def test_a_known_token_is_masked_in_a_value_and_in_every_name(collector, token):
    """Prevent a credential in an attribute, a name, a status or a description being shown to everybody."""
    shapes = collector["processors"]["redaction"]["blocked_values"]
    # Go's syntax and Python's agree for these shapes.
    assert any(re.search(shape, token) for shape in shapes)
    masks = collector["processors"]["transform/tokens"]
    for part, fields in (
        ("trace_statements", ("span.name", "span.status.message", "spanevent.name", "scope.name", "scope.version")),
        ("metric_statements", ("metric.description", "scope.name", "scope.version")),
        ("log_statements", ("log.severity_text", "scope.name", "scope.version")),
    ):
        statements = [line for context in masks[part] for line in context["statements"]]
        for field in fields:
            own = [line for line in statements if line.startswith(f"replace_pattern({field}, ")]
            # Each statement's pattern, as OTTL reads its string.
            patterns = [
                json.loads(re.fullmatch(r"replace_pattern\(\S+ (\".*\"), \"\*{4}\"\)", line)[1]) for line in own
            ]
            assert patterns == shapes, field


def test_a_trace_id_and_a_commit_are_no_token(collector):
    """Prevent the masks taking what a person looks for by."""
    for text in ("4bf92f3577b34da6a3ce929d0e0e4736", "1fe2196c0a7f1c7a3b0a4f2f8d7e6c5b4a392817", "GET /repos/{owner}"):
        assert not any(re.search(shape, text) for shape in collector["processors"]["redaction"]["blocked_values"])


def test_nothing_of_the_pod_can_be_reached_or_can_reach_out(rendered):
    """Prevent a store, which knows no login, listening for a job or a person, and data leaving the host."""
    assert "Network=none" in (rendered / "porelo-telemetry.pod").read_text().splitlines()
    units = sorted(rendered.glob("porelo-telemetry-*.container"))
    assert len(units) == 5
    for unit in units:
        lines = unit.read_text().splitlines()
        assert not [line for line in lines if line.startswith(("PublishPort", "Network", "AddCapability"))], unit.name
        for needed in ("DropCapability=all", "NoNewPrivileges=true", "ReadOnly=true", "Pull=never", "Restart=always"):
            assert needed in lines, f"{unit.name}: {needed}"
        assert [line for line in lines if re.fullmatch(r"Image=docker\.io/\S+:\S+@sha256:[0-9a-f]{64}", line)]
    listens = {
        line.partition("=")[2]
        for unit in rendered.glob("*.socket")
        for line in unit.read_text().splitlines()
        if line.startswith("ListenStream=")
    }
    assert listens == {
        "127.0.0.1:4317",
        "127.0.0.1:4318",
        "/run/porelo-telemetry/grafana.sock",
        "/run/porelo-telemetry/otlp.sock",
    }
    proxies = [rendered / f"{unit.stem}.service" for unit in rendered.glob("*.socket")]
    assert len(proxies) == 3
    for unit in proxies:
        assert {"User=porelo-telemetry", "NoNewPrivileges=yes"} <= set(unit.read_text().splitlines()), unit.name


def test_the_page_opens_to_root_alone_and_the_intakes_to_the_people(rendered):
    """Prevent each person of a host reading when the others work on what, while their parts must go on sending."""
    access = {
        unit.stem.removeprefix("porelo-telemetry-"): dict(
            line.split("=", 1)
            for line in unit.read_text().splitlines()
            if line.startswith(("SocketGroup", "SocketMode"))
        )
        for unit in rendered.glob("*.socket")
    }
    people = {"SocketGroup": "porelo-people", "SocketMode": "0660"}
    assert access == {"web": {"SocketGroup": "root", "SocketMode": "0600"}, "http": people, "grpc": people}
    # Without it a connection that waited while its person lost the role is answered by the page's next start.
    assert "FlushPending=yes" in (rendered / "porelo-telemetry-web.socket").read_text().splitlines()


# The programs the readers' unit calls, over a file that stands for the socket's access list. Each says what it did.
FAKES = {
    "getent": '[ "$*" = "group porelo-host-admins" ] && [ -e "$STATE/group" ] && cat "$STATE/group"',
    "id": """[ "$1 $2" = "-u --" ] && shift 2 && [ $# -gt 0 ] || exit 1
for name in "$@"; do case $name in ann) echo 1002 ;; bea) echo 1001 ;; *) exit 1 ;; esac; done""",
    "getfacl": 'cat "$STATE/acl"',
    "setfacl": '[ "$1" = --set-file=- ] || exit 1; [ ! -e "$STATE/broken" ] || exit 1; cat > "$STATE/acl"; echo set >> "$STATE/did"',
    "chmod": '[ "$1" = 000 ] && [ ! -e "$STATE/stuck" ] || exit 1; echo closed > "$STATE/acl"; echo close >> "$STATE/did"',
    "systemctl": 'echo "$*" >> "$STATE/did"',
}
CLOSED = "user::rw-\ngroup::---\nother::---\n"
ANN = "user::rw-\nuser:1002:rw-\ngroup::---\nmask::rw-\nother::---\n"
BOTH = ANN.replace("user:1002", "user:1001:rw-\nuser:1002")
STOP = "stop porelo-telemetry-web.service"


class Readers:
    """The readers' unit as systemd runs it: its start, and what follows its end."""

    def __init__(self, unit, root):
        self.lines = unit.read_text().replace("\\\n", " ").splitlines()
        self.root = root
        (root / "bin").mkdir()
        for name, body in FAKES.items():
            (root / "bin" / name).write_text(f"#!/bin/bash\n{body}\n")
            (root / "bin" / name).chmod(0o755)
        self.acl(CLOSED)

    def acl(self, text=None):
        if text is not None:
            (self.root / "acl").write_text(text)
        return (self.root / "acl").read_text()

    def admins(self, *names):
        (self.root / "group").write_text(f"porelo-host-admins:x:990:{','.join(names)}\n")

    def call(self, key, **more):
        (line,) = [line.partition("=")[2] for line in self.lines if line.startswith(f"{key}=")]
        environ = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "STATE": str(self.root), **more}
        words = [word.replace("$$", "$") for word in shlex.split(line)]
        return subprocess.run(words, env=environ, capture_output=True, text=True, check=False).returncode

    def run(self):
        """The start's exit code, and what was done until the unit had ended."""
        (self.root / "did").write_text("")
        code = self.call("ExecStart")
        result = "exit-code" if code else "success"
        self.call("ExecStopPost", SERVICE_RESULT=result, EXIT_CODE="exited", EXIT_STATUS=str(code))
        return code, (self.root / "did").read_text().splitlines()


@pytest.fixture
def readers(rendered, tmp_path):
    return Readers(rendered / "porelo-telemetry-readers.service", tmp_path)


def test_the_readers_are_the_machine_admins_and_each_change_ends_the_open_pages(readers):
    """Prevent a former Machine Admin reading on, over an open page or a new one."""
    readers.admins("ann", "bea")
    assert readers.run() == (0, ["close", STOP, "set"]) and readers.acl() == BOTH
    readers.admins("ann")
    assert readers.run() == (0, ["close", STOP, "set"]) and readers.acl() == ANN
    readers.admins()
    assert readers.run() == (0, ["close", STOP, "set"]) and readers.acl() == CLOSED


def test_readers_that_stay_the_same_keep_their_open_pages(readers):
    """Prevent every follow, one each five minutes, closing the page somebody reads."""
    readers.admins()
    assert readers.run() == (0, [])
    readers.admins("bea", "ann")
    readers.acl(BOTH)
    assert readers.run() == (0, [])


@pytest.mark.parametrize("fault", ["no group", "unknown account", "no list set"])
def test_a_run_that_fails_leaves_the_page_to_root(readers, fault):
    """Prevent the old readers staying because the new ones could not be told."""
    readers.acl(ANN)
    if fault == "unknown account":
        readers.admins("ann", "gone")
    elif fault == "no list set":
        readers.admins("bea")
        (readers.root / "broken").touch()
    code, did = readers.run()
    assert code != 0 and did[-2:] == ["close", STOP] and readers.acl() == "closed\n"


@pytest.mark.parametrize(
    "ended",
    [
        ("signal", "killed", "KILL"),
        ("success", "killed", "TERM"),
        ("timeout", "exited", "0"),
        ("exec", "exited", "203"),
    ],
)
def test_a_run_that_was_broken_off_closes_the_page_and_the_next_one_finishes(readers, ended):
    """Prevent a run ended by its time limit or for want of memory leaving a list nobody checked."""
    readers.acl(ANN)
    readers.call("ExecStopPost", **dict(zip(("SERVICE_RESULT", "EXIT_CODE", "EXIT_STATUS"), ended, strict=True)))
    assert readers.acl() == "closed\n" and (readers.root / "did").read_text().splitlines() == ["close", STOP]
    readers.admins("ann")
    assert readers.run() == (0, ["close", STOP, "set"]) and readers.acl() == ANN


def test_a_page_that_cannot_be_closed_loses_its_socket(readers):
    """Prevent the old readers reading on where the socket's mode cannot be changed."""
    readers.acl(ANN)
    (readers.root / "stuck").touch()
    code, did = readers.run()
    assert code != 0 and did == ["--no-block stop porelo-telemetry-web.socket", STOP]


def test_each_follow_and_each_new_socket_asks_for_the_readers_again(rendered):
    """Prevent a role that moved staying without effect, and a follow failing or waiting for it."""
    drop_in = (rendered / "porelo-telemetry-readers.conf").read_text().splitlines()
    called = "-/usr/bin/systemctl --no-block restart porelo-telemetry-readers.service"
    assert [line for line in drop_in if not line.startswith("#")] == ["[Service]", f"ExecStopPost={called}"]
    unit = (rendered / "porelo-telemetry-readers.service").read_text().splitlines()
    assert "WantedBy=porelo-telemetry-web.socket" in unit and "StartLimitIntervalSec=0" in unit


def test_up_brings_the_readers_up_to_date_also_after_a_follow_that_failed():
    """Prevent an up whose follow took somebody's role and then failed leaving them the page."""
    steps = yaml.safe_load((ROOT / "roles/porelo/tasks/person.yml").read_text())
    (follow,) = [step for step in steps if "org, follow" in str(step.get("block")).replace("'", "")]
    asked, after = follow["always"]
    unit = "porelo-telemetry-readers.service"
    assert after["ansible.builtin.systemd_service"] == {"name": unit, "state": "restarted"}
    # An up for one feature alone leaves the telemetry as it is, and a host set up earlier has no such unit yet.
    assert asked["ansible.builtin.stat"] == {"path": f"/etc/systemd/system/{unit}"}
    assert after["when"] == f"{asked['register']}.stat.exists"


def test_each_processor_runs_its_own_image_of_the_same_version(rendered):
    """Prevent a host starting an image of another processor, and one of the two raised alone."""
    pins = yaml.safe_load((ROLE / "vars/main.yml").read_text())["__telemetry_images"]
    assert len(pins) == 5
    for name, pin in pins.items():
        assert pin.keys() == {"x86_64", "aarch64"}, name
        (version, x86), (other, arm) = (pin[processor].split("@") for processor in ("x86_64", "aarch64"))
        assert version == other and x86 != arm, name
        for folder, processor in ((rendered, "x86_64"), (rendered / "aarch64", "aarch64")):
            unit = (folder / f"porelo-telemetry-{name}.container").read_text().splitlines()
            assert f"Image={pin[processor]}" in unit, f"{name} on {processor}"
    main = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
    pull = next(step for step in main if step.get("vars", {}).get("base_image"))
    assert pull["vars"]["base_image"] == "{{ item.value[__telemetry_processor.stdout] }}"


def test_a_developers_machine_opens_its_loopback_alone(rendered):
    """Prevent the developer's one container listening for the network around the machine."""
    lines = (rendered / "porelo-telemetry.container").read_text().splitlines()
    published = [line for line in lines if line.startswith("PublishPort=")]
    assert published == [
        "PublishPort=127.0.0.1:4317:4317",
        "PublishPort=127.0.0.1:4318:4318",
        "PublishPort=127.0.0.1:3300:3000",
    ]


@pytest.mark.parametrize("unit", ["porelo-telemetry-grafana.container", "porelo-telemetry.container"])
def test_whoever_reaches_the_page_only_reads(rendered, unit):
    """Prevent a person changing or deleting what the others see, and Grafana calling home."""
    lines = (rendered / unit).read_text().splitlines()
    for setting in (
        "GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer",
        "GF_AUTH_BASIC_ENABLED=false",
        "GF_AUTH_DISABLE_LOGIN_FORM=true",
        "GF_USERS_ALLOW_SIGN_UP=false",
        "GF_ANALYTICS_REPORTING_ENABLED=false",
        "GF_PLUGINS_PREINSTALL_DISABLED=true",
    ):
        assert f"Environment={setting}" in lines
    for name in ("datasources", "dashboards"):
        text = (ROLE / f"files/{name}.yaml").read_text()
        assert "editable: true" not in text and "allowUiUpdates: true" not in text


def test_the_containers_take_what_the_check_takes_off_the_host(rendered):
    """Prevent jobs being promised memory the telemetry holds."""
    units = [unit.read_text().splitlines() for unit in rendered.glob("porelo-telemetry-*.container")]
    assert len(units) == 5 and all("Slice=porelo-telemetry.slice" in unit for unit in units)
    limits = (rendered / "porelo-telemetry.slice").read_text().splitlines()
    assert {f"CPUQuota={PART['cpus'] * 100}%", f"MemoryMax={PART['memory_mib']}M"} <= set(limits)


@pytest.mark.parametrize("unit", ["porelo-telemetry-tempo.container", "porelo-telemetry.container"])
def test_the_trace_store_clears_its_garbage_before_the_kernel_ends_it(rendered, unit):
    """Prevent a person who reads many traces from ending the store, and calls sent meanwhile from being lost."""
    lines = (rendered / unit).read_text().splitlines()
    held = [int(line[len("Memory=") : -1]) for line in lines if line.startswith("Memory=")]
    told = [line.split("=")[2] for line in lines if line.startswith("Environment=GOMEMLIMIT=")]
    assert len(held) == len(told) == 1 and told[0].endswith("MiB")
    assert int(told[0].removesuffix("MiB")) <= held[0] * 0.8


def test_every_store_forgets_in_time_and_has_a_bound(rendered):
    """Prevent the telemetry filling the host's disk."""
    tempo = yaml.safe_load((ROLE / "files/tempo.yaml").read_text())
    loki = yaml.safe_load((ROLE / "files/loki.yaml").read_text())
    ingestion = tempo["overrides"]["defaults"]["ingestion"]
    assert tempo["overrides"]["defaults"]["compaction"]["block_retention"] == "168h"
    assert loki["limits_config"]["retention_period"] == "168h" and loki["compactor"]["retention_enabled"] is True
    week = 7 * 86400
    assert ingestion["rate_limit_bytes"] * week < 40 * 10**9
    assert loki["limits_config"]["ingestion_rate_mb"] * 2**20 * week < 40 * 10**9
    prometheus = (rendered / "porelo-telemetry-prometheus.container").read_text()
    assert "--storage.tsdb.retention.time=30d" in prometheus and "--storage.tsdb.retention.size=5GB" in prometheus


UNITS = {"s": "_seconds", "By": "_bytes"}
MEASURES = {
    name.replace(".", "_") + UNITS.get(unit, "") + ("_total" if kind == "counter" else ""): kind
    for name, unit, kind in (line.split() for line in (ROLE / "files/metric-names.txt").read_text().splitlines())
}
STORED = {
    name + end
    for name, kind in MEASURES.items()
    for end in (("_bucket", "_count", "_sum") if kind == "histogram" else ("",))
}
# job is service.name as Prometheus keeps it, le a histogram's own.
LABELS = {key.replace(".", "_") for key in KEYS} | {"job", "le"}
DASHBOARDS = {file.stem: json.loads(file.read_text()) for file in (ROLE / "files/dashboards").glob("*.json")}


def questions():
    """Every question to Prometheus on every dashboard, its choices' included."""
    for name, dashboard in DASHBOARDS.items():
        for choice in dashboard["templating"]["list"]:
            if choice["type"] == "query":
                yield name, choice["query"]["query"]
        for panel in dashboard["panels"]:
            for target in panel.get("targets", []):
                if target["datasource"]["type"] == "prometheus":
                    yield name, target["expr"]


def test_the_dashboards_ask_only_for_listed_measures_and_labels():
    """Prevent a panel that stays empty for ever because it asks for a name nobody sends."""
    asked = list(questions())
    assert {name for name, question in asked} == {"where-the-time-goes", "errors-and-limits"} and len(asked) > 60
    for name, question in asked:
        bare = re.sub(r'"[^"]*"', '""', question)
        labels = set(re.findall(r"(\w+)(?==~?|!=)", bare))
        for group in re.findall(r"by \(([^)]*)\)", bare):
            labels |= {label.strip() for label in group.split(",")}
        if question.startswith("label_values("):
            labels.add(question.rstrip(")").split(",")[1].strip())
        ours = re.findall(r"\b(?:http|rpc|mcp|gen_ai|process|planner|porelo|sluice)_\w+", bare)
        measures = set(ours) - labels
        assert measures and measures <= STORED, (name, question, measures - STORED)
        assert labels <= LABELS, (name, question, labels - LABELS)


def test_the_questions_for_traces_and_lines_name_listed_keys_and_rows_link_by_fields_they_have():
    """Prevent a table of calls that stays empty, or a click on a row that chooses nothing."""
    links = 0
    for name in ("slowest-calls", "one-trace"):
        for panel in DASHBOARDS[name]["panels"]:
            for target in panel["targets"]:
                keys = re.findall(r"resource\.([\w.]+)", target.get("query", ""))
                assert set(keys) <= set(KEYS), (panel["title"], keys)
                labels = re.findall(r"(\w+)(?==~?[\"`])", target.get("expr", ""))
                # Loki's own name for the id of a line's trace.
                assert set(labels) <= LABELS | {"trace_id"}, (panel["title"], labels)
            made = {"least"} if any(t["id"] == "calculateField" for t in panel.get("transformations", [])) else set()
            for step in panel.get("transformations", []):
                made |= set(step["options"].get("renameByName", {}).values())
            read = set(re.findall(r"__data\.fields\.(\w+)", json.dumps(panel)))
            assert read <= made, (panel["title"], read - made)
            links += len(read)
    assert links > 5


def test_every_link_leads_to_a_dashboard_and_every_source_exists():
    """Prevent a link into nothing, or a panel that asks a store that is not there."""
    assert set(DASHBOARDS) == {"where-the-time-goes", "errors-and-limits", "slowest-calls", "one-trace"}
    sources = {source["uid"] for source in yaml.safe_load((ROLE / "files/datasources.yaml").read_text())["datasources"]}
    for name, dashboard in DASHBOARDS.items():
        assert dashboard["uid"] == name
        text = json.dumps(dashboard)
        assert set(re.findall(r'"/d/([a-z-]+)', text)) <= set(DASHBOARDS), name
        assert set(re.findall(r'"uid": "(traces|logs|measures|[^"]*)"', text)) - {name} <= sources, name
    linked = re.findall(r"/d/([a-z-]+)", (ROLE / "files/datasources.yaml").read_text())
    assert linked and set(linked) <= set(DASHBOARDS)
