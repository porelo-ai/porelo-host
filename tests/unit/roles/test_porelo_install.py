"""Guard what up installs for the people's Porelo beside what Porelo's setup script brings."""

from ast import literal_eval
from pathlib import Path
import subprocess
import sys

import jinja2
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_up_installs_the_message_filter_only_where_the_features_name_it():
    for features, there in ((("filter",), True), ((), False)):
        installs = program_installs(role_values("releases", features=features))
        names = {name for names, state in installs for name in names}
        assert "porelo=0.5.0" in names and ("porelo-message-sluice-filter" in names) is there


def test_up_installs_none_of_the_packages_porelo_s_setup_script_brings():
    """Prevent a package recorded by neither hand, or by both."""
    installs = program_installs(role_values("releases")) + program_installs(role_values("snapshots"))
    names = {name for given, state in installs for name in given}
    texts = "".join(
        (ROOT / path).read_text() for path in ("roles/porelo/tasks/install.yml", "roles/base/vars/main.yml")
    )
    for package in ("podman", "uidmap", "slirp4netns", "passt", "catatonit"):
        assert package not in names and f"'{package}'" not in texts


def test_up_installs_every_published_agent_as_the_repository_lists_them():
    """Prevent a list kept by hand from missing a new agent, or the acceptance suite's stub from being installed.

    The operator's decision: up installs every published agent package. Each declares Provides: porelo-agent, the
    stub deliberately not, which is how Porelo's setup script and daemon read the repository as the catalogue.
    """
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    reads = [task for task in tasks if "apt-cache showpkg porelo-agent" in str(task.get("ansible.builtin.command"))]
    assert len(reads) == 1 and reads[0].get("changed_when") is False
    names = [task for task in tasks if reads[0]["register"] in str(task.get("ansible.builtin.set_fact", {}))]
    assert len(names) == 1
    (fact,) = names[0]["ansible.builtin.set_fact"]
    installs = [task for task in tasks if task.get("ansible.builtin.apt", {}).get("name") == "{{ " + fact + " }}"]
    assert len(installs) == 1
    assert tasks.index(reads[0]) < tasks.index(names[0]) < tasks.index(installs[0])


