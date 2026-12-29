"""up prepares a machine with Porelo's setup script alone, and says in one line why where that failed."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
VARS = yaml.safe_load((ROOT / "roles/porelo/vars/main.yml").read_text())
ANSWER = '{"v":1,"changed":%s,"parts":[%s]}'


def prepare(tmp_path, answers, **variables):
    """Runs prepare.yml with a stand-in for the program, which gives one answer after the other; its calls come back."""
    role = tmp_path / "roles/porelo"
    for part in ("tasks", "vars", "defaults"):
        shutil.copytree(ROOT / "roles/porelo" / part, role / part)
    (role / "files").mkdir()
    for number, (code, out, err) in enumerate(answers):
        (tmp_path / f"{number}.out").write_text(out)
        (tmp_path / f"{number}.err").write_text(err)
        (tmp_path / f"{number}.code").write_text(str(code))
    (role / "files/porelo-host-setup").write_text(
        "import pathlib, sys\n"
        f"top = pathlib.Path({str(tmp_path)!r})\n"
        "calls = top / 'calls'\n"
        "number = len(calls.read_text().splitlines()) if calls.exists() else 0\n"
        "calls.open('a').write(' '.join(sys.argv[1:]) + '\\n')\n"
        "sys.stdout.write((top / f'{number}.out').read_text())\n"
        "sys.stderr.write((top / f'{number}.err').read_text())\n"
        "sys.exit(int((top / f'{number}.code').read_text()))\n"
    )
    limits = {"__porelo_host_limits": dict.fromkeys(["services", "machines", "polling", "retries"], "0.01")}
    play = {
        "hosts": "localhost",
        "connection": "local",
        "gather_facts": False,
        "vars_files": [str(ROOT / "playbooks/vars/limits.yml")],
        "vars": variables,
        "tasks": [{"ansible.builtin.include_role": {"name": "porelo", "tasks_from": "prepare"}}],
    }
    (tmp_path / "play.yml").write_text(yaml.safe_dump([play]))
    done = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", "-e", json.dumps(limits), str(tmp_path / "play.yml")],
        env={**os.environ, "ANSIBLE_ROLES_PATH": str(tmp_path / "roles"), "ANSIBLE_LOCALHOST_WARNING": "false"},
        capture_output=True,
        text=True,
        check=False,
        timeout=50,
    )
    calls = (tmp_path / "calls").read_text().splitlines() if (tmp_path / "calls").exists() else []
    return done.returncode, done.stdout + done.stderr, calls


@pytest.mark.parametrize("changed", [True, False])
def test_up_asks_for_the_key_the_source_and_podman_alone_and_reports_the_script_s_own_change(tmp_path, changed):
    answer = ANSWER % (("true", '"key"') if changed else ("false", ""))
    code, output, calls = prepare(tmp_path, [(0, answer, "")], porelo_host_distribution="snapshots")
    assert code == 0, output
    assert f"changed={int(changed)} " in output
    (call,) = calls
    assert call.split(" -- ")[1] == (
        "--without account --without porelo --without filter --unsafe-confirmed --distribution snapshots --json"
    )
    assert f"--floor {VARS['__porelo_setup_floor']} " in call
    assert f"/roles/porelo/files/porelo-setup.sh --sha256 {VARS['__porelo_setup_script']['sha256']} " in call


def test_a_handed_over_script_comes_with_its_own_digest(tmp_path):
    given = {"porelo_local_setup_script": "/root/handed.sh", "porelo_local_setup_sha256": "a" * 64}
    code, output, calls = prepare(tmp_path, [(0, ANSWER % ("false", ""), "")], **given)
    assert code == 0 and f"--carried /root/handed.sh --sha256 {'a' * 64} " in calls[0], output


def test_the_check_changes_nothing_and_asks_for_nothing(tmp_path):
    code, output, calls = prepare(tmp_path, [(0, "", "")], porelo_prepare_check=True)
    assert code == 0 and "changed=0 " in output, output
    assert calls[0].endswith(" --check") and "--without" not in calls[0]


@pytest.mark.parametrize("code", ["2", "3", "4", "5", "6", "70", "75", "9"])
def test_each_exit_code_stops_up_at_once_with_its_meaning_and_the_script_s_words(tmp_path, code):
    status, output, calls = prepare(tmp_path, [(code, "", "the marker of the script\n")])
    assert status != 0 and len(calls) == 1
    assert VARS["__porelo_setup_ends"].get(code, "failed with exit code 9") in output
    assert "the marker of the script" in output


@pytest.mark.parametrize(
    "words,again",
    [
        ("curl: (22) The requested URL returned error: 504", True),
        ("curl: (6) Could not resolve host: packages.example.org", True),
        ("curl: (56) Recv failure: Connection reset by peer", True),
        ("E: Failed to fetch http://192.0.2.1/InRelease  Connection timed out", True),
        ("curl: (22) The requested URL returned error: 404", False),
        ("curl: (60) SSL certificate problem: unable to get local issuer certificate", False),
    ],
)
def test_only_a_network_that_failed_is_asked_again(tmp_path, words, again):
    answers = [(100, "", words + "\n"), (0, ANSWER % ("true", '"key"'), "")]
    code, output, calls = prepare(tmp_path, answers)
    assert (len(calls), code == 0) == ((2, True) if again else (1, False)), output


def test_no_role_adds_porelo_s_key_or_source_itself():
    """Prevent two hands on the same files, of which the record would name one."""
    texts = {path: path.read_text() for path in (ROOT / "roles").glob("*/tasks/**/*.yml")}
    assert len(texts) > 40
    named = [path for path, text in texts.items() if "sources.list.d/porelo" in text or "keyrings/porelo" in text]
    assert named == []


def test_up_judges_the_script_before_its_first_change_and_runs_it_before_the_first_package():
    tasks = yaml.safe_load((ROOT / "playbooks/up.yml").read_text())[0]["tasks"]
    names = [task["name"] for task in tasks]
    judged, kept, prepared, packages = (
        names.index(name)
        for name in (
            "Judge the setup script that prepares this machine",
            "Keep the settings this run reads, for the installation's root entry",
            "Prepare the machine with Porelo's setup script",
            "Install the host's packages",
        )
    )
    assert judged < kept < prepared < packages
    assert (
        tasks[judged]["vars"]["porelo_prepare_check"] is True and "porelo_prepare_check" not in tasks[prepared]["vars"]
    )
