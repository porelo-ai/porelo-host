"""Sends invented data of every measure, traces and log lines with a token planted in every place text can stand, then
asks every panel of every dashboard as the page's reader. Exits 1 naming each panel that does not give the numbers sent,
each token that reached a store and each listed key that did not arrive. Standard library alone.

usage: telemetry_proof.py <role's files> <intake> <page>   each a Unix socket's path or a loopback port
"""

import http.client
import itertools
import json
import os
import re
import socket
import sys
import time
import urllib.parse
from pathlib import Path

FILES, INTAKE, PAGE = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
KEYS = (FILES / "attribute-keys.txt").read_text().split()
MEASURES = [line.split() for line in (FILES / "metric-names.txt").read_text().splitlines() if line.strip()]
SECRET = os.urandom(12).hex()
# Of this run alone, so a second run counts its own.
OWN = f"invented-{os.urandom(4).hex()}"
SHORT = f"short-{os.urandom(4).hex()}"
CALL = 'GET /invented/{plan} "quoted" & more'
# Minutes, since a store may leave a call out that began long before it arrived.
LONGEST, OTHERS = 240.0, 200.0
# Calls that stay open by design, which the slowest calls leave out, and one of the same name that a part may be slow in.
WAITING = ((OWN, "TaskControl/Watch"), ("porelod", "pasta"))
ORDINARY = (OWN, "pasta")
# What a reader of the page must not be able to save, each refused with 403, and a history of questions, which is off.
WRITES = {
    "/api/dashboards/db": {"dashboard": {"title": OWN}, "overwrite": True},
    "/api/folders": {"title": OWN},
    "/api/datasources": {"name": OWN, "type": "loki", "access": "proxy", "url": "http://127.0.0.1:1"},
    "/api/annotations": {"text": OWN},
    "/api/datasources/uid/traces/correlations": {"targetUID": "logs", "label": OWN, "type": "query", "config": {"field": "x", "target": {}}},
}
HISTORY = {"datasourceUid": "traces", "queries": [{"refId": "A"}]}
# What each question of a panel must answer for this run's own data: 10 calls of 0.3 s, all of them answered 429.
SENT = {
    "Failures and limits by target": {"A": 10, "B": 1, "C": 10, "D": 1, "E": 10, "F": 90},
    "Failed calls by service": {"A": 40},
    "Whole reads": {"A": 10},
}
TIMES = {"A": 10, "B": 3}
# The labels a part gives its measure, where it gives fewer than all: a panel that asks for another one stays empty.
LABELS = {
    "planner.call.phase.duration": ["http.route", "porelo.planner.part"],
    "planner.poll.duration": ["porelo.planner.branch"],
    "planner.save.duration": ["porelo.call.outcome"],
    "planner.whole_read.count": ["porelo.planner.reason"],
    "porelo.program.duration": ["process.executable.name", "porelo.command", "process.exit.code", "error.type"],
    "porelo.window.action.duration": ["porelo.action"],
    "porelo.window.call.duration": ["porelo.target", "rpc.service", "rpc.method", "porelo.call.outcome"],
    "porelo.window.call.errors": ["porelo.target", "rpc.service", "rpc.method", "porelo.call.outcome"],
    "rpc.client.call.duration": ["rpc.system", "rpc.service", "rpc.method", "process.executable.name", "porelo.call.outcome", "error.type"],
    "sluice.judge.duration": ["sluice.outcome"],
}
TOKENS = {
    "bearer": f"Bearer {SECRET}",
    "github": f"ghp_{SECRET}",
    "fine-grained": f"github_pat_{SECRET}",
    "gitlab": f"glpat-{SECRET}",
    "provider": f"sk-ant-{SECRET}",
    "jwt": f"eyJhbGciOiJIUzI1NiJ9.{SECRET}.{SECRET}",
    "matrix": f"syt_{SECRET}",
}
faults = []


class Unix(http.client.HTTPConnection):
    """HTTP over a Unix socket."""

    def __init__(self, path):
        super().__init__("localhost", timeout=30)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(30)
        self.sock.connect(self.path)


def call(where, method, url, body=None):
    """The answer's status and text."""
    connection = Unix(where) if where.startswith("/") else http.client.HTTPConnection("127.0.0.1", int(where), timeout=30)
    data = None if body is None else json.dumps(body)
    connection.request(method, url, data, {"Content-Type": "application/json", "Accept": "application/json"})
    answer = connection.getresponse()
    return answer.status, answer.read().decode(errors="replace")


def attr(key, value):
    """One attribute, a text unless it says its own kind."""
    return {"key": key, "value": value if isinstance(value, dict) else {"stringValue": value}}