@pytest.mark.parametrize("relation,accepted", [("older", False), ("equal", True), ("newer", True)])
def test_up_refuses_an_older_host_program_with_both_versions(tmp_path, monkeypatch, relation, accepted):
    """Prevent incompatible privileged commands being started after an incomplete package upgrade."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    monkeypatch.setenv("PATH", str(tmp_path))
    required = role_values("releases", porelo_host_version="0.5.2")["porelo_host_version"]
    installed = {"older": "0~older", "equal": required, "newer": "9999"}[relation]
    calls = tmp_path / "dpkg-arguments"
    dpkg = tmp_path / "dpkg"
    dpkg.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        f"expected = {['--compare-versions', installed, 'ge', required]!r}\n"
        "if sys.argv[1:] != expected: sys.exit(2)\n"
        f"pathlib.Path({str(calls)!r}).write_text('called')\n"
        f"sys.exit({0 if accepted else 1})\n"
    )
    dpkg.chmod(0o755)
    compare = next(t for t in tasks if t.get("register") == "__porelo_host_version_comparison")
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    values = {"porelo_host_version": required, "__porelo_host_package": {"stdout": installed}}
    argv = [env.from_string(arg).render(**values) for arg in compare["ansible.builtin.command"]["argv"]]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert calls.read_text() == "called", "the comparison must use the isolated stand-in, never a host dpkg"
    assert (done.returncode == 0) is accepted, (argv, done.stderr)
    refusal = next(
        t["ansible.builtin.assert"]
        for t in tasks
        if "version" in t.get("name", "").lower() and "ansible.builtin.assert" in t
    )
    values["__porelo_host_version_comparison"] = {"rc": done.returncode}
    assert env.compile_expression(refusal["that"])(**values) is accepted
    message = env.from_string(refusal["fail_msg"]).render(**values)
    assert installed in message and required in message
    releases = role_values("releases", porelo_host_version=required)
    names = {name for names, state in program_installs(releases) for name in names}
    assert "porelo-host=" + required in names


ENV = jinja2.Environment(undefined=jinja2.StrictUndefined)
# Ansible's bool filter, which reads a rendered "True" or "False" back as the truth it names.
ENV.filters["bool"] = lambda value: (
    value if isinstance(value, bool) else str(value).strip().lower() in ("true", "yes", "1")
)


def rendered(text, values):
    """A template as Ansible renders it, a list-like result read back as the list it names."""
    value = ENV.from_string(text).render(**values)
    return literal_eval(value) if value.startswith("[") else value


def role_values(channel, features=("filter",), **given):
    """The porelo role's install values for an inventory naming a channel, its features and, maybe, versions."""
    defaults = yaml.safe_load((ROOT / "roles/porelo/defaults/main.yml").read_text())
    names = yaml.safe_load((ROOT / "roles/porelo/vars/main.yml").read_text())
    values = {
        "porelo_host_installation": "host",
        "porelo_host_distribution": channel,
        "porelo_local_packages": "",
        "porelo_host_features": list(features),
    }
    values |= yaml.safe_load((ROOT / "playbooks/vars/forge.yml").read_text())
    values["porelo_distribution"] = rendered(defaults["porelo_distribution"], values)
    for key in ("porelo_version", "porelo_host_version", "porelo_planner_version"):
        values[key] = given.get(key, rendered(defaults[key], values))
    for key in (
        "__porelo_adapter_packages",
        "__porelo_pinned_programs",
        "__porelo_newest_programs",
        "__porelo_host_floor",
    ):
        if key in names:
            values[key] = rendered(names[key], values)
    return values


def with_task_vars(task, values):
    """The values as a task sees them, its own vars rendered over the role's."""
    seen = dict(values)
    for key, text in (task.get("vars") or {}).items():
        seen[key] = rendered(text, seen) if isinstance(text, str) else text
    return seen


def planner_installed(version):
    """What the planner's dpkg-query answers: installed at a version, or not there (no stdout, exit 1)."""
    return {"stdout": f"install ok installed|{version}", "rc": 0} if version else {"stdout": "", "rc": 1}


def runs(task, values):
    """Whether a task's when holds for these values."""
    values = with_task_vars(task, values)
    conditions = task.get("when", [])
    conditions = [conditions] if isinstance(conditions, str) else conditions
    return all(ENV.compile_expression(condition)(**values) for condition in conditions)


def program_installs(values):
    """Each apt install of Porelo's own programs that runs: the names it gives apt and the state it asks."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    installs = []
    for task in tasks:
        apt = task.get("ansible.builtin.apt", {})
        programs = ("__porelo_named_programs", "__porelo_pinned_programs", "__porelo_newest_programs")
        if "name" not in apt or not any(word in str(apt["name"]) for word in programs) or not runs(task, values):
            continue
        name, values = apt["name"], with_task_vars(task, values)
        names = rendered(name, values) if isinstance(name, str) else [rendered(item, values) for item in name]
        installs.append((names, apt.get("state", "present")))
    return installs


@pytest.mark.parametrize("installation", ["host", "local"])
def test_a_host_gets_the_root_entry_that_takes_it_off_again(installation):
    """Prevent an organization's server that nobody can ask before Porelo is taken off; a local one came with it."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    named = [task for task in tasks if "porelo-host-collection" in str(task)]
    assert [next(iter(set(task) & {"ansible.builtin.include_role", "ansible.builtin.apt"})) for task in named] == [
        "ansible.builtin.include_role",
        "ansible.builtin.apt",
    ], "recorded, then installed"
    values = {"porelo_host_installation": installation}
    assert all(runs(task, values) == (installation == "host") for task in named)


