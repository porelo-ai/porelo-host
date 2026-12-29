# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
"""One JSON line per task on stdout, for a program that runs the collection's playbooks."""

from __future__ import annotations

DOCUMENTATION = r"""
name: lines
type: stdout
short_description: One JSON line per task, for porelo-frontend's host command
description:
  - Writes one JSON object per line to stdout instead of Ansible's text, so a program reads each step's state.
  - A task's start gives C(started); its end gives C(ok), C(changed), C(skipped) or C(failed). A handler's lines are
    a task's; a meta task writes none, since Ansible ends it with no result.
  - A task's own C(vars.porelo_host_step) adds its string C(text) and non-negative integer C(seconds) to C(started),
    as written, without templating. A boolean is no duration; invalid seconds are omitted, invalid text omits both.
    A step whose condition is false is not announced; its C(started) has neither.
  - Before the first task, one C(plan) line lists the described steps of all plays in order, with their task names.
    Its C(steps) entries carry C(task), C(text) and optional C(seconds); C(task) matches the C(started) line's name.
    Conditions use the run's inventory, play, task and extra variables; false steps are omitted. A condition Ansible
    cannot decide yet leaves the step listed with C(when=true).
  - Every line carries C(at), the machine's UTC time with milliseconds. C(vars.porelo_host_step) may add its string
    C(part), the part of the installation the step belongs to, to the plan and to C(started).
  - A described step ends in a C(step) line with its C(task) and a C(result), C(done), C(skipped) or C(failed), when the
    next described step starts or the run ends, since Ansible ends a task that only includes a role before the role's
    own tasks run.
  - A reader skips a C(state) it does not know, as it skips a field. Added states and fields keep version 1.
  - A failed task tagged C(porelo_host_waiting) gives C(waiting) with the C(needs) its message names, the stop where
    the person's step comes.
  - A task tagged C(porelo_host_note) adds a C(note) line with its message, for a person to read though nothing failed.
  - A failed line's C(msg) includes command stderr, else stdout, with failed loop items labeled and output bounded.
  - A task with C(no_log) never has its message written.
  - When the environment names a file in C(PORELO_HOST_LINES_FILE), every line also goes there, so a run started as
    a unit can be followed again from its first line. The file is made new, written by its owner and read by its
    directory's group, in a directory only its owner writes and no other account enters; a name that stands already, a
    link among them, or a directory its group or another account may write or another account may enter stops the run
    naming it.
  - A run as root holds C(/run/porelo-host/installation.lock) exclusively for its whole length, so the installation
    changes one run at a time; a second run says it waits in a C(note) line and waits.
  - A failed task tagged C(porelo_host_held) whose message is JSON with C(feature) and C(holders) gives C(held) with
    both, a feature's removal refused while held; one tagged C(porelo_host_unchecked) with C(feature) and C(msg) gives
    C(unchecked), a removal that could not check. Any other message stays a failed step.
requirements:
  - Set as the stdout callback, C(ANSIBLE_STDOUT_CALLBACK=porelo.host.lines).
"""

import fcntl
import json
import os
import re
import stat
import sys
from collections.abc import Mapping
from datetime import datetime, timezone

from ansible.errors import AnsibleError
from ansible.plugins.callback import CallbackBase
from ansible.template import Templar

VERSION = 1
WAITING_TAG = "porelo_host_waiting"
# The tasks that refuse a feature's removal: held, with its holders, or unable to check, with why (doc/installation.md).
HELD_TAG = "porelo_host_held"
UNCHECKED_TAG = "porelo_host_unchecked"
# The task whose message a person must read though nothing failed.
NOTE_TAG = "porelo_host_note"
# The task whose message is the host's values for its card, which the interface reads from its own line.
HOST_TAG = "porelo_host_summary"
HIDDEN = "hidden, the task has no_log"
# The file a run names for its lines besides stdout.
LINES_FILE = "PORELO_HOST_LINES_FILE"
# The lock every run as root holds, so one run at a time changes the installation (doc/installation.md).
INSTALLATION_LOCK = "/run/porelo-host/installation.lock"
# The descriptor of that lock, where the installation's root entry holds it already and started this run.
INHERITED_LOCK = "PORELO_HOST_LOCK"
META_ACTIONS = ("meta", "ansible.builtin.meta", "ansible.legacy.meta")