def post(kind, body):
    """Sends one request of traces, metrics or logs, which the collector must take whole."""
    status, said = call(INTAKE, "POST", f"/v1/{kind}", body)
    if status != 200 or "rejected" in said:
        faults.append(f"the collector took {kind} not: {status} {said[:200]}")


def resource(service, *more):
    """The resource a part of Porelo sends."""
    return {"attributes": [attr("service.name", service), attr("service.version", "1"), *more]}


NOW = time.time_ns()
SECOND = 10**9


def span(trace, name, seconds, *attributes, **more):
    """One span that ended now."""
    return {
        "traceId": trace,
        "spanId": os.urandom(8).hex(),
        "name": name,
        "kind": 3,
        "startTimeUnixNano": str(NOW - int(seconds * SECOND)),
        "endTimeUnixNano": str(NOW),
        "attributes": list(attributes),
        **more,
    }


def send_measures():
    """Every measure of the list with its labels, twice, a minute's worth apart, as a lasting process sends totals."""
    labels = [attr(key, "429") if key == "http.response.status_code" else attr(key, OWN) for key in KEYS]
    labels = [label for label in labels if not label["key"].startswith(("service.", "telemetry.", "host."))]
    for stamp, calls in ((NOW - 20 * SECOND, 4), (NOW, 10)):
        point = {"startTimeUnixNano": str(NOW - 40 * SECOND), "timeUnixNano": str(stamp)}
        measures = []
        for name, unit, kind in MEASURES:
            point["attributes"] = [label for label in labels if label["key"] in LABELS.get(name, KEYS)]
            if kind == "histogram":
                buckets = {"count": str(calls), "sum": calls * 0.3, "bucketCounts": ["0", str(calls), "0"]}
                data = {"histogram": {"aggregationTemporality": 2, "dataPoints": [{**point, **buckets, "explicitBounds": [0.1, 1]}]}}
            elif kind == "counter":
                data = {"sum": {"aggregationTemporality": 2, "isMonotonic": True, "dataPoints": [{**point, "asInt": str(calls)}]}}
            else:
                data = {"gauge": {"dataPoints": [{**point, "asInt": str(100 - calls)}]}}
            measures.append({"name": name, "unit": unit, **data})
        body = {"resource": resource(OWN, attr("service.instance.id", "1")), "scopeMetrics": [{"metrics": measures}]}
        post("metrics", {"resourceMetrics": [body]})


def send_every_key(trace):
    """One slow call with every key of the list and one outside it, and a log line beside it."""
    everything = [attr(key, f"value-of-{key}") for key in KEYS if key != "service.name"]
    slow = span(trace, "GET /every-key", 1, *everything, attr("not.listed", "unlisted-value"))
    post("traces", {"resourceSpans": [{"resource": resource(OWN), "scopeSpans": [{"spans": [slow]}]}]})
    line = {"timeUnixNano": str(NOW), "severityText": "INFO", "body": {"stringValue": "an invented line"}, "traceId": trace}
    post("logs", {"resourceLogs": [{"resource": resource(OWN), "scopeLogs": [{"logRecords": [line]}]}]})


def send_token(name, token, trace):
    """The token in every place of a trace, a measure and a log line where text can stand, but a span's link."""
    text = f"planted-{name} {token} end"
    nested = {"kvlistValue": {"values": [attr("not.listed", text), attr("http.route", text)]}}
    planted = [attr("http.route", text), attr("not.listed", text), attr("url.template", nested)]
    own = resource("planted", attr("host.name", text))
    scope = {"name": text, "version": text, "attributes": [attr("http.route", text)]}
    event = {"timeUnixNano": str(NOW), "name": text, "attributes": planted}
    bad = span(trace, text, 0.1, *planted, events=[event], status={"code": 2, "message": text})
    bad["traceState"] = "a=" + re.sub(r"[ .]", "_", token)
    post("traces", {"resourceSpans": [{"resource": own, "scopeSpans": [{"scope": scope, "spans": [bad]}]}]})
    point = {"startTimeUnixNano": str(NOW - SECOND), "timeUnixNano": str(NOW), "asInt": "1", "attributes": planted}
    total = {"aggregationTemporality": 2, "isMonotonic": True, "dataPoints": [point]}
    measures = [
        {"name": f"planted.{name}", "unit": "1", "description": text, "sum": total},
        {"name": text, "unit": text, "description": text, "sum": total},
    ]
    post("metrics", {"resourceMetrics": [{"resource": own, "scopeMetrics": [{"scope": scope, "metrics": measures}]}]})
    lines = [
        {"timeUnixNano": str(NOW), "severityText": text, "body": body, "attributes": planted, "traceId": trace}
        for body in ({"stringValue": text}, nested)
    ]
    post("logs", {"resourceLogs": [{"resource": own, "scopeLogs": [{"scope": scope, "logRecords": lines}]}]})


