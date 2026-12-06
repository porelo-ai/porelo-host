"""The measure program's own calls to the host's forge: through its socket as its admin, and the job load's calls."""

import json
import sys

from .retry import FIRST_PAUSE, TRIES, retried

JOB_SOURCE = "https://github.com/porelo-ai/porelo-buildtools.git"
JOB_TAG = "v0.5.1"
JOB_TREE = "61d76cd46270b88299b227928d49cfffa6143d45"
JOB_REPOSITORY = "porelo-admin/measure-jobs"


# A lookup's answer when it could not be asked: neither there nor gone, so nothing is made over it.
UNKNOWN = object()


def lost(code):
    """A call that got no answer or a server's failure: what it did on the forge, if anything, is not known."""
    return code == 0 or code >= 500


def forge(machine, method, route, body=None):
    """Ask the host's forge as its admin, through its socket; a read that got no answer or a 5xx is tried again with
    growing pauses, a write never; the token goes to curl on standard input only."""
    if method != "GET":
        return ask(machine, method, route, body)

    def once():
        answer = ask(machine, method, route, body)
        return answer, f"status {answer[0]}", lost(answer[0])

    return retried(machine, f"GET {route.split('?')[0]}", once)


def ask(machine, method, route, body=None):
    """One call to the host's forge; status 0 where there was no answer."""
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


def created(machine, what, method, route, body, found):
    """Make one thing on the forge, never blind twice: where the answer is lost or a 5xx, the forge is asked for the
    thing first (found returns its answer, None where it is not there, or UNKNOWN where the lookup itself got no
    answer), and only a thing shown not to be there is made again."""
    pause = FIRST_PAUSE
    for number in range(1, TRIES + 1):
        code, answer = machine.forge(method, route, body)
        if not lost(code):
            return code, answer
        last = number == TRIES
        print(
            f"porelo-host-measure: {what}: try {number} of {TRIES} got status {code}"
            + ("; giving up" if last else f"; looking for it, then again in {pause} s"),
            file=sys.stderr,
        )
        if last:
            break
        machine.pause(pause)
        pause *= 2
        there = found(machine)
        if there is UNKNOWN:
            print(f"porelo-host-measure: {what}: the lookup got no answer either; giving up", file=sys.stderr)
            break
        if there is not None:
            return 201 if method == "POST" else 200, there
    return code, answer


def looked_up(code, there):
    """A lookup's answer: the thing, None where the forge says it is not there, UNKNOWN for anything else."""
    if code == 200:
        return there or {}
    return None if code == 404 else UNKNOWN


def carry_tree(machine):
    """The pinned tag carried onto the forge as a repository and a branch; None, or why it could not be."""

    def repository(machine):
        return looked_up(*machine.forge("GET", f"repos/{JOB_REPOSITORY}"))

    def branch_there(machine):
        return looked_up(*machine.forge("GET", f"repos/{JOB_REPOSITORY}/branches/measure"))

    code, unused = created(machine, "carry the repository", "POST", "repos/migrate", {
        "clone_addr": JOB_SOURCE, "repo_owner": "porelo-admin", "repo_name": "measure-jobs", "service": "git",
    }, repository)  # fmt: skip
    if code != 201:
        return f"the build's repository could not be carried onto the forge ({code})"
    code, branch = created(machine, "make the branch", "POST", f"repos/{JOB_REPOSITORY}/branches", {
        "new_branch_name": "measure", "old_ref_name": JOB_TAG,
    }, branch_there)  # fmt: skip
    if code != 201 or ((branch or {}).get("commit") or {}).get("id") != JOB_TREE:
        return f"the pinned tag {JOB_TAG} is not the tree it names"
    return None


WORKFLOW = f"repos/{JOB_REPOSITORY}/contents/.forgejo/workflows/measure.yml"


def commit_workflow(machine, content, subject, change):
    """The build's workflow committed to the branch, made new or, for a change, over the file's present one; the
    commit's id, or None and why. A commit whose answer is lost is looked for before it is made again."""
    sha = None
    if change:
        sha = (machine.forge("GET", f"{WORKFLOW}?ref=measure")[1] or {}).get("sha")
        if not sha:
            return None, "the cold run's workflow could not be read back to change it"

    def committed(machine):
        code, now = machine.forge("GET", f"{WORKFLOW}?ref=measure")
        now = looked_up(code, now)
        if now is None or now is UNKNOWN:
            return now
        # A new file is there once it has a blob; a change has landed once the blob is not the one it was made over.
        if not now.get("sha") or now.get("sha") == sha:
            return None
        return {"commit": {"sha": now.get("last_commit_sha")}}

    code, made = created(machine, "commit the workflow", "PUT" if sha else "POST", WORKFLOW, {
        "branch": "measure", "content": content, "message": f"measure: {subject}", **({"sha": sha} if sha else {}),
    }, committed)  # fmt: skip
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