def installation_lock(path, waiting, inherited=""):
    """Takes the installation lock at path exclusively and returns its descriptor, held until it is closed or the run
    ends; calls waiting once first when another run holds it. An inherited descriptor counts only as that very file's,
    and is locked like one opened here: the lock it brings stays, one it lacks is taken."""
    if re.fullmatch("[0-9]{1,4}", inherited):
        descriptor = int(inherited)
        try:
            if os.path.samestat(os.fstat(descriptor), os.stat(path, follow_symlinks=False)):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                # No program a task starts may hold it after the run.
                os.set_inheritable(descriptor, False)
                return descriptor
        except OSError:
            # Not the entry's: the run takes the lock itself below.
            pass
    directory = os.path.dirname(path)
    if not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
        os.chmod(directory, 0o755)
    # Never through a link; O_CLOEXEC keeps a program a task starts from holding it after the run.
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    # Every account reads who holds it, whatever mask root runs with.
    os.fchmod(descriptor, 0o644)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        waiting()
        fcntl.flock(descriptor, fcntl.LOCK_EX)
    return descriptor


class CallbackModule(CallbackBase):
    """Writes the run as JSON lines."""

    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "stdout"
    CALLBACK_NAME = "porelo.host.lines"

    def __init__(self):
        super().__init__()
        self._play = ""
        self._running_play = None
        self._playbook = None
        self._planned = False
        # The described step that runs now, and whether Ansible skipped it.
        self._running = None
        self._skipped = False
        self._plan_only = os.environ.get("PORELO_HOST_PLAN_ONLY") == "1"
        self._file = self._lines_file(os.environ.get(LINES_FILE, ""))
        # Only root changes the installation; a run as another account, such as a unit test's, and a plan, which
        # changes nothing, hold nothing.
        self._installation = (
            installation_lock(
                INSTALLATION_LOCK,
                lambda: self._line(
                    state="note", msg="waiting for another change of this machine's installation to end"
                ),
                os.environ.pop(INHERITED_LOCK, ""),
            )
            if os.geteuid() == 0 and not self._plan_only
            else None
        )

    @staticmethod
    def _lines_file(name):
        """The run's own new file for its lines, or None when the run names none."""
        if not name:
            return None
        directory = os.path.dirname(os.path.abspath(name))
        try:
            os.makedirs(directory, mode=0o700, exist_ok=True)
            # A directory another account may enter, or its group or another account may write, lets them read the
            # name or plant one: refused. Its group may read and enter it, as the machine's administrators do.
            status = os.lstat(directory)
            if not stat.S_ISDIR(status.st_mode) or status.st_uid != os.geteuid() or status.st_mode & 0o027:
                raise AnsibleError(f"{LINES_FILE} names {name}, whose directory others may enter or write")
            # Made new, never followed through a link and never an earlier run's: O_EXCL with O_NOFOLLOW.
            descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o640)
            # The mode the umask may have narrowed; the group stays the directory's own.
            os.fchmod(descriptor, 0o640)
        except OSError as error:
            raise AnsibleError(f"{LINES_FILE} names {name}, which cannot be made new: {error.strerror}") from error
        return os.fdopen(descriptor, "w", encoding="utf-8")

    def _line(self, **fields):
        at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        text = json.dumps({"v": VERSION, "at": at, **fields}, sort_keys=True) + "\n"
        sys.stdout.write(text)
        sys.stdout.flush()
        if self._file is not None:
            try:
                self._file.write(text)
                self._file.flush()
            except OSError as error:
                # Ansible turns a callback's exception into a warning; the file is short from here on, and says so.
                sys.stderr.write(f"ERROR: the lines file {self._file.name} is incomplete: {error.strerror}\n")
                self._file = None

    def _step(self, result, state, msg=""):
        # The task's own name, as its start line has it: result.task_name drops a role's prefix on some ansible-core.
        self._line(play=self._play, task=result._task.get_name().strip(), state=state, msg=msg)

    @staticmethod
    def _words(data):
        words = str(data.get("stderr") or "").strip() or str(data.get("stdout") or "").strip()
        return "…" + words[-1000:] if len(words) > 1000 else words

    @staticmethod
    def _failed(item):
        # A loop's item result carries no failed key: failed_when's own answer, else its rc or an exception it raised.
        if "failed_when_result" in item:
            return bool(item["failed_when_result"])
        return bool(item.get("failed")) or item.get("rc", 0) != 0 or "exception" in item

    @classmethod
    def _message(cls, result, prefix=""):
        data = result._result
        if result._task.no_log or data.get("_ansible_no_log") or "censored" in data:
            return prefix + HIDDEN
        msg = prefix + str(data.get("msg", ""))
        items = data.get("results")
        if not isinstance(items, list):
            words = cls._words(data)
            if words and (words not in msg or len(msg) > 4000):
                remaining = 4000 - len(words) - 2
                if len(msg) > remaining:
                    msg = msg[: remaining - 1] + "…"
                return msg + ": " + words
            return msg if len(msg) <= 4000 else msg[:3999] + "…"

        details = []
        for item in items:
            # Hidden items must be handled before failure detection to avoid reading their details.
            if item.get("_ansible_no_log") or "censored" in item:
                details.append("an item hidden, it has no_log")
            elif cls._failed(item):
                words = cls._words(item) or str(item.get("msg", ""))
                label = str(item.get("_ansible_item_label", "an item"))
                if len(label) > 500:
                    label = label[:499] + "…"
                remaining = 1000 - len(label) - 2
                if len(words) > remaining:
                    words = "…" + words[-(remaining - 1) :]
                details.append(label + ": " + words)
        count = len(details)
        while True:
            dropped = count - len(details)
            suffix = [f"and {dropped} more items failed"] if dropped else []
            tail = "; ".join(details + suffix)
            message = msg + (": " + tail if tail else "")
            if len(message) <= 4000:
                return message
            if details:
                details.pop()
            elif tail:
                return msg[: 4000 - len(tail) - 4] + "…: " + tail
            else:
                return msg[:3999] + "…"

    @staticmethod
    def _description(task):
        """Reads only the task's own untemplated step fields."""
        step = task.vars.get("porelo_host_step")
        if not isinstance(step, Mapping) or not isinstance(step.get("text"), str):
            return {}
        fields = {"text": step["text"]}
        seconds = step.get("seconds")
        if isinstance(seconds, int) and not isinstance(seconds, bool) and seconds >= 0:
            fields["seconds"] = seconds
        if isinstance(step.get("part"), str):
            fields["part"] = step["part"]
        return fields

    @staticmethod
    def _included(play, task):
        """Decides a step's conditions with the variables available before the run."""
        manager = play.get_variable_manager()
        loader = play.get_loader()
        templar = Templar(loader=loader, variables=manager.get_vars(play=play))
        hosts = manager._inventory.get_hosts(templar.template(play.hosts), ignore_restrictions=True)
        for host in hosts:
            templar = Templar(loader=loader, variables=manager.get_vars(play=play, host=host, task=task))
            if all(templar.evaluate_conditional(condition) for condition in task.when):
                return True
        return False

    def _plan(self):
        """Lists described tasks across every play before any task starts."""
        steps = []
        described = False
        for play in self._playbook.get_plays():
            for block in play.pre_tasks + play.tasks + play.post_tasks:
                for task in block.get_tasks():
                    fields = self._description(task)
                    if not fields or task.action in META_ACTIONS:
                        continue
                    described = True
                    try:
                        if not self._included(play, task):
                            continue
                    except AnsibleError:
                        # A later task may supply a condition's value, so the plan must not promise its omission.
                        fields["when"] = True
                    steps.append({"task": task.get_name().strip(), **fields})
        if described or self._plan_only:
            self._line(state="plan", steps=steps)

    def v2_playbook_on_start(self, playbook):
        self._playbook = playbook
        self._planned = False

    def v2_playbook_on_play_start(self, play):
        self._play = play.get_name().strip()
        self._running_play = play
        if not self._planned:
            if self._plan_only:
                status = 1
                try:
                    self._plan()
                    status = 0
                finally:
                    # Ansible demotes callback Exceptions to warnings; planning must stop even when it fails.
                    raise SystemExit(status)
            self._plan()
            self._planned = True

    def v2_playbook_on_task_start(self, task, is_conditional):
        # Ansible gives a meta task such as flush_handlers no result, so its start would stand without an end.
        if task.action in META_ACTIONS:
            return
        description = self._description(task)
        if description:
            self._end_step()
            self._running = task
            if not self._goes(task):
                description = {}
        self._line(play=self._play, task=task.get_name().strip(), state="started", msg="", **description)

    def _goes(self, task):
        """Whether a described step is run, as far as that can be told: one that cannot be told is announced."""
        try:
            return self._included(self._running_play, task)
        except AnsibleError:
            return True

    def _end_step(self, failed=False):
        """Ends the described step that runs, once the next one starts or the run is over."""
        if self._running is not None:
            result = "failed" if failed else "skipped" if self._skipped else "done"
            self._line(state="step", task=self._running.get_name().strip(), result=result)
        self._running = None
        self._skipped = False

    def v2_playbook_on_stats(self, stats):
        # A failure a rescue took is not among these.
        self._end_step(failed=bool(stats.failures or stats.dark))

    def v2_playbook_on_handler_task_start(self, task):
        self.v2_playbook_on_task_start(task, False)

    def v2_runner_on_ok(self, result):
        self._step(result, "changed" if result._result.get("changed") else "ok")
        if HOST_TAG in result._task.tags and isinstance(result._result.get("msg"), dict):
            self._line(state="host", host=result._result["msg"])
        if NOTE_TAG in result._task.tags and isinstance(result._result.get("msg"), str):
            self._line(state="note", msg=result._result["msg"])

    def v2_runner_on_skipped(self, result):
        # Ansible hands a result over with a copy of its task.
        self._skipped = self._skipped or (self._running is not None and result._task._uuid == self._running._uuid)
        self._step(result, "skipped")

    def v2_runner_on_failed(self, result, ignore_errors=False):
        if ignore_errors:
            self._step(result, "ok", self._message(result, "failed and ignored: "))
        elif WAITING_TAG in result._task.tags:
            self._line(state="waiting", needs=self._needs(result))
        elif HELD_TAG in result._task.tags and self._refusal(result, "holders", list):
            self._line(state="held", **self._refusal(result, "holders", list))
        elif UNCHECKED_TAG in result._task.tags and self._refusal(result, "msg", str):
            self._line(state="unchecked", **self._refusal(result, "msg", str))
        else:
            self._step(result, "failed", self._message(result))

    def v2_runner_on_unreachable(self, result):
        self._step(result, "failed", self._message(result, "unreachable: "))

    @staticmethod
    def _refusal(result, field, kind):
        """A removal's refusal as its message gives it in JSON, the feature and one field, or None when it is not that."""
        try:
            refusal = json.loads(result._result.get("msg", ""))
        except (TypeError, ValueError):
            return None
        if (
            isinstance(refusal, dict)
            and set(refusal) == {"feature", field}
            and isinstance(refusal["feature"], str)
            and isinstance(refusal[field], kind)
        ):
            return refusal
        return None

    @staticmethod
    def _needs(result):
        # The stop's message is the list it waits for, as JSON; anything else is not a stop this callback can name.
        try:
            needs = json.loads(result._result.get("msg", ""))
        except (TypeError, ValueError):
            return ["unknown"]
        if isinstance(needs, list) and all(isinstance(need, str) for need in needs):
            return needs
        return ["unknown"]
