"""base's feature record, run by the real ansible-playbook under a test root in place of /."""

import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).parent


def record(root, feature, state):
    """Runs the record for one feature and state under root and returns its exit code and output."""
    (root / "etc/tmpfiles.d").mkdir(parents=True, exist_ok=True)
    done = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(HERE / "plays" / "feature.yml"),
            "-e",
            json.dumps(
                {
                    "__base_feature": feature,
                    "__base_feature_state": state,
                    "__base_feature_root": str(root),
                    "__base_feature_tmpfiles_create": False,
                    "__base_feature_owner": "",
                }
            ),
        ],
        env=dict(os.environ, ANSIBLE_NOCOLOR="1"),
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


def state_of(root, feature):
    path = root / "etc/porelo-host/features" / f"{feature}.json"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n") and text.count("\n") == 1, text
    assert path.stat().st_mode & 0o777 == 0o644, oct(path.stat().st_mode)
    return json.loads(text)


def tmpfiles(root, feature):
    return root / "etc/tmpfiles.d" / f"porelo-feature-{feature}.conf"


def test_the_start_of_an_install_records_installing_and_makes_no_lock_file_yet(tmp_path):
    code, output = record(tmp_path, "forge", "installing")
    assert code == 0, output
    assert state_of(tmp_path, "forge") == {"feature": "forge", "state": "installing"}
    assert not tmpfiles(tmp_path, "forge").exists()


def test_the_end_of_an_install_writes_the_lock_files_lines_and_records_installed(tmp_path):
    record(tmp_path, "vm-pool", "installing")
    code, output = record(tmp_path, "vm-pool", "installed")
    assert code == 0, output
    assert state_of(tmp_path, "vm-pool") == {"feature": "vm-pool", "state": "installed"}
    assert tmpfiles(tmp_path, "vm-pool").read_text(encoding="utf-8") == (
        "f /run/porelo-features/vm-pool.lock 0644 root root -\n" "d /run/porelo-features/vm-pool.d 1777 root root -\n"
    )
    assert tmpfiles(tmp_path, "vm-pool").stat().st_mode & 0o777 == 0o644


def test_a_removal_records_removing_only_for_a_feature_that_has_a_record(tmp_path):
    code, output = record(tmp_path, "matrix", "removing")
    assert code == 0, output
    assert state_of(tmp_path, "matrix") is None
    record(tmp_path, "matrix", "installed")
    record(tmp_path, "matrix", "removing")
    assert state_of(tmp_path, "matrix") == {"feature": "matrix", "state": "removing"}


def test_the_end_of_a_removal_takes_the_lines_the_lock_file_the_holders_and_the_record(tmp_path):
    record(tmp_path, "kvm", "installed")
    lock = tmp_path / "run/porelo-features/kvm.lock"
    holders = tmp_path / "run/porelo-features/kvm.d"
    holders.mkdir(parents=True)
    lock.touch()
    (holders / "alice-1-2.json").write_text("{}", encoding="utf-8")
    record(tmp_path, "kvm", "removing")
    code, output = record(tmp_path, "kvm", "absent")
    assert code == 0, output
    assert not tmpfiles(tmp_path, "kvm").exists()
    assert not lock.exists() and not holders.exists()
    assert state_of(tmp_path, "kvm") is None


def test_an_unknown_feature_or_state_stops_before_anything_is_written(tmp_path):
    code, output = record(tmp_path, "filter", "installed")
    assert code != 0 and "filter" in output, output
    code, output = record(tmp_path, "forge", "partial")
    assert code != 0 and "partial" in output, output
    assert not (tmp_path / "etc/porelo-host").exists()


# up run again on a host that stands must change nothing, so an installed feature is not set back to installing.
def test_a_run_over_an_installed_feature_keeps_it_installed_and_changes_nothing(tmp_path):
    assert record(tmp_path, "matrix", "installed")[0] == 0
    path = tmp_path / "etc/porelo-host/features/matrix.json"
    before = path.stat().st_mtime_ns
    code, output = record(tmp_path, "matrix", "installing")
    assert code == 0, output
    assert state_of(tmp_path, "matrix") == {"feature": "matrix", "state": "installed"}
    assert path.stat().st_mtime_ns == before, output
    code, output = record(tmp_path, "matrix", "installed")
    assert code == 0 and "changed=0" in output, output


def test_a_run_over_an_install_that_stopped_halfway_records_installing_again(tmp_path):
    assert record(tmp_path, "kvm", "installing")[0] == 0
    code, output = record(tmp_path, "kvm", "installing")
    assert code == 0 and "changed=0" in output, output
    assert state_of(tmp_path, "kvm") == {"feature": "kvm", "state": "installing"}