def test_the_snapshots_channel_without_versions_installs_its_newest():
    """Prevent up failing on the release pin porelo=0.5.0, which the snapshots channel does not hold."""
    values = role_values("snapshots")
    installs = program_installs(values)
    newest = {name for names, state in installs if state == "latest" for name in names}
    assert {"porelo", "porelo-host", "porelo-planner"} <= newest, installs
    named = [name for names, state in installs for name in names if "=" in name]
    assert not named, "no version may be pinned the inventory did not name"


def test_the_forges_adapter_is_raised_in_one_call_with_porelo_and_nothing_goes():
    """Prevent a standing machine whose porelo is raised beside an old adapter, or whose adapter apt takes off: every
    push, pull and build reading at its forge would be refused."""
    installs = program_installs(role_values("snapshots", features=("forge",)))
    (newest,) = [names for names, state in installs if state == "latest"]
    assert {"porelo", "porelo-adapter-forgejo"} <= set(newest), installs
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    calls = [
        t["ansible.builtin.apt"] for t in tasks if "_programs" in str(t.get("ansible.builtin.apt", {}).get("name"))
    ]
    assert len(calls) == 2, "the named versions' call and the newest ones'"
    assert all(call.get("fail_on_autoremove") is True for call in calls), "apt may take off an adapter porelo breaks"


@pytest.mark.parametrize(
    ("features", "given"),
    [(("matrix",), {}), (("forge",), {"porelo_version": "0.5.1~snapshot.700"})],
    ids=["no forge", "a named porelo"],
)
def test_no_adapter_is_raised_without_a_forge_or_past_a_named_porelo(features, given):
    """Prevent an adapter newer than the porelo an inventory names, which that porelo refuses."""
    names = {
        n for names, state in program_installs(role_values("snapshots", features=features, **given)) for n in names
    }
    assert not [name for name in names if name.startswith("porelo-adapter-")], names


@pytest.mark.parametrize("installation", ["host", "local"])
def test_a_forge_brings_its_adapter_on_both_kinds_of_installation(installation):
    """Prevent a local installation's forge without the adapter that Porelo needs to use a person's token there."""
    install = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    up = yaml.safe_load((ROOT / "playbooks/up.yml").read_text())
    with_set_up = [t for t in install if "forge_adapter.yml" in str(t.get("ansible.builtin.include_tasks"))]
    later = [
        t
        for play in up
        for t in play["tasks"]
        if t.get("ansible.builtin.include_role", {}).get("tasks_from") == "forge_adapter"
    ]
    values = role_values("snapshots", features=("forge",)) | {"porelo_host_installation": installation}
    values |= {"__porelo_host_changing": ["forge"], "__porelo_host_set_up": False}
    assert len(with_set_up) == len(later) == 1
    assert runs(with_set_up[0], values) and runs(later[0], values)