def send_slow_calls():
    """One call that took longest, sent first, more of nearly its length than a table shows, and calls that wait."""
    for seconds in (LONGEST, *[OTHERS] * 40):
        slow = span(os.urandom(16).hex(), CALL, seconds)
        post("traces", {"resourceSpans": [{"resource": resource(OWN), "scopeSpans": [{"spans": [slow]}]}]})
    for service, name in (*WAITING, ORDINARY):
        long = span(os.urandom(16).hex(), name, OTHERS if (service, name) == ORDINARY else LONGEST * 2)
        post("traces", {"resourceSpans": [{"resource": resource(service), "scopeSpans": [{"spans": [long]}]}]})


def send_short_processes():
    """Three short processes, each with the one retry it added; the first ran before the time the panels are asked for."""
    for start in (NOW - 1200 * SECOND, NOW, NOW + SECOND):
        point = {"startTimeUnixNano": str(start), "timeUnixNano": str(start + 10**8), "asInt": "1"}
        data = {"aggregationTemporality": 1, "isMonotonic": True, "dataPoints": [{**point, "attributes": [attr("porelo.target", SHORT)]}]}
        measure = {"name": "porelo.http.client.retries", "unit": "{retry}", "sum": data}
        post("metrics", {"resourceMetrics": [{"resource": resource(SHORT), "scopeMetrics": [{"metrics": [measure]}]}]})


STORES = "/api/datasources/proxy/uid"


def kept(trace):
    """All that the three stores hold of what was planted, as they give it."""
    past, soon = NOW - 600 * SECOND, NOW + 600 * SECOND
    lines = urllib.parse.urlencode({"query": '{service_name="planted"}', "limit": 100, "start": past, "end": soon})
    series = urllib.parse.urlencode({"match[]": '{job="planted"}'})
    return {
        "traces": call(PAGE, "GET", f"{STORES}/traces/api/v2/traces/{trace}"),
        "log lines": call(PAGE, "GET", f"{STORES}/logs/loki/api/v1/query_range?{lines}"),
        "measures": call(PAGE, "GET", f"{STORES}/measures/api/v1/series?{series}"),
        "descriptions": call(PAGE, "GET", f"{STORES}/measures/api/v1/metadata"),
    }


def panels():
    """Each panel of each dashboard as the page gives it, with its dashboard's title."""
    for file in sorted((FILES / "dashboards").glob("*.json")):
        status, said = call(PAGE, "GET", f"/api/dashboards/uid/{file.stem}")
        if status != 200:
            faults.append(f"the page has no dashboard {file.stem}: {status} {said[:200]}")
            continue
        dashboard = json.loads(said)["dashboard"]
        constants = [v for v in dashboard.get("templating", {}).get("list", []) if v["type"] == "constant"]
        for panel in dashboard["panels"]:
            for target, constant in itertools.product(panel.get("targets", []), constants):
                target["query"] = target["query"].replace(f"${constant['name']}", constant["query"])
            if panel["type"] != "row":
                yield dashboard["title"], panel


def ask(panel, target, trace):
    """What one question of a panel gives, asked over the panel's own time or a quarter of an hour: frames, or the error."""
    since = panel.get("timeFrom", "15m")
    values = {"$service": OWN, "$target": OWN, "$call": CALL, "${least}": str(LONGEST * 0.8), "$trace": trace, "$__range": "900s"}
    asked = {**target, "intervalMs": 15000, "maxDataPoints": 500}
    for key in {"expr", "query"} & set(target):
        for name, value in values.items():
            asked[key] = asked[key].replace(name, value)
    if asked.get("query") == trace:
        # The page itself turns a question that is a trace's id into this kind.
        asked["queryType"] = "traceId"
    status, said = call(PAGE, "POST", "/api/ds/query", {"queries": [asked], "from": f"now-{since}", "to": "now"})
    answer = json.loads(said).get("results", {}).get(target["refId"], {}) if said.startswith("{") else {}
    if status != 200 or answer.get("error"):
        return [], f"{status} {answer.get('error') or said[:300]}"
    return [frame for frame in answer.get("frames", []) if frame["data"]["values"] and frame["data"]["values"][0]], ""


def numbers(frames, *marks):
    """The value of each row that carries every mark in a label or a column."""
    found = []
    for frame in frames:
        fields, columns = frame["schema"]["fields"], frame["data"]["values"]
        labels = [str(value).strip('"') for field in fields for value in (field.get("labels") or {}).values()]
        for row in zip(*columns):
            seen = labels + [str(value).strip('"').replace('\\"', '"') for value in row]
            if all(mark in seen for mark in marks):
                found.append(round(float(row[-1]), 3))
    return found


