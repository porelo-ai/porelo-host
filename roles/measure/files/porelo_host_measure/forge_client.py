"""The measure program's own calls to the host's forge: through its socket as its admin, and the job load's calls."""

import json

JOB_SOURCE = "https://github.com/porelo-ai/porelo-buildtools.git"
JOB_TAG = "v0.5.1"
JOB_TREE = "61d76cd46270b88299b227928d49cfffa6143d45"
JOB_REPOSITORY = "porelo-admin/measure-jobs"


def forge(machine, method, route, body=None):
    """Ask the host's forge as its admin, through its socket; the token goes to curl on standard input only."""
    uid = machine.account("porelo-forge")
    home = next(
        (
            line.split(":")[5]
            for line in (machine.read("/etc/passwd") or "").splitlines()
            if line.startswith("porelo-forge:")
        ),
        None,
    )
    token = (machine.read(f"{home}/.config/porelo-forge/api.token") or "").strip() if home else ""
    if uid is None or not token:
        raise ValueError("the host's forge has no admin token")
    words = [
        "curl",
        "-sS",
        "--max-time",
        "120",
        "-K",
        "-",
        "--unix-socket",
        f"/run/user/{uid}/porelo-forge/http.sock",
    ]
    words += ["-X", method, "-H", "Content-Type: application/json", "-w", "\n%{http_code}"]
    words += ["-d", json.dumps(body)] if body is not None else []
    code, output = machine.command(
        [*words, f"http://localhost/api/v1/{route}"], 180, f'header = "Authorization: token {token}"\n'
    )
    text, unused, status = output.rpartition("\n")
    if code != 0 or not status.strip().isdigit():
        return 0, None
    try:
        return int(status), json.loads(text) if text.strip().startswith(("{", "[")) else None
    except json.JSONDecodeError:
        return int(status), None


def carry_tree(machine):
    """The pinned tag carried onto the forge as a repository and a branch; None, or why it could not be."""
    code, unused = machine.forge("POST", "repos/migrate", {
        "clone_addr": JOB_SOURCE, "repo_owner": "porelo-admin", "repo_name": "measure-jobs", "service": "git",
    })  # fmt: skip
    if code != 201:
        return f"the build's repository could not be carried onto the forge ({code})"
    code, branch = machine.forge("POST", f"repos/{JOB_REPOSITORY}/branches", {
        "new_branch_name": "measure", "old_ref_name": JOB_TAG,
    })  # fmt: skip
    if code != 201 or ((branch or {}).get("commit") or {}).get("id") != JOB_TREE:
        return f"the pinned tag {JOB_TAG} is not the tree it names"
    return None


WORKFLOW = f"repos/{JOB_REPOSITORY}/contents/.forgejo/workflows/measure.yml"


def commit_workflow(machine, content, subject, change):
    """The build's workflow committed to the branch, made new or, for a change, over the file's present one; the
    commit's id, or None and why."""
    sha = None
    if change:
        sha = (machine.forge("GET", f"{WORKFLOW}?ref=measure")[1] or {}).get("sha")
        if not sha:
            return None, "the cold run's workflow could not be read back to change it"
    code, made = machine.forge("PUT" if sha else "POST", WORKFLOW, {
        "branch": "measure", "content": content, "message": f"measure: {subject}", **({"sha": sha} if sha else {}),
    })  # fmt: skip
    commit = ((made or {}).get("commit") or {}).get("sha")
    if code not in (200, 201) or not commit:
        return None, f"the workflow could not be committed ({code})"
    return commit, None


def workflow_runs(machine, commit):
    """The rows of the forge's runs of one commit; a job has a row only once the runner took it."""
    runs = (machine.forge("GET", f"repos/{JOB_REPOSITORY}/actions/tasks")[1] or {}).get("workflow_runs") or []
    return [r for r in runs if r.get("head_sha") == commit]


def drop_repository(machine):
    """The build's repository taken off the forge."""
    machine.forge("DELETE", f"repos/{JOB_REPOSITORY}")