def refusals(values):
    """The fail messages of the asserts at the head of install.yml, before its first download, that fail here."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    failing = []
    for task in tasks:
        if "ansible.builtin.assert" not in task:
            break
        seen = with_task_vars(task, values)
        that = task["ansible.builtin.assert"]["that"]
        that = [that] if isinstance(that, str) else that
        if runs(task, values) and not all(ENV.compile_expression(t)(**seen) for t in that):
            failing.append(rendered(task["ansible.builtin.assert"]["fail_msg"], seen))
    return failing


def test_the_releases_channel_without_a_released_host_program_is_refused_before_anything_is_installed():
    """Prevent up on the releases channel installing a snapshot its index does not list, and failing late."""
    values = role_values("releases")
    assert values["porelo_host_version"] == "", "no snapshot version stands as the releases channel's default"
    (refused,) = refusals(values)
    assert "releases" in refused and "porelo-host" in refused and "porelo_host_version" in refused, refused


@pytest.mark.parametrize(
    "channel,host_version,local",
    [("releases", "0.5.2", ""), ("snapshots", None, ""), ("releases", None, "/root/porelo-packages")],
    ids=["a host program named", "the snapshots channel", "local packages"],
)
def test_the_releases_refusal_lets_a_named_or_handed_over_host_program_pass(channel, host_version, local):
    """Prevent the refusal stopping a host whose porelo-host is named or brought along."""
    values = role_values(channel, **({"porelo_host_version": host_version} if host_version else {}))
    values["porelo_local_packages"] = local
    assert refusals(values) == []


@pytest.mark.parametrize(
    "channel,given",
    [
        ("releases", {"porelo_host_version": "0.5.2"}),
        (
            "snapshots",
            {
                "porelo_version": "0.5.1~snapshot.600",
                "porelo_host_version": "0.5.1~snapshot.601",
                "porelo_planner_version": "0.1.0~snapshot.176",
            },
        ),
        ("releases", {"porelo_host_version": "0.5.2", "porelo_planner_version": "0.1.0"}),
    ],
    ids=["the release's pin and a named host program", "versions an inventory names", "a planner version named"],
)
def test_pinned_versions_are_installed_exactly(channel, given):
    """Prevent a host taking another version than the release or the inventory names."""
    values = role_values(channel, **given)
    installs = program_installs(values)
    names = {name for names, state in installs for name in names}
    assert {"porelo=" + values["porelo_version"], "porelo-host=" + values["porelo_host_version"]} <= names
    if values["porelo_planner_version"]:
        assert "porelo-planner=" + values["porelo_planner_version"] in names
    assert not [names for names, state in installs if state == "latest"], "nothing named is upgraded past its pin"


def test_the_newest_versions_taken_are_named_on_a_note_line():
    """Prevent a host running snapshots nobody can name afterwards."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    notes = [task for task in tasks if "porelo_host_note" in task.get("tags", [])]
    assert len(notes) == 1
    values = role_values("snapshots")
    values["__porelo_package"] = {"stdout": "0.5.1~snapshot.612"}
    values["__porelo_host_package"] = {"stdout": "0.5.1~snapshot.613"}
    values["__porelo_planner_package"] = planner_installed("0.1.0~snapshot.176")
    assert runs(notes[0], values)
    message = rendered(notes[0]["ansible.builtin.debug"]["msg"], with_task_vars(notes[0], values))
    assert "0.5.1~snapshot.612" in message and "0.5.1~snapshot.613" in message and "snapshots" in message
    assert "porelo-planner 0.1.0~snapshot.176." in message, message
    pinned = role_values("releases", porelo_host_version="0.5.2", porelo_planner_version="0.1.0")
    pinned["__porelo_planner_package"] = planner_installed("0.1.0")
    assert not runs(notes[0], pinned), "a pinned host says nothing"


def test_the_releases_channel_without_a_planner_version_installs_no_planner_and_says_so():
    """Prevent up on the releases channel failing on a planner the channel does not publish, or leaving it unsaid."""
    values = role_values("releases")
    assert values["porelo_planner_version"] == ""
    names = {name for names, state in program_installs(values) for name in names}
    assert not {name for name in names if name.startswith("porelo-planner")}, names
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    (note,) = [task for task in tasks if "porelo_host_note" in task.get("tags", [])]
    values["__porelo_package"] = {"stdout": "0.5.0"}
    values["__porelo_host_package"] = {"stdout": "0.5.1~snapshot.575"}
    values["__porelo_planner_package"] = planner_installed("")
    assert runs(note, values)
    assert "no porelo-planner" in rendered(note["ansible.builtin.debug"]["msg"], with_task_vars(note, values))
    (read,) = [task for task in tasks if task.get("register") == "__porelo_planner_package"]
    assert "when" not in read, "the planner's state is read on every channel, installed or not"
    failed = ENV.compile_expression(read["failed_when"])
    assert not failed(__porelo_planner_package={"rc": 1}), "a planner not installed is no failure"
    assert failed(__porelo_planner_package={"rc": 2}), "dpkg-query failing otherwise stops up"