def wrong(title, panel, trace):
    """What a panel answers otherwise than was sent, by its question."""
    said = {}
    for target in panel["targets"]:
        ref, kind = target["refId"], target["datasource"]["type"]
        frames, error = ask(panel, target, trace)
        if error or not frames:
            said[ref] = error or "no row"
        elif kind == "prometheus":
            expected = SENT.get(panel["title"], TIMES).get(ref)
            got = numbers(frames, OWN)
            if not got or (expected is not None and got != [expected]):
                said[ref] = f"sent {expected}, reads {got}"
            if title == "Errors and limits" and ref == "E" and numbers(frames, SHORT) != [2]:
                said[ref] = f"two short processes in its time, one before it, reads {numbers(frames, SHORT)}"
        elif title == "The slowest calls":
            got = numbers(frames, *([OWN, CALL] if "$call" not in target["query"] else []))
            if not got or max(got) != LONGEST:
                said[ref] = f"the longest took {LONGEST} s, reads {got}"
            if "$call" not in target["query"]:
                waits = [names for names in WAITING if numbers(frames, *names)]
                if waits or not numbers(frames, *ORDINARY):
                    said[ref] = f"calls that wait are in it: {waits}; {ORDINARY}, which does not wait, reads {numbers(frames, *ORDINARY)}"
        elif kind == "loki" and f"{OWN}: an invented line" not in json.dumps(frames):
            said[ref] = f"the log line does not name its part: {json.dumps(frames)[:300]}"
    return said


def judge(trace, planted):
    """Every fault as things stand now."""
    seen = []
    said = call(PAGE, "GET", f"{STORES}/traces/api/v2/traces/{trace}")[1]
    missing = [key for key in KEYS if key != "service.name" and f"value-of-{key}" not in said]
    if missing or "unlisted-value" in said:
        seen.append(f"keys of the list that did not arrive: {missing}; one outside it did: {'unlisted-value' in said}")
    for name, own in planted.items():
        for store, (status, text) in kept(own).items():
            # Prometheus keeps no description of what comes in this way; were it to, no token may stand in one.
            if status != 200 or (f"planted-{name}" not in text and store != "descriptions"):
                seen.append(f"the {store} hold nothing planted for {name}: {status} {text[:200]}")
            if SECRET in text or "not.listed" in text or "not_listed" in text:
                seen.append(f"LEAK: the {store} hold the token {name} or a key outside the list")
    question = urllib.parse.urlencode({"query": f'porelo_http_client_retries_total{{job="{SHORT}"}}'})
    said = call(PAGE, "GET", f"{STORES}/measures/api/v1/query?{question}")[1]
    counts = [result["value"][1] for result in json.loads(said).get("data", {}).get("result", [])]
    if counts != ["3"]:
        seen.append(f"three short processes with one retry each count as {counts}")
    number = 0
    for title, panel in panels():
        number += 1
        said = wrong(title, panel, trace)
        if said:
            seen.append(f"{title} / {panel['title']}: {said}")
    # A call's link to another trace leads to this page, which sends a reader without the right home.
    status, said = call(PAGE, "GET", "/explore")
    if status != 200:
        seen.append(f"a reader does not reach the page a link between traces opens: {status} {said[:200]}")
    for path, body in WRITES.items():
        status, said = call(PAGE, "POST", path, body)
        if status != 403:
            seen.append(f"a reader's write to {path} is not refused with 403: {status} {said[:200]}")
    status, said = call(PAGE, "POST", "/api/query-history", HISTORY)
    if status < 400:
        seen.append(f"the page keeps a history of a reader's questions: {status} {said[:200]}")
    if number < 20:
        seen.append(f"only {number} panels were asked")
    return seen, number


def main():
    """Sends once, then asks until all is there or a minute has passed."""
    trace = os.urandom(16).hex()
    planted = {name: os.urandom(16).hex() for name in TOKENS}
    send_short_processes()
    send_measures()
    send_every_key(trace)
    send_slow_calls()
    for name, token in TOKENS.items():
        send_token(name, token, planted[name])
    end = time.monotonic() + 60
    while True:
        time.sleep(5)
        seen, number = judge(trace, planted)
        if not seen or time.monotonic() > end:
            break
    for fault in faults + seen:
        print(fault)
    if faults or seen:
        sys.exit(1)
    print(f"{number} panels give what was sent, {len(KEYS)} keys arrive, {len(TOKENS)} planted tokens reach no store; trace {trace}")


main()