def test_a_planner_handed_over_on_the_releases_channel_is_not_denied_on_the_note_line():
    """Prevent the note line saying no planner was installed when local packages brought one."""
    values = role_values("releases", porelo_host_version="0.5.2")
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    (note,) = [task for task in tasks if "porelo_host_note" in task.get("tags", [])]
    values["__porelo_package"] = {"stdout": "0.5.0"}
    values["__porelo_host_package"] = {"stdout": "0.5.1~snapshot.575"}
    values["__porelo_planner_package"] = planner_installed("0.1.0~snapshot.200")
    assert not runs(note, values), "a releases host whose planner came along has nothing new to say"


def test_the_newest_host_program_is_held_to_the_collections_floor():
    """Prevent a snapshots channel serving a host program older than the verbs the collection calls, among them the
    identity export and import a re-rented host needs, the starts hold down needs, the follow refused during that hold
    and the central forge's adapter read from the settings, which a host would otherwise miss only at the import or at
    down."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    compare = next(t for t in tasks if t.get("register") == "__porelo_host_version_comparison")
    values = role_values("snapshots")
    values["__porelo_host_package"] = {"stdout": "0.5.1~snapshot.613"}
    argv = [rendered(arg, values) for arg in compare["ansible.builtin.command"]["argv"]]
    # 714 is the oldest published porelo-host that reads the central forge's adapter from the organization's settings.
    assert argv[-1] == values["__porelo_host_floor"] == "0.5.1~snapshot.718", argv


def test_a_host_program_too_old_for_the_fetch_bound_is_refused_before_its_settings_are_written():
    """Prevent a host program stopping on every call, since an older one refuses the whole file for the unknown key."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    floor = yaml.safe_load((ROOT / "roles/porelo/vars/main.yml").read_text())["__porelo_fetch_floor"]
    compare = next(t for t in tasks if t.get("register") == "__porelo_fetch_comparison")
    refusal = next(t for t in tasks if "__porelo_fetch_comparison.rc" in str(t.get("ansible.builtin.assert")))
    written = next(t for t in tasks if t.get("ansible.builtin.copy", {}).get("dest") == "/etc/porelo-host/host.yml")
    installed = [t for t in tasks if t.get("register") == "__porelo_host_package"][0]
    assert tasks.index(installed) < tasks.index(compare) < tasks.index(refusal) < tasks.index(written)
    values = {"__porelo_host_package": {"stdout": "0.5.1"}, "__porelo_fetch_floor": floor, "ansible_check_mode": False}
    given = values | {"porelo_host_fetch_gigabytes": 25}
    argv = [rendered(arg, given) for arg in compare["ansible.builtin.command"]["argv"]]
    assert argv == ["dpkg", "--compare-versions", "0.5.1", "ge", floor]
    for task in (compare, refusal):
        assert runs(task, given) and not runs(task, values), "a host without the setting may stay on an older one"
    for code, accepted in ((0, True), (1, False)):
        given["__porelo_fetch_comparison"] = {"rc": code}
        assert ENV.compile_expression(refusal["ansible.builtin.assert"]["that"])(**given) is accepted
    said = rendered(refusal["ansible.builtin.assert"]["fail_msg"], given)
    assert "porelo_host_fetch_gigabytes" in said and "0.5.1" in said and floor in said


def test_local_installation_refreshes_its_new_repository_before_dependencies():
    """Prevent fresh hosts from failing to resolve dependencies of the supplied local packages."""
    tasks = yaml.safe_load((ROOT / "roles/porelo/tasks/install.yml").read_text())
    refresh = next(
        i for i, t in enumerate(tasks) if t.get("ansible.builtin.include_role", {}).get("tasks_from") == "apt_update"
    )
    install = next(
        i for i, t in enumerate(tasks) if "apt-get" in str(t.get("ansible.builtin.command", {}).get("argv", ""))
    )
    assert refresh < install
