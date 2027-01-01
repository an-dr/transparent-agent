#!/usr/bin/env python3
"""Reports an AI agent's work in a folder, by the Transparent Agent standard.

https://github.com/an-dr/transparent-agent/blob/main/README.md
Needs Python 3.9 or later and nothing else; `flow` reads YAML with the PyYAML in 3rd-party/.
"""

import argparse
import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

FORMAT = 2
# Format 1 files are read, and written again as format 2.
READ_FORMATS = (1, FORMAT)
SPEC_VERSION = "2.0.0"
SKILL_VERSION = "2.0.0"
STALE_AFTER = timedelta(minutes=30)
LOCK_SECONDS = 60
# What a terminal would obey rather than show.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
# From this age on, a step that did not change is worth a word.
SAME_STEP_AFTER = timedelta(minutes=15)
PROGRESS = ".transparent-agent/progress.json"
OPENER = ".transparent-agent/open-progress.py"
# What the skill puts beside the progress file for a person: the terminal UI
# script, with a .cmd launcher that opens it by a double-click on Windows.
VIEWER = (OPENER, ".transparent-agent/open-progress.cmd")
# Each record is a folder there, named by the time its work was moved.
HISTORY = ".transparent-agent/history"
RECORD = re.compile(r"\d{4}-\d\d-\d\dT\d\d-\d\d-\d\dZ(-\d+)?")
SCREENSHOTS = ".transparent-agent/screenshots"
# Paths that lead, or might lead, out of the workspace.
OUTSIDE = re.compile(r"^/|^[A-Za-z]:|\\|(^|/)\.\.(/|$)")
STATES = ("working", "waiting", "finished")
SECTION_ID = "ai-progress"
BEGIN = f"<!-- ai-section:begin id={SECTION_ID} mode=temporary -->"
END = f"<!-- ai-section:end id={SECTION_ID} -->"
EXTENSION = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
PART_STATES = ("done", "current", "next")
MAX_STATUS_LENGTH = 32
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|\+00:00)")


class Refused(Exception):
    """What was asked cannot be done; the text says why, and what to do."""


# The workspace


def git(folder, *arguments):
    """What a Git command prints, or None when it fails or there is no Git."""
    try:
        done = subprocess.run(
            ["git", "-C", str(folder), *arguments],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


def find_workspace(named):
    if named is not None:
        if not Path(named).is_dir():
            raise Refused(f"{named} is not a folder")
        return Path(named).resolve()
    root = (git(".", "rev-parse", "--show-toplevel") or "").strip()
    return Path(root or ".").resolve()


def inside(workspace, relative):
    """The path, refused when a link on the way leads out of the workspace."""
    path = workspace / relative
    if not path.resolve().is_relative_to(workspace):
        raise Refused(f"{path} leads out of the workspace; replace the link with a file or folder")
    return path


def exclude_from_git(workspace, name):
    if git(workspace, "check-ignore", "-q", name) is not None:
        return
    printed = git(workspace, "rev-parse", "--git-path", "info/exclude")
    prefix = git(workspace, "rev-parse", "--show-prefix")
    if printed is None or prefix is None:
        return
    exclude = workspace / printed.strip()
    text = read_text(exclude) or ""
    # A folder name may hold what a pattern reads as a wildcard.
    line = "/" + re.sub(r"([\\*?\[])", r"\\\1", prefix.strip()) + name
    if line in text.splitlines():
        return
    if text and not text.endswith("\n"):
        text += "\n"
    write_text(exclude, f"{text}{line}\n")


# Files. Line endings are kept as they are, so no read or write translates them.


def read_text(path):
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError as error:
        raise Refused(f"{path} is not UTF-8: {error}") from error


def write_text(path, text):
    """Replaces the file in one step, so no reader sees half of it."""
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    # A name of its own, so that no other writer publishes half of this one.
    handle, made = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".new", dir=path.parent)
    staging = Path(made)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        if path.exists():
            mode = path.stat().st_mode
        else:
            mask = os.umask(0)
            os.umask(mask)
            mode = 0o666 & ~mask
        os.chmod(staging, mode)
        replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


def replace(staging, path):
    """Renames over the file. On Windows that fails while another program, such
    as a virus scanner, has the file open, so it is tried for a second."""
    for _ in range(20):
        try:
            os.replace(staging, path)
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(staging, path)


def try_lock(stream):
    try:
        if os.name == "nt":
            import msvcrt

            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


@contextlib.contextmanager
def locked(workspace):
    """Lets one command at a time read and write the state of a workspace. The
    lock file is outside the workspace, and the system frees it with the process."""
    key = hashlib.sha256(os.path.normcase(str(workspace)).encode("utf-8", "surrogatepass")).hexdigest()[:16]
    with open(Path(tempfile.gettempdir()) / f"transparent-agent-{key}.lock", "a+b") as stream:
        deadline = time.monotonic() + LOCK_SECONDS
        while not try_lock(stream):
            if time.monotonic() > deadline:
                raise Refused("another command is writing here and does not finish; try again once it has")
            time.sleep(0.05)
        yield


# The progress file


def now_text():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text):
    """The time, or None when it is not RFC 3339 in UTC."""
    if not isinstance(text, str) or not TIME.fullmatch(text):
        return None
    try:
        # Without the fraction: Python before 3.11 reads only some lengths.
        return datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def is_line(value):
    return isinstance(value, str) and value.strip() != "" and "\n" not in value


def progress_problems(progress):
    """Every way the parsed progress file breaks the standard."""
    if not isinstance(progress, dict):
        return ["must hold one JSON object"]
    if progress.get("format") not in READ_FORMATS:
        return [f"has format {progress.get('format')!r}; this script knows format {FORMAT}"]
    problems = []
    if not is_line(progress.get("task")):
        problems.append("needs `task`, the work in one line")
    state = progress.get("state")
    if state not in STATES:
        problems.append("needs `state`, `working`, `waiting`, or `finished`")
    if parse_time(progress.get("updatedAt")) is None:
        problems.append("needs `updatedAt`, RFC 3339 in UTC, such as 2026-12-15T16:20:00Z")
    for name in ("startedAt", "finishedAt", "stepSince"):
        if name in progress and parse_time(progress[name]) is None:
            problems.append(f"`{name}` must be RFC 3339 in UTC")
    for name in ("agent", "step"):
        if name in progress and not is_line(progress[name]):
            problems.append(f"`{name}` must be one line of text")
    if "doneWhen" in progress and not is_lines(progress["doneWhen"]):
        problems.append("`doneWhen` must be one line of text, or a list of them")
    if "plan" in progress:
        problems += plan_problems(progress["plan"])
    value = progress.get("waitingFor", [])
    if not isinstance(value, list) or not all(is_line(item) for item in value):
        problems.append("`waitingFor` must be a list of one-line texts")
    value = progress.get("decisions", [])
    if not isinstance(value, list) or not all(is_decision(item) for item in value):
        problems.append(
            "`decisions` must list one-line texts, or objects with a `text`, and an `at` and `agent` when known"
        )
    names = progress.get("extensions", [])
    if not isinstance(names, list) or not all(is_extension_name(name) for name in names):
        problems.append("`extensions` must list names in lowercase, such as photo-sorter")
    elif len(set(names)) < len(names):
        problems.append("`extensions` names one twice")
    if state == "waiting" and not progress.get("waitingFor"):
        problems.append("is `waiting`, so `waitingFor` must say for what")
    if state != "waiting" and progress.get("waitingFor"):
        problems.append(f"is `{state}`, so `waitingFor` must go")
    if "finishedAt" in progress and state != "finished":
        problems.append("`finishedAt` belongs only to finished work")
    return problems


def is_lines(value):
    """One line, or a list of at least one."""
    if isinstance(value, list):
        return len(value) > 0 and all(is_line(item) for item in value)
    return is_line(value)


def is_decision(value):
    """One line, or one line with when and by whom it was decided."""
    if isinstance(value, dict):
        return (
            is_line(value.get("text"))
            and ("at" not in value or parse_time(value["at"]) is not None)
            and ("agent" not in value or is_line(value["agent"]))
        )
    return is_line(value)


def decision_text(value):
    return value["text"] if isinstance(value, dict) else value


def is_extension_name(value):
    return isinstance(value, str) and EXTENSION.fullmatch(value) is not None


def is_non_bool_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def is_item(value):
    """One line, one line under a label, a flow of stages, or a progress counter."""
    if isinstance(value, dict):
        kind = value.get("kind")
        if kind is None:
            return is_line(value.get("label")) and is_line(value.get("text"))
        if kind == "flow":
            steps = value.get("steps")
            return (
                ("label" not in value or is_line(value["label"]))
                and isinstance(steps, list)
                and len(steps) > 0
                and not plan_problems(steps)
            )
        if kind == "progress":
            return (
                ("label" not in value or is_line(value["label"]))
                and ("text" not in value or is_line(value["text"]))
                and is_non_bool_int(value.get("done"))
                and is_non_bool_int(value.get("total"))
                and value["done"] >= 0
                and value["total"] >= 1
            )
        return False
    return is_line(value)


def is_step_status(value):
    return is_line(value) and len(value) <= MAX_STATUS_LENGTH


def plan_problems(plan):
    if not isinstance(plan, list) or not all(
        isinstance(part, dict) and is_line(part.get("name")) and part.get("state") in PART_STATES
        for part in plan
    ):
        return ["`plan` must list parts, each with a `name` and a `state`: done, current, or next"]
    problems = []
    if sum(part["state"] == "current" for part in plan) > 1:
        problems.append("`plan` has more than one current part")
    for part in plan:
        if not isinstance(part.get("needClarification", False), bool):
            problems.append(f"`plan` part `{part['name']}`: `needClarification` must be true or false")
        shots = part.get("screenshots", [])
        if not isinstance(shots, list) or not all(is_line(shot) and not OUTSIDE.search(shot) for shot in shots):
            problems.append(
                f"`plan` part `{part['name']}`: `screenshots` must list paths inside the workspace, relative to it, with / between folders"
            )
        if "status" in part:
            if not is_step_status(part["status"]):
                problems.append(f"`plan` part `{part['name']}` has an invalid `status` (1–3 words, max {MAX_STATUS_LENGTH} chars)")
            elif part["state"] == "done":
                problems.append(f"`plan` part `{part['name']}` is done, so `status` must be cleared")
    return problems


def extension_problems(name, extension):
    """Every way the parsed extension file breaks the standard."""
    problems = []
    if not is_extension_name(name):
        problems.append("needs a name in lowercase, such as photo-sorter")
    if not isinstance(extension, dict):
        return [*problems, "must hold one JSON object"]
    if not is_line(extension.get("title")):
        problems.append("needs `title`, a heading in one line")
    items = extension.get("items", [])
    if not isinstance(items, list) or not all(is_item(item) for item in items):
        problems.append("`items` must list one-line texts, `{label, text}`, `{kind: 'flow', steps}`, or `{kind: 'progress', done, total}`")
    if not isinstance(extension.get("keep", False), bool):
        problems.append("`keep` must be true or false")
    return problems


def extension_file(name):
    return f".transparent-agent/progress.{name}.json"


def extension_names(workspace):
    """Those that have a file, listed in the progress file or not."""
    files = inside(workspace, ".transparent-agent").glob("progress.*.json")
    return sorted(file.name[len("progress.") : -len(".json")] for file in files)


def read_extension(workspace, name):
    """The extension, or None when there is no file; refuses a broken one."""
    file = extension_file(name)
    text = read_text(inside(workspace, file))
    if text is None:
        return None
    try:
        extension = json.loads(text)
    except ValueError as error:
        raise Refused(f"{file} cannot be read: {error}") from error
    problems = extension_problems(name, extension)
    if problems:
        raise Refused(f"{file} " + "; ".join(problems))
    return extension


def ending_extensions(workspace):
    """Those that end with the work. A broken one may hold what its owner wanted
    to keep, so it is not among them, and `check` names it."""
    ending = []
    for name in extension_names(workspace):
        try:
            if not read_extension(workspace, name).get("keep", False):
                ending.append(name)
        except Refused:
            continue
    return ending


def remove_extensions(workspace):
    for name in ending_extensions(workspace):
        inside(workspace, extension_file(name)).unlink()


def read_progress(workspace, file=PROGRESS):
    """The progress, or None when there is no such file; refuses a broken one."""
    text = read_text(inside(workspace, file))
    if text is None:
        return None
    try:
        progress = json.loads(text)
    except ValueError as error:
        raise Refused(f"{file} cannot be read: {error}") from error
    problems = progress_problems(progress)
    if problems:
        raise Refused(f"{file} " + "; ".join(problems))
    return progress


def refuse_foreign(workspace):
    """Refuses when the file is not a progress file, and so not ours to lose."""
    text = read_text(inside(workspace, PROGRESS))
    if text is None:
        return
    try:
        found = json.loads(text)
    except ValueError:
        found = None
    if not isinstance(found, dict) or not isinstance(found.get("format"), int):
        raise Refused(
            f"{PROGRESS} is not a progress file of this standard, so it stays as it is. "
            "Show it to the user, and let them move or delete it"
        )


def refuse_problems(progress):
    problems = progress_problems(progress)
    if problems:
        raise Refused("; ".join(problems))


def write_progress(workspace, progress):
    progress["format"] = FORMAT
    progress["updatedAt"] = now_text()
    refuse_problems(progress)
    text = json.dumps(progress, ensure_ascii=False, indent=2)
    write_text(inside(workspace, PROGRESS), text + "\n")


def running(workspace, arguments):
    """The work that runs, now under the name of the agent that writes."""
    progress = read_progress(workspace)
    if progress is None:
        raise Refused("no work is running here; use `start` first")
    if progress["state"] == "finished":
        raise Refused(
            "the work here is finished; `take-over` reopens it, and `clear` removes it once the user agrees"
        )
    sign(progress, arguments)
    return progress


def sign(progress, arguments):
    before = progress.get("agent")
    if before is not None and before != arguments.agent:
        # Told once the command succeeded.
        arguments.handover = f"{arguments.agent} goes on with the work of {before}."
    progress["agent"] = arguments.agent


def is_stale(progress):
    """Waiting work never is: a person may answer the next day. Finished work
    is not running at all."""
    if progress["state"] != "working":
        return False
    return datetime.now(timezone.utc) - parse_time(progress["updatedAt"]) > STALE_AFTER


def current_step(progress):
    """What makes the step the same one, or None when there is no step."""
    part = next((part for part in progress.get("plan", []) if part["state"] == "current"), {})
    step = (part.get("name"), part.get("status"), progress.get("step"))
    return step if any(step) else None


def same_step_for(progress):
    """How long the step stands still, in words; empty while that is not long."""
    since = parse_time(progress.get("stepSince"))
    if progress["state"] != "working" or since is None:
        return ""
    age = datetime.now(timezone.utc) - since
    return f"same step for {int(age.total_seconds() // 60)} min" if age >= SAME_STEP_AFTER else ""


def describe(progress, record=False):
    line = progress["task"]
    plan = progress.get("plan", [])
    for number, part in enumerate(plan, 1):
        if part["state"] == "current":
            badge = f" [{part['status']}]" if "status" in part else ""
            line += f"; {part['name']}{badge} ({number} of {len(plan)})"
    if "agent" in progress:
        line = f"{progress['agent']}: {line}"
    if record and progress["state"] != "finished":
        # Earlier work is never running, whatever its state.
        return f"{line}; not finished, last updated at {progress['updatedAt']}"
    if progress["state"] == "waiting":
        line += "; waiting for you: " + "; ".join(progress["waitingFor"])
    if progress["state"] == "finished":
        line += f"; finished at {progress.get('finishedAt', progress['updatedAt'])}"
    if same_step_for(progress):
        line += f"; {same_step_for(progress)}"
    if is_stale(progress):
        line += f"; stale since {progress['updatedAt']}"
    return line


def remove_snapshot(workspace):
    inside(workspace, SNAPSHOT).unlink(missing_ok=True)
    for file in inside(workspace, ".transparent-agent").glob("*.broken"):
        file.unlink()


# Earlier work


def record_names(workspace):
    """The newest first."""
    folder = inside(workspace, HISTORY)
    if not folder.is_dir():
        return []
    found = [path.name for path in folder.iterdir() if RECORD.fullmatch(path.name) and (path / "progress.json").is_file()]
    # A second record of one moment has a number behind the same time.
    return sorted(found, key=lambda name: (name[:20], int(name[21:] or 1)), reverse=True)


def record_folder(workspace, name):
    """The folder of the record, refused when there is none of that name."""
    # Compared with the names found, so that no name leads elsewhere.
    if name not in record_names(workspace):
        raise Refused(f"there is no earlier work named {name}; `history` lists what there is")
    return inside(workspace, f"{HISTORY}/{name}")


def set_aside(workspace):
    """Moves the work that is here to the history, with the extensions that end
    with it. The record is complete before anything is removed, so a failure on
    the way loses nothing."""
    remove_snapshot(workspace)
    if not inside(workspace, PROGRESS).exists():
        return
    exclude_from_git(workspace, HISTORY)
    files = [*map(extension_file, ending_extensions(workspace)), PROGRESS]
    history = inside(workspace, HISTORY)
    history.mkdir(parents=True, exist_ok=True)
    moment = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    name, number = moment, 1
    while (history / name).exists():
        number += 1
        name = f"{moment}-{number}"
    staging = history / f".{name}.new"
    try:
        staging.mkdir()
        for file in files:
            source = inside(workspace, file)
            shutil.copy2(source, staging / source.name)
        shots = inside(workspace, SCREENSHOTS)
        if shots.is_dir():
            shutil.copytree(shots, staging / shots.name)
            try:
                progress = read_progress(workspace)
            except Refused:
                pass  # A file that cannot be read keeps its bytes.
            else:
                move_screenshots(progress, SCREENSHOTS, f"{HISTORY}/{name}/{shots.name}")
                write_text(staging / "progress.json", json.dumps(progress, ensure_ascii=False, indent=2) + "\n")
        replace(staging, history / name)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    for file in files:
        inside(workspace, file).unlink()
    remove_screenshots(workspace)
    print(f"Moved to the history: {name}")


def move_screenshots(progress, old, new):
    """Changes the paths in the plan when the folder they lead to moves."""
    for part in progress.get("plan", []):
        if "screenshots" in part:
            part["screenshots"] = [
                new + shot[len(old) :] if shot.startswith(f"{old}/") else shot for shot in part["screenshots"]
            ]


def remove_screenshots(workspace):
    folder = inside(workspace, SCREENSHOTS)
    if folder.is_dir():
        shutil.rmtree(folder)


def bring_back(workspace, name):
    """Makes a record the current work again, in the place of what is here."""
    folder = record_folder(workspace, name)
    try:
        progress = read_progress(workspace, f"{HISTORY}/{name}/progress.json")
    except Refused as problem:
        raise Refused(f"the record {name} cannot be taken over: {problem}") from problem
    files = [path for path in folder.glob("progress.*.json")]
    staying = set(extension_names(workspace)) - set(ending_extensions(workspace))
    for path in files:
        if path.name in {Path(extension_file(kept)).name for kept in staying}:
            raise Refused(f"{path.name} is here already and its owner keeps it, so the one in the record cannot come back")
    set_aside(workspace)
    remove_extensions(workspace)
    for path in files:
        shutil.copy2(path, inside(workspace, f".transparent-agent/{path.name}"))
    here = extension_names(workspace)
    listed = [known for known in progress.get("extensions", []) if known in here]
    progress["extensions"] = listed + [other for other in here if is_extension_name(other) and other not in listed]
    shots = folder / Path(SCREENSHOTS).name
    if shots.is_dir():
        exclude_from_git(workspace, SCREENSHOTS)
        shutil.copytree(shots, inside(workspace, SCREENSHOTS), dirs_exist_ok=True)
        move_screenshots(progress, f"{HISTORY}/{name}/{shots.name}", SCREENSHOTS)
    exclude_from_git(workspace, PROGRESS)
    write_progress(workspace, progress)
    remove_record(workspace, name)


def remove_record(workspace, name):
    shutil.rmtree(record_folder(workspace, name))
    history = inside(workspace, HISTORY)
    if not any(history.iterdir()):
        history.rmdir()


# The progress viewer


def asset_bytes(file):
    asset = Path(__file__).resolve().parent.parent / "assets" / Path(file).name
    return asset.read_bytes()


def set_viewer(workspace):
    """Puts the terminal UI script beside the progress file."""
    for file in VIEWER:
        path = inside(workspace, file)
        text = asset_bytes(file)
        if not (path.exists() and path.read_bytes() == text):
            exclude_from_git(workspace, file)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text)
        if file.endswith(".py") and os.name != "nt":
            mode = path.stat().st_mode
            if not (mode & 0o111):
                os.chmod(path, mode | 0o111)


# The temporary section


def section_text():
    asset = Path(__file__).resolve().parent.parent / "assets" / "agents-section.md"
    return asset.read_text(encoding="utf-8")


def find_section(text):
    """Where the section is, or None; refuses markers that do not pair up."""
    lines = text.splitlines(keepends=True)
    begins = [i for i, line in enumerate(lines) if line.rstrip() == BEGIN]
    ends = [i for i, line in enumerate(lines) if line.rstrip() == END]
    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1 or begins[0] > ends[0]:
        raise Refused(
            f"AGENTS.md: the markers of the section {SECTION_ID} do not pair up; repair them by hand"
        )
    start = len("".join(lines[: begins[0]]))
    return start, start + len("".join(lines[begins[0] : ends[0] + 1]))


def set_section(workspace):
    path = inside(workspace, "AGENTS.md")
    text = read_text(path) or ""
    newline = "\r\n" if "\r\n" in text else "\n"
    section = section_text().replace("\n", newline)
    place = find_section(text)
    if place is not None:
        text = text[: place[0]] + section + text[place[1] :]
    else:
        if text:
            # The one blank line that removing takes away again.
            text += newline if text.endswith("\n") else newline * 2
        text += section
    write_text(path, text)


def remove_section(workspace):
    path = inside(workspace, "AGENTS.md")
    text = read_text(path)
    place = find_section(text) if text is not None else None
    if place is None:
        return
    before, after = text[: place[0]], text[place[1] :]
    for blank in ("\n\r\n", "\n\n"):
        if before.endswith(blank):
            before = before[: 1 - len(blank)]
            break
    if (before + after).strip() == "":
        path.unlink()
    else:
        write_text(path, before + after)


# Commands

# Options of `start` that fill one field each.
OPTIONS = {
    "done_when": "doneWhen",
    "agent": "agent",
    "step": "step",
}


def done_when(conditions):
    """One condition stays a line; more make a list."""
    return conditions[0] if len(conditions) == 1 else list(conditions)


def parts(names, state):
    return [{"name": name, "state": state} for name in names]


def set_plan(progress, names, done_names=None):
    """Replaces what is not done yet and begins with the first of it. What is
    done stays, unless it is named anew. A part that keeps its name keeps its
    screenshots and its need for clarification, which a `[TBD` name also has."""
    unclear = {part["name"] for part in progress.get("plan", []) if needs_clarification(part)}
    shots = {part["name"]: part["screenshots"] for part in progress.get("plan", []) if "screenshots" in part}
    if done_names is None:
        done = [{"name": part["name"], "state": "done"} for part in progress.get("plan", []) if part["state"] == "done"]
    else:
        done = parts(done_names, "done")
    progress["plan"] = done + parts(names[:1], "current") + parts(names[1:], "next")
    for part in progress["plan"]:
        if part["name"] in shots:
            part["screenshots"] = shots.pop(part["name"])
        if part["state"] != "done" and (part["name"] in unclear or part["name"].startswith("[TBD")):
            part["needClarification"] = True


def set_current_status(progress, status_text):
    """Sets or clears the short progress status on the current plan part."""
    for part in progress.get("plan", []):
        if part["state"] == "current":
            if status_text == "":
                part.pop("status", None)
            else:
                part["status"] = status_text
            return
    raise Refused("--status needs a current part in the plan")


def go_on(progress):
    """The current part is done; the next one begins."""
    plan = progress.get("plan", [])
    if all(part["state"] == "done" for part in plan):
        raise Refused("the plan has no part left; add some with --plan, or run `finish`")
    for part in plan:
        if part["state"] == "current":
            part["state"] = "done"
            part.pop("status", None)
    for part in plan:
        if part["state"] == "next":
            part["state"] = "current"
            break


def refuse_done_alone(arguments):
    if arguments.done is not None and arguments.plan is None:
        raise Refused("--done needs --plan with what is left to do")


def refuse_other_work(workspace, advice):
    """Refuses while work is running here, or when it cannot be read."""
    try:
        other = read_progress(workspace)
    except Refused as problem:
        raise Refused(f"{problem}. Ask the user, then repair it{advice}") from problem
    if other is not None and other["state"] != "finished" and not is_stale(other):
        raise Refused(
            f"other work is running: {describe(other)}. "
            f"Ask the user which work continues: `take-over` goes on with this one{advice}"
        )


def start(workspace, arguments):
    refuse_done_alone(arguments)
    # Before anything is written: broken markers stop the whole start.
    find_section(read_text(inside(workspace, "AGENTS.md")) or "")
    refuse_foreign(workspace)
    if not arguments.replace:
        refuse_other_work(workspace, ", or use `start --replace`, which moves it to the history")
    progress = {"format": FORMAT, "task": arguments.task, "state": "working"}
    progress["startedAt"] = now_text()
    given = vars(arguments)
    for option, name in OPTIONS.items():
        if given[option] is not None:
            progress[name] = given[option]
    if "doneWhen" in progress:
        progress["doneWhen"] = done_when(progress["doneWhen"])
    if arguments.plan is not None:
        set_plan(progress, arguments.plan, arguments.done)
    if arguments.status is not None:
        set_current_status(progress, arguments.status)
    if current_step(progress) is not None:
        progress["stepSince"] = progress["startedAt"]
    # Before the earlier work moves away: a mistake here must change nothing.
    refuse_problems({**progress, "updatedAt": now_text()})
    set_aside(workspace)
    remove_extensions(workspace)
    # Their owners kept them for later work, such as this.
    kept = [name for name in extension_names(workspace) if is_extension_name(name)]
    if kept:
        progress["extensions"] = kept
    exclude_from_git(workspace, PROGRESS)
    write_progress(workspace, progress)
    set_viewer(workspace)
    if arguments.no_section:
        remove_section(workspace)
    else:
        set_section(workspace)
    print(describe(progress))


def update(workspace, arguments):
    refuse_done_alone(arguments)
    progress = running(workspace, arguments)
    before = current_step(progress) if progress["state"] == "working" else None
    if arguments.task is not None:
        progress["task"] = arguments.task
    if arguments.done_when is not None:
        progress["doneWhen"] = done_when(arguments.done_when)
    progress["state"] = "working"
    progress.pop("waitingFor", None)
    if arguments.next:
        go_on(progress)
    if arguments.plan is not None:
        set_plan(progress, arguments.plan, arguments.done)
    if arguments.next or arguments.plan is not None:
        # It said what happened in the part before.
        progress.pop("step", None)
    if arguments.step is not None:
        progress["step"] = arguments.step
    if arguments.status is not None:
        set_current_status(progress, arguments.status)
    if current_step(progress) is None:
        progress.pop("stepSince", None)
    elif current_step(progress) != before:
        progress["stepSince"] = now_text()
    else:
        # A file from before this field says at least when the step was there.
        progress.setdefault("stepSince", progress["updatedAt"])
    write_progress(workspace, progress)
    set_viewer(workspace)
    print(describe(progress))


def wait(workspace, arguments):
    progress = running(workspace, arguments)
    progress["state"] = "waiting"
    progress["waitingFor"] = arguments.question
    write_progress(workspace, progress)
    print(describe(progress))


def take_over(workspace, arguments):
    # Before anything is written: broken markers stop the whole command.
    find_section(read_text(inside(workspace, "AGENTS.md")) or "")
    if arguments.record is not None:
        refuse_foreign(workspace)
        refuse_other_work(workspace, ", and the record waits until it is finished")
        bring_back(workspace, arguments.record)
    progress = read_progress(workspace)
    if progress is None:
        raise Refused("no work is running here; use `start` first")
    reopened = arguments.record is not None or progress["state"] == "finished"
    if progress["state"] == "finished":
        # The user builds on finished work, or objects to it.
        progress["state"] = "working"
        progress.pop("finishedAt", None)
    progress["agent"] = arguments.agent
    write_progress(workspace, progress)
    set_viewer(workspace)
    if reopened and not arguments.no_section:
        set_section(workspace)
    print(describe(progress))
    for decision in progress.get("decisions", []):
        print(f"Decided: {decision_text(decision)}")


def merge_patch(target, patch):
    """Applies an RFC 7396 JSON Merge Patch without mutating the original."""
    if not isinstance(patch, dict):
        return patch
    result = dict(target) if isinstance(target, dict) else {}
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)
        elif isinstance(value, dict):
            result[key] = merge_patch(result.get(key), value)
        else:
            result[key] = value
    return result


def schema_problems(value, schema, root=None, path="$"):
    """Validates a JSON value against a JSON Schema subset using only the stdlib."""
    if root is None:
        root = schema
    if not isinstance(schema, dict):
        return [f"at {path}: schema must be a JSON object"]
    types = {
        "object": dict,
        "array": list,
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "null": type(None),
    }

    def fits_type(item, expected):
        if expected == "boolean":
            return isinstance(item, bool)
        if expected in ("integer", "number"):
            return isinstance(item, types[expected]) and not isinstance(item, bool)
        return isinstance(item, types[expected])

    problems = []
    for keyword, rule in schema.items():
        if keyword in (
            "$schema", "$id", "$defs", "$comment", "title", "description",
            "format", "default", "examples", "then", "else", "minContains", "maxContains",
        ):
            continue
        if keyword == "$ref":
            if not isinstance(rule, str) or not rule.startswith("#/$defs/"):
                problems.append(f"at {path}: unsupported $ref {rule!r} (only #/$defs/... is supported)")
                continue
            target_name = rule.removeprefix("#/$defs/")
            defs = root.get("$defs")
            if not isinstance(defs, dict) or target_name not in defs:
                problems.append(f"at {path}: unknown $ref {rule!r}")
                continue
            problems.extend(schema_problems(value, defs[target_name], root, path))
        elif keyword == "type":
            allowed = rule if isinstance(rule, list) else [rule]
            unknown = [name for name in allowed if name not in types]
            if unknown:
                problems.append(f"at {path}: unsupported schema type {', '.join(map(str, unknown))}")
            elif not any(fits_type(value, name) for name in allowed):
                problems.append(f"at {path}: expected {' or '.join(allowed)}, got {type(value).__name__}")
        elif keyword == "const":
            if value != rule or isinstance(value, bool) != isinstance(rule, bool):
                problems.append(f"at {path}: must equal {rule!r}")
        elif keyword == "enum":
            if not any(value == item and isinstance(value, bool) == isinstance(item, bool) for item in rule):
                problems.append(f"at {path}: {value!r} is not one of {rule!r}")
        elif keyword == "required":
            if isinstance(value, dict):
                for name in rule:
                    if name not in value:
                        problems.append(f"at {path}: missing required field {name!r}")
        elif keyword == "properties":
            if isinstance(value, dict):
                for name, inner in rule.items():
                    if name in value:
                        problems.extend(schema_problems(value[name], inner, root, f"{path}.{name}"))
        elif keyword == "additionalProperties":
            if isinstance(value, dict):
                known = set(schema.get("properties", ()))
                for name, item in value.items():
                    if name in known:
                        continue
                    if rule is False:
                        problems.append(f"at {path}: unexpected field {name!r}")
                    elif isinstance(rule, dict):
                        problems.extend(schema_problems(item, rule, root, f"{path}.{name}"))
        elif keyword == "items":
            if isinstance(value, list):
                for index, item in enumerate(value):
                    problems.extend(schema_problems(item, rule, root, f"{path}[{index}]"))
        elif keyword == "contains":
            if isinstance(value, list):
                count = sum(1 for item in value if not schema_problems(item, rule, root, path))
                minimum = schema.get("minContains", 1)
                maximum = schema.get("maxContains")
                if count < minimum:
                    problems.append(f"at {path}: expected at least {minimum} matching item(s), found {count}")
                if maximum is not None and count > maximum:
                    problems.append(f"at {path}: expected at most {maximum} matching item(s), found {count}")
        elif keyword == "uniqueItems":
            if rule and isinstance(value, list):
                encoded = [json.dumps(item, sort_keys=True) for item in value]
                if len(set(encoded)) != len(encoded):
                    problems.append(f"at {path}: items must be unique")
        elif keyword == "minItems":
            if isinstance(value, list) and len(value) < rule:
                problems.append(f"at {path}: expected at least {rule} item(s)")
        elif keyword == "maxItems":
            if isinstance(value, list) and len(value) > rule:
                problems.append(f"at {path}: expected at most {rule} item(s)")
        elif keyword == "minimum":
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value < rule:
                problems.append(f"at {path}: {value} is less than minimum {rule}")
        elif keyword == "maximum":
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value > rule:
                problems.append(f"at {path}: {value} is greater than maximum {rule}")
        elif keyword == "minLength":
            if isinstance(value, str) and len(value) < rule:
                problems.append(f"at {path}: shorter than minimum length {rule}")
        elif keyword == "maxLength":
            if isinstance(value, str) and len(value) > rule:
                problems.append(f"at {path}: longer than maximum length {rule}")
        elif keyword == "pattern":
            if isinstance(value, str) and re.search(rule, value) is None:
                problems.append(f"at {path}: {value!r} does not match pattern {rule!r}")
        elif keyword == "allOf":
            for inner in rule:
                problems.extend(schema_problems(value, inner, root, path))
        elif keyword == "anyOf":
            if not any(not schema_problems(value, inner, root, path) for inner in rule):
                problems.append(f"at {path}: does not match any allowed schema")
        elif keyword == "oneOf":
            matched = sum(1 for inner in rule if not schema_problems(value, inner, root, path))
            if matched != 1:
                problems.append(f"at {path}: must match exactly one schema (matched {matched})")
        elif keyword == "not":
            if not schema_problems(value, rule, root, path):
                problems.append(f"at {path}: matched a disallowed schema")
        elif keyword == "if":
            if not schema_problems(value, rule, root, path):
                if "then" in schema:
                    problems.extend(schema_problems(value, schema["then"], root, path))
            elif "else" in schema:
                problems.extend(schema_problems(value, schema["else"], root, path))
        else:
            problems.append(f"at {path}: unsupported schema keyword {keyword!r}")
    return problems


def read_json_object(workspace, raw, file_path, label):
    """Reads a JSON object from an inline string or a file path."""
    if raw is not None:
        text = raw
    else:
        for base in (Path("."), workspace):
            candidate = (base / file_path).resolve()
            if candidate.is_file():
                try:
                    text = candidate.read_text(encoding="utf-8-sig")
                except UnicodeError as error:
                    raise Refused(f"{label} file {file_path} is not UTF-8; write it as UTF-8") from error
                break
        else:
            raise Refused(f"{label} file not found: {file_path}")
    try:
        parsed = json.loads(text)
    except ValueError as error:
        raise Refused(f"{label} is not valid JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise Refused(f"{label} must be a JSON object")
    return parsed


def extend(workspace, arguments):
    progress = running(workspace, arguments)
    # Before a path is made of it.
    if not is_extension_name(arguments.name):
        raise Refused("an extension needs a name in lowercase, such as photo-sorter")
    has_data = arguments.data is not None or arguments.data_file is not None
    has_patch = arguments.patch is not None or arguments.patch_file is not None
    if arguments.data is not None and arguments.data_file is not None:
        raise Refused("give either --data or --data-file, not both")
    if arguments.patch is not None and arguments.patch_file is not None:
        raise Refused("give either --patch or --patch-file, not both")
    if has_data and has_patch:
        raise Refused("give either --data/--data-file or --patch/--patch-file, not both")
    schema = None
    if arguments.schema is not None:
        schema = read_json_object(workspace, None, arguments.schema, "--schema")
    file = extension_file(arguments.name)
    path = inside(workspace, file)
    # Other fields are for readers that know the extension; they stay unless replaced with --data.
    extension = read_extension(workspace, arguments.name) or {}
    if has_data:
        extension = read_json_object(workspace, arguments.data, arguments.data_file, "--data")
    elif has_patch:
        patch = read_json_object(workspace, arguments.patch, arguments.patch_file, "--patch")
        extension = merge_patch(extension, patch)
    if arguments.title is not None:
        extension["title"] = arguments.title
    if arguments.items_json is not None or arguments.items is not None or arguments.labelled is not None:
        parsed_json = []
        if arguments.items_json is not None:
            try:
                parsed_json = json.loads(arguments.items_json)
            except ValueError as error:
                raise Refused(f"--items-json is not valid JSON: {error}") from error
            if not isinstance(parsed_json, list):
                raise Refused("--items-json must be a JSON list")
        labelled = [{"label": label, "text": text} for label, text in arguments.labelled or []]
        extension["items"] = [*parsed_json, *(arguments.items or []), *labelled]
    problems = extension_problems(arguments.name, extension)
    if problems:
        raise Refused(f"the extension {arguments.name} " + "; ".join(problems))
    if schema is not None:
        extra_problems = schema_problems(extension, schema)
        if extra_problems:
            raise Refused(f"the extension {arguments.name} does not match its schema: " + "; ".join(extra_problems))
    # A kept one may be committed, which is for its owner to decide.
    if not extension.get("keep", False):
        exclude_from_git(workspace, file)
    write_text(path, json.dumps(extension, ensure_ascii=False, indent=2) + "\n")
    # Listed after it is written, so that a reader finds what the list names.
    if arguments.name not in progress.get("extensions", []):
        progress["extensions"] = [*progress.get("extensions", []), arguments.name]
        write_progress(workspace, progress)
    elif arguments.handover:
        write_progress(workspace, progress)
    print(path)


# Records: what an extension keeps and shows. Its definition says what each
# field holds and when it is due, the agent writes the values, and the engine
# reminds after each step. A definition is YAML; its state is the extension file.


SNAPSHOT = ".transparent-agent/snapshot"
DEFINITION_SCHEMA = Path(__file__).resolve().parent.parent / "assets/extension-definition.schema.json"
# Commands that must work on a broken state, so they never restore it.
UNGUARDED = {"start", "take-over", "finish", "clear", "history", "view", "check"}
STATE_NAME = re.compile(r"\.transparent-agent/progress(\.[a-z0-9]+(-[a-z0-9]+)*)?\.json")


def read_record_definition(path):
    file = Path(path).resolve()
    try:
        definition = load_yaml(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise Refused(f"the extension definition {path} cannot be read: {error}") from error
    problems = schema_problems(definition, json.loads(DEFINITION_SCHEMA.read_text(encoding="utf-8")))
    if not problems and not definition["fields"]:
        problems.append("`fields` names no field")
    if problems:
        raise Refused(f"the extension definition {path} is wrong: " + "; ".join(problems))
    return definition


def is_record(extension):
    """A record holds a definition with fields; any other `definition` is its owner's."""
    definition = extension.get("definition")
    return isinstance(definition, dict) and isinstance(definition.get("fields"), dict)


def record_problems(extension):
    """What breaks a record extension: its definition and its values."""
    definition = extension["definition"]
    problems = schema_problems(definition, json.loads(DEFINITION_SCHEMA.read_text(encoding="utf-8")))
    if problems:
        return problems
    if not isinstance(extension.get("values"), dict):
        return ["a record needs `values`"]
    fields = definition["fields"]
    for field, value in extension["values"].items():
        spec = fields.get(field)
        if spec is None:
            problems.append(f"a value is kept for `{field}`, which the definition does not have")
            continue
        if spec["type"] == "text":
            entries = [value] if isinstance(value, dict) else []
            if not isinstance(value, dict):
                problems.append(f"`{field}` must hold one text with its time")
        else:
            entries = value if isinstance(value, list) else []
            if not isinstance(value, list):
                problems.append(f"`{field}` must hold a list of lines with their times")
        for entry in entries:
            if not (isinstance(entry, dict) and parse_time(entry.get("at")) and is_line(entry.get("text"))):
                problems.append(f"`{field}` has an entry without a time and one line of text")
    return problems


def show_items(definition, values):
    """The fields as lines for the progress file, so that any reader shows them."""
    items = []
    for field, spec in definition["fields"].items():
        value = values.get(field)
        entries = [] if value is None else ([value] if spec["type"] == "text" else value)
        if not entries:
            items.append({"label": field, "text": "nothing yet"})
        items += [{"label": field, "text": entry["text"]} for entry in entries]
    return items


def flow_shape_problems(flow):
    shaped = (
        isinstance(flow, dict)
        and is_line(flow.get("name"))
        and isinstance(flow.get("step"), str)
        and isinstance(flow.get("data"), dict)
        and isinstance(flow.get("log"), list)
        and all(isinstance(entry, dict) and all(isinstance(entry.get(key), str) for key in ("at", "step", "event", "text")) for entry in flow["log"])
    )
    return [] if shaped else ["the flow state is not of the standard's shape"]


def kept_state_problems(extension):
    """What breaks a record or a flow in an extension."""
    if is_record(extension):
        return record_problems(extension)
    if "flow" in extension:
        return flow_shape_problems(extension["flow"])
    return []


def record_fields_of(workspace):
    """Every field of every record extension here, with its extension."""
    found = []
    for name in extension_names(workspace):
        try:
            extension = read_extension(workspace, name)
        except Refused:
            continue
        if extension is None or not is_record(extension) or record_problems(extension):
            continue
        for field, spec in extension["definition"]["fields"].items():
            found.append((name, extension, field, spec))
    return found


def written_since(extension, field, spec, since):
    value = extension["values"].get(field)
    entries = [] if value is None else ([value] if spec["type"] == "text" else value)
    return any(entry["at"] >= since for entry in entries)


def due_in(workspace, step, since=None):
    """The fields that ask for a value in this step, as `extension.field: what
    to write`. With `since`, only those not written since then."""
    lines = []
    for name, extension, field, spec in record_fields_of(workspace):
        if step not in spec.get("due", []):
            continue
        if since is not None and written_since(extension, field, spec, since):
            continue
        action = "set" if spec["type"] == "text" else "add"
        lines.append(f"{name}.{field}: {spec['instruction'].strip()} (`extension <the definition of {name}> {action} {field} \"...\"`)")
    return lines


def state_names(workspace):
    """The files of the state: the progress file and each extension file."""
    names = [PROGRESS] if inside(workspace, PROGRESS).is_file() else []
    names += [f".transparent-agent/{path.name}" for path in sorted(inside(workspace, ".transparent-agent").glob("progress.*.json"))]
    return names


def take_snapshot(workspace):
    """Copies the state before a step, in one file, so that it can be restored."""
    files = {name: read_text(inside(workspace, name)) for name in state_names(workspace)}
    text = json.dumps({"files": files}, ensure_ascii=False, indent=2)
    write_text(inside(workspace, SNAPSHOT), text + "\n")
    exclude_from_git(workspace, SNAPSHOT)


class Broken(Refused):
    """A state file that breaks the standard; `file` says which."""

    def __init__(self, file, text):
        super().__init__(text)
        self.file = file


def snapshot_names(workspace):
    text = read_text(inside(workspace, SNAPSHOT))
    if text is None:
        return None
    try:
        return set(json.loads(text)["files"])
    except (ValueError, KeyError, TypeError):
        return None


def restore_snapshot(workspace, file):
    """Puts back one file of the snapshot, and keeps what was there beside it."""
    text = read_text(inside(workspace, SNAPSHOT))
    if text is None:
        raise Refused("there is no snapshot to restore; ask the user what to do")
    try:
        files = json.loads(text)["files"]
    except (ValueError, KeyError, TypeError) as error:
        raise Refused(f"the snapshot cannot be read: {error}") from error
    if not all(isinstance(name, str) and STATE_NAME.fullmatch(name) and isinstance(body, str) for name, body in files.items()):
        raise Refused("the snapshot holds a file that is not state")
    target = inside(workspace, file)
    if target.exists():
        exclude_from_git(workspace, f"{file}.broken")
        shutil.copyfile(target, inside(workspace, f"{file}.broken"))
    write_text(target, files[file])


def refresh_snapshot(workspace):
    """After a command wrote, its state is what a broken one goes back to."""
    try:
        check_state(workspace)
    except Refused:
        return
    if inside(workspace, PROGRESS).is_file():
        take_snapshot(workspace)


def may_restore(workspace, file):
    """A progress file of another program, or of a later format, stays."""
    if file != PROGRESS:
        return True
    try:
        found = json.loads(read_text(inside(workspace, file)) or "null")
    except (ValueError, Refused):
        return False
    return isinstance(found, dict) and found.get("format") in READ_FORMATS


def check_state(workspace):
    """Every state file must hold what the standard and its definitions say."""
    try:
        read_progress(workspace)
    except Refused as problem:
        raise Broken(PROGRESS, str(problem)) from problem
    for name in extension_names(workspace):
        try:
            extension = read_extension(workspace, name)
        except Refused as problem:
            raise Broken(extension_file(name), str(problem)) from problem
        if extension is None:
            continue
        problems = kept_state_problems(extension)
        if problems:
            raise Broken(extension_file(name), f"{extension_file(name)} " + "; ".join(problems))


def guard(workspace):
    """Before a command: a state file that breaks the standard goes back to the
    snapshot, when the snapshot holds it, and the command is refused. A file the
    snapshot does not hold cannot be restored: the command goes on, with a
    warning, since the file may be another tool's."""
    try:
        check_state(workspace)
        return None
    except Broken as problem:
        names = snapshot_names(workspace)
        if names is None or problem.file not in names or not may_restore(workspace, problem.file):
            return f"Warning: {problem} It is not in the snapshot, so nothing was restored; check it with `check`."
        restore_snapshot(workspace, problem.file)
        try:
            check_state(workspace)
        except Refused as again:
            raise Refused(f"{problem} Restoring the snapshot did not mend it: {again}; ask the user what to do") from again
        raise Refused(
            f"the state did not hold: {problem} {problem.file} was restored to what this script last wrote, "
            f"and what was there is in {problem.file}.broken. Check what it says, then go on."
        ) from problem


def record_value(workspace, arguments):
    """Sets or adds a value of a record extension, or shows what it holds."""
    definition = read_record_definition(arguments.definition)
    name = definition["name"]
    file = extension_file(name)
    progress = running(workspace, arguments)
    current = read_extension(workspace, name)
    if current is not None and not is_record(current):
        raise Refused(f"{file} holds an extension that is not a record; choose another name for this one")
    values = dict(current["values"]) if current is not None else {}
    fields = definition["fields"]
    dropped = [
        field for field, value in values.items()
        if field not in fields or isinstance(value, list) != (fields[field]["type"] == "log")
    ]
    set_aside_values = dict(current.get("setAside", {})) if current is not None else {}
    for field in dropped:
        set_aside_values[field] = values.pop(field)
        print(f"Warning: the definition no longer has `{field}` of this kind; its value is kept under `setAside` in {file}.")
    if arguments.action == "reset":
        values, set_aside_values = {}, {}
    elif arguments.action != "show":
        if len(arguments.values) < 2:
            raise Refused(f"`{arguments.action}` needs a field and a value: extension <definition> {arguments.action} <field> \"<value>\"")
        field, text = arguments.values[0], " ".join(arguments.values[1:])
        if field not in fields:
            raise Refused(f"`{field}` is not a field of {name}; its fields are {', '.join(fields)}")
        if not is_line(text):
            raise Refused("a value is one line of text")
        spec, now = fields[field], now_text()
        if arguments.action == "set":
            if spec["type"] != "text":
                raise Refused(f"`{field}` is a log: add a line with `add`")
            values[field] = {"at": now, "text": text}
        else:
            if spec["type"] != "log":
                raise Refused(f"`{field}` holds one text: change it with `set`")
            values[field] = [*values.get(field, []), {"at": now, "text": text}]
    record = {
        "title": definition["title"],
        "keep": bool(definition.get("keep", False)),
        "definition": definition,
        "values": values,
        "items": show_items(definition, values),
    }
    if set_aside_values:
        record["setAside"] = set_aside_values
    problems = record_problems(record)
    if problems:
        raise Refused(f"{file} " + "; ".join(problems))
    # Showing registers the definition too, so that the reminders of the flow know it.
    if not record["keep"]:
        exclude_from_git(workspace, file)
    write_text(inside(workspace, file), json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    if name not in progress.get("extensions", []):
        progress["extensions"] = [*progress.get("extensions", []), name]
    write_progress(workspace, progress)
    if arguments.action == "show":
        for field in fields:
            value = values.get(field)
            entries = [] if value is None else ([value] if fields[field]["type"] == "text" else value)
            print(f"{field}: " + ("; ".join(entry["text"] for entry in entries) if entries else "nothing yet"))
    elif arguments.action == "reset":
        print(f"{name} is empty.")
    else:
        print(f"{name}.{arguments.values[0]} recorded.")


def step_report(workspace, definition, state, progress, agent, left=None, pending=()):
    """What the agent reads: what is still due for the step it left, then the
    step it is in, then what that step asks it to record."""
    out = []
    if pending:
        out.append(f"Still due for {left}; not blocked, write it now:")
        out += [f"  - {line}" for line in pending]
    out.append(flow_text(definition, state, progress, agent))
    if "finishedAt" not in state:
        due = due_in(workspace, state["step"])
        if due:
            out += ["", "Record in this step:"] + [f"  - {line}" for line in due]
    return "\n".join(out)


# Flows


FLOW_SCHEMA = Path(__file__).resolve().parent.parent / "assets/flow.schema.json"
GATE_SECONDS = 600
# The targets of on_success and on_fail that are not names of steps.
KEYWORDS = ("_NEXT_", "_RETURN_", "_SELF_", "_USER_INPUT_", "_AGENT_INPUT_", "_END_")


def load_yaml(text):
    """With the PyYAML that comes with this script, so nothing is installed."""
    third_party = str(Path(__file__).resolve().parent / "3rd-party")
    if third_party not in sys.path:
        sys.path.insert(0, third_party)
    import yaml

    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(" ".join(str(error).split())) from error


def read_definition(path):
    file = Path(path).resolve()
    try:
        definition = load_yaml(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise Refused(f"the flow file {path} cannot be read: {error}") from error
    problems = schema_problems(definition, json.loads(FLOW_SCHEMA.read_text(encoding="utf-8")))
    problems = problems or list(wrong_names(definition))
    if problems:
        raise Refused(f"the flow file {path} is wrong: " + "; ".join(problems))
    definition["folder"] = file.parent
    definition["file"] = file
    definition["by_name"] = {step["name"]: step for step in definition["steps"]}
    return definition


def wrong_names(definition):
    """What a schema cannot say: that every step named somewhere is there."""
    names = [step["name"] for step in definition["steps"]]
    if not definition["flows"]:
        yield "`flows` names no flow"
    for name in sorted({name for name in names if names.count(name) > 1}):
        yield f"two steps are named `{name}`"
    for flow, entry in definition["flows"].items():
        steps = entry["steps"]
        for name in steps:
            if name not in names:
                yield f"flow `{flow}` has the unknown step `{name}`"
        for name in entry.get("approve", []):
            if name not in steps:
                yield f"flow `{flow}` approves `{name}`, which is none of its steps"
    for step in definition["steps"]:
        for key in ("on_success", "on_fail"):
            if key in step and step[key] not in KEYWORDS and step[key] not in names:
                yield f"step `{step['name']}`: {key} leads to the unknown step `{step[key]}`"


def flow_steps(definition, flow):
    """The names of the steps of one flow, in order."""
    return definition["flows"][flow]["steps"]


def off_path(definition, flow):
    """The steps of a flow that only a target of another step leads to."""
    steps = {step["name"]: step for step in definition["steps"]}
    path = flow_steps(definition, flow)
    found = list(path)
    for name in found:
        for key in ("on_success", "on_fail"):
            target = steps[name].get(key)
            if target in steps and target not in found:
                found.append(target)
    return found[len(path) :]


def flow_state(workspace, definition):
    """The extension of the flow and its state in it, or None before the start."""
    extension = read_extension(workspace, definition["name"]) or {}
    state = extension.get("flow")
    if state is None:
        return extension, None
    known = isinstance(state, dict) and state.get("name") in definition["flows"]
    path = flow_steps(definition, state["name"]) if known else []
    fits = known and (state.get("step") in path or (state.get("step") in off_path(definition, state["name"]) and state.get("return") in path))
    if not fits:
        raise Refused(
            f"{extension_file(definition['name'])} does not fit this flow file. "
            "Ask the user: repair it, or begin anew with `flow <file> start --replace`"
        )
    return extension, state


def running_flow(workspace, arguments):
    definition = read_definition(arguments.definition)
    progress = running(workspace, arguments)
    extension, state = flow_state(workspace, definition)
    if state is None:
        raise Refused("the flow has not started here; use `flow <file> start`")
    return definition, progress, extension, state


def target_spec(definition, state, outcome):
    """Where the step says a success or a failure leads: a step or a codeword."""
    default = "_NEXT_" if outcome == "success" else "_SELF_"
    spec = definition["by_name"][state["step"]].get(f"on_{outcome}", default)
    if spec in KEYWORDS:
        return spec
    # A step that this flow does not have is left out.
    return spec if spec in [*flow_steps(definition, state["name"]), *off_path(definition, state["name"])] else default


def resolve(definition, state, spec):
    """The step a target stands for, or None to end the flow."""
    if spec == "_NEXT_":
        return next_step(definition, state)
    if spec == "_RETURN_":
        off = state["step"] not in flow_steps(definition, state["name"])
        return state["return"] if off else state.get("from", state["step"])
    if spec == "_SELF_":
        return state["step"]
    return None if spec == "_END_" else spec


def choices(definition, state):
    """The steps that `go --to` may name, once a target left the choice open."""
    if "finishedAt" in state or state.get("choose") == "user":
        return [*flow_steps(definition, state["name"]), *off_path(definition, state["name"])] + (["_END_"] if state.get("choose") else [])
    if state.get("choose") != "agent":
        return []
    path = flow_steps(definition, state["name"])
    here = state["step"] if state["step"] in path else state["return"]
    return path[: path.index(here)]


def next_step(definition, state):
    """The step after the current one, or None at the last."""
    steps = flow_steps(definition, state["name"])
    if state["step"] not in steps:
        return state["return"]
    return dict(zip(steps, steps[1:])).get(state["step"])


def awaits_approval(definition, state):
    return state["step"] in definition["flows"][state["name"]].get("approve", []) and "approval" not in state


def own_command(definition, command):
    """The command for this system. A word that starts with ./ and names a
    file beside the flow file means that file, not one in the workspace."""
    if isinstance(command, dict):
        system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
        if system not in command:
            raise Refused(f"a verify_cmd of the flow has no command for {system}: " + json.dumps(command))
        command = command[system]

    def resolve(match):
        file = definition["folder"] / match.group(1)
        if not file.exists():
            return match.group(0)
        path = file.as_posix()
        return f'"{path}"' if os.name == "nt" else shlex.quote(path)

    return re.sub(r"(?<!\S)\./(\S+)", resolve, command)


class Failed(Refused):
    """A command of verify_cmd ran and did not pass."""


def run_shell(line, workspace, given):
    """Runs a command line. When it takes too long, what it started ends with it."""
    with subprocess.Popen(
        line, shell=True, cwd=workspace, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace", start_new_session=os.name != "nt",
    ) as process:
        try:
            out, err = process.communicate(given, timeout=GATE_SECONDS)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise
    return subprocess.CompletedProcess(line, process.returncode, out, err)


def run_gates(workspace, definition, state, commands):
    """Runs each command in the workspace. It fails with what it printed, or
    passes and may print a JSON object, which it gets back as `data` later."""
    data = dict(state["data"])
    for command in commands:
        line = own_command(definition, command)
        try:
            done = run_shell(line, workspace, json.dumps({**state, "data": data}))
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Refused(f"the gate `{line}` cannot run: {error}") from error
        if done.returncode != 0:
            said = (done.stdout + done.stderr).strip()[-2000:]
            raise Failed(f"the gate `{line}` failed with exit code {done.returncode}: {said}")
        try:
            answer = json.loads(done.stdout.strip() or "{}")
        except ValueError:
            continue
        if isinstance(answer, dict):
            data.update(answer)
    return data


def flow_item(definition, state):
    """The steps as a person sees them, for any reader of the standard."""
    steps = list(flow_steps(definition, state["name"]))
    if state["step"] not in steps:
        # Shown where it happens: before the step it returns to.
        steps.insert(steps.index(state["return"]), state["step"])
    here = steps.index(state["step"])
    shown = [{"name": name, "state": "done" if place < here else "current" if place == here else "next"} for place, name in enumerate(steps)]
    if "finishedAt" in state:
        shown = [{"name": name, "state": "done"} for name in steps]
    return {"kind": "flow", "label": state["name"], "steps": shown}


def result_items(state):
    """What the agent said it produced, the latest for each step, for a person."""
    latest = {entry["step"]: entry["text"] for entry in state["log"] if entry["event"] == "result"}
    return [{"label": step, "text": text} for step, text in latest.items()]


def refuse_no_plan(progress):
    """A flow comes on top of the plan: a person must see what is done in this
    work, not only the steps that every work goes through."""
    if not any(part["state"] == "current" for part in progress.get("plan", [])):
        raise Refused(
            "the plan has no current part, so the user sees only the steps of the flow. Say what this work does next with "
            "`update --plan \"<step>\" ...`, in steps of its own rather than the flow's"
        )


def needs_clarification(part):
    return bool(part.get("needClarification"))


def plan_entry_spec(entry):
    if isinstance(entry, dict):
        return entry["name"], bool(entry.get("need_clarification"))
    return entry, False


def lay_route(definition, flow, progress):
    """Writes the flow's route into the plan: what the agent then makes
    specific. What is done stays. False when the flow declares no route."""
    done = {part["name"] for part in progress.get("plan", []) if part["state"] == "done"}
    raw = [
        plan_entry_spec(entry)
        for name in flow_steps(definition, flow)
        for entry in definition["by_name"][name].get("plan_entries", [])
    ]
    seen = set()
    route = []
    clarify = set()
    for line, need in raw:
        if line not in done and line not in seen:
            seen.add(line)
            route.append(line)
            if need:
                clarify.add(line)
    if not route:
        return False
    before = current_step(progress)
    set_plan(progress, route)
    for part in progress["plan"]:
        if part["name"] in clarify and part["state"] != "done":
            part["needClarification"] = True
    if current_step(progress) != before:
        progress["stepSince"] = now_text()
    return True


def refuse_open_plan(progress, step):
    """Nothing is built on a plan that still has a part needing clarification."""
    open_parts = [part["name"] for part in progress.get("plan", []) if part["state"] != "done" and needs_clarification(part)]
    if open_parts:
        raise Refused(
            f"`{step}` ends with a clarified plan. Replace these entries with real steps, using `update --plan`: "
            + "; ".join(open_parts)
        )


def plan_text(progress):
    plan = (progress or {}).get("plan", [])
    lines = ["Your plan is the route of this flow in the detail of this work. As soon as you know more, replace any entry needing clarification with real, small steps:"]
    lines += [
        f"  {number}. [{part['state']}] {part['name']}" + (" (needs clarification)" if needs_clarification(part) else "")
        for number, part in enumerate(plan, 1)
    ]
    if any(part["state"] == "current" and needs_clarification(part) for part in plan):
        lines.append("The current part still needs clarification: replace it with real steps before you work on it.")
    return lines if plan else ["Plan: empty. Write one with `update --plan`."]


def command_lines(definition, state, agent):
    """The commands as they are typed, so that none has to be put together."""
    python = "python" if shutil.which("python") else "python3"
    script = f'{python} "{Path(__file__).resolve().as_posix()}"'
    by = f'--agent "{agent}"' if agent else "--agent \"<your tool's name>\""
    flow = f'{script} flow "{definition["file"].as_posix()}"'
    lines = ["Commands:", f"  a plan part is finished: {script} update --next {by}"]
    lines.append(f'  the plan changes (all parts that are left, current first): {script} update --plan "<step>" "<step>" {by}')
    if awaits_approval(definition, state):
        lines.append(f'  the user approved: {flow} approve "<their words>" {by}')
    if choices(definition, state):
        lines.append(f'  move elsewhere: {flow} go --to "<step>" --reason "<why>" {by}')
    result = ' --result "<what you produced, and how you verified it>"' if "outcome" in definition["by_name"][state["step"]] else ""
    lines.append(f"  this step is finished: {flow} go{result} {by}")
    return lines


def move(definition, state, target):
    """To a step, remembering where it was come from."""
    path = flow_steps(definition, state["name"])
    if target in path:
        state.pop("return", None)
    elif state["step"] in path:
        state["return"] = state["step"]
    if target != state["step"]:
        state["from"] = state["step"]
    state["step"] = target
    state["enteredAt"] = now_text()
    # An approval, or an open choice, is for one visit of a step.
    state.pop("approval", None)
    state.pop("choose", None)


def fail(workspace, arguments, definition, progress, extension, state, why):
    """Goes where the step says a failure leads, and always refuses the command."""
    step, why = state["step"], " ".join(why.split())
    spec = target_spec(definition, state, "fail")
    log_flow(state, arguments, "failed", why)
    target, said, ended = None, "", False
    if spec == "_END_":
        ended = True
        said = "The flow ends unfinished here; tell the user, then `finish --unfinished`."
    elif spec in ("_USER_INPUT_", "_AGENT_INPUT_"):
        state["choose"] = "user" if spec == "_USER_INPUT_" else "agent"
        if spec == "_USER_INPUT_":
            progress["state"] = "waiting"
            progress["waitingFor"] = [f"`{step}` failed: {why}. Say what to do next."]
            said = "Ask the user what to do next. After their answer, run `update`, then `go` to retry or `go --to`."
        else:
            said = "Fix it and `go` again, or move back with `go --to <step> --reason \"<why>\"`."
    else:
        target = resolve(definition, state, spec)
        if target == step:
            said = "Fix it and try again."
        else:
            move(definition, state, target)
            said = f"You are now in {target}."
    write_flow(workspace, definition, progress, extension, state)
    if ended:
        give_up_flow(workspace, definition["name"], read_extension(workspace, definition["name"]))
    refresh_snapshot(workspace)
    text = f"`{step}` failed: {why}\n{said}"
    if not ended and (target not in (None, step) or state.get("choose")):
        text += "\n\n" + flow_text(definition, state, progress, arguments.agent)
    raise Refused(text)


def flow_text(definition, state, progress, agent=None):
    """What the agent reads: the current step alone, where it can go, and the
    part of the plan it is at, which it keeps up to date beside the flow."""
    if "finishedAt" in state:
        return f"{definition['title']}, {state['name']}: finished. To reopen it: `go --to <step> --reason \"<why>\"`."
    lines = [f"{definition['title']}, {state['name']}: step {state['step']}", "", definition["by_name"][state["step"]]["instruction"].strip(), ""]
    here = definition["by_name"][state["step"]]
    if "outcome" in here:
        lines.append("Outcome, what must exist when this step is done: " + here["outcome"].strip())
    if "verify_agent" in here:
        lines.append("Verify before `go`: " + here["verify_agent"].strip())
    if awaits_approval(definition, state):
        lines.append("Before `go`: the user approves this step; record their words with `approve`.")
    if here.get("verify_cmd"):
        lines.append("`go` runs these gates itself and stops if one fails: " + "; ".join(own_command(definition, command) for command in here["verify_cmd"]))
    after = resolve(definition, state, target_spec(definition, state, "success")) if target_spec(definition, state, "success") not in ("_USER_INPUT_", "_AGENT_INPUT_") else "a choice"
    lines.append((f"`go` -> {after}" if after else "`go` finishes the flow") + ". Take it before you do anything of a later step.")
    failure = target_spec(definition, state, "fail")
    described = {
        "_SELF_": "keeps you here",
        "_USER_INPUT_": "stops for the user to decide",
        "_AGENT_INPUT_": "lets you fix it here or move back to an earlier step",
        "_END_": "ends the flow unfinished",
    }.get(failure) or f"leads to {resolve(definition, state, failure)}"
    lines.append(f"A failed gate, or `go --failed \"<why>\"` when your own verification fails, {described}.")
    if definition["by_name"][state["step"]].get("require_clarified_plan"):
        lines.append("`go` is refused while any part of the plan needs clarification.")
    lines += ["", *plan_text(progress), "", *command_lines(definition, state, agent)]
    return "\n".join(lines)


def log_flow(state, arguments, event, text):
    state["log"].append({"at": now_text(), "agent": arguments.agent, "step": state["step"], "event": event, "text": text})


def write_flow(workspace, definition, progress, extension, state):
    name = definition["name"]
    # Whoever goes on with a flow that was given up takes it up again.
    state.pop("givenUpAt", None)
    extension = {**extension, "title": definition["title"], "items": [flow_item(definition, state), *result_items(state)], "flow": state}
    if definition.get("keep", False):
        extension["keep"] = True
    else:
        # A kept one may be committed, which is for its owner to decide.
        exclude_from_git(workspace, extension_file(name))
    problems = extension_problems(name, extension)
    if problems:
        raise Refused(f"the extension {name} " + "; ".join(problems))
    if name not in progress.get("extensions", []):
        progress["extensions"] = [*progress.get("extensions", []), name]
    # Before the progress file, so that a reader finds what its list names.
    write_text(inside(workspace, extension_file(name)), json.dumps(extension, ensure_ascii=False, indent=2) + "\n")
    write_progress(workspace, progress)


def flow_show(workspace, arguments):
    definition = read_definition(arguments.definition)
    _, state = flow_state(workspace, definition)
    if state is None:
        print(f"The flow file is fine, and no flow has started here. Its flows: {', '.join(definition['flows'])}.")
        return
    print(step_report(workspace, definition, state, read_progress(workspace), None))
    notes = [entry for entry in state["log"] if entry["event"] in ("note", "approve", "result")]
    if notes:
        print("\nNotes:")
    for entry in notes:
        print(f"- {entry['at']} {entry['step']}: " + {"approve": "the user approved: ", "result": "result: "}.get(entry["event"], "") + entry["text"])


def flow_start(workspace, arguments):
    definition = read_definition(arguments.definition)
    progress = running(workspace, arguments)
    names = list(definition["flows"])
    flow = arguments.flow or (names[0] if len(names) == 1 else None)
    if flow not in names:
        raise Refused(f"say which flow with --flow: {', '.join(names)}")
    routed = any("plan_entries" in definition["by_name"][name] for name in flow_steps(definition, flow))
    if not routed:
        refuse_no_plan(progress)
    extension, old = {}, None
    try:
        extension, old = flow_state(workspace, definition)
    except Refused:
        if not arguments.replace:
            raise
    unfinished = old is not None and "finishedAt" not in old and "givenUpAt" not in old
    if unfinished and not arguments.replace:
        raise Refused("an unfinished flow is here; go on with it, or ask the user before `start --replace`")
    state = {"name": flow, "step": flow_steps(definition, flow)[0], "data": {}, "log": [], "enteredAt": now_text()}
    state["data"] = run_gates(workspace, definition, state, definition["flows"][flow].get("verify_cmd", []))
    if unfinished:
        # Changed to another flow: what was noted still holds, but no approval does.
        state["log"] = [entry for entry in old["log"] if entry["event"] == "note"]
    before = [part["name"] for part in progress.get("plan", []) if part["state"] != "done"]
    if lay_route(definition, flow, progress):
        kept = {part["name"] for part in progress["plan"]}
        replaced = [name for name in before if name not in kept]
        if replaced:
            print(f"The flow's route replaced these parts of the plan; put back what still holds with `update --plan`: {'; '.join(replaced)}")
    log_flow(state, arguments, "start", flow)
    write_flow(workspace, definition, progress, extension, state)
    print(step_report(workspace, definition, state, progress, arguments.agent))


def flow_go(workspace, arguments):
    definition, progress, extension, state = running_flow(workspace, arguments)
    step, data, choose = state["step"], state["data"], None
    if progress["state"] == "waiting":
        raise Refused("the work waits for the user; record the approval with `approve`, or run `update` once they answered")
    if arguments.to is not None:
        if arguments.to not in choices(definition, state):
            raise Refused(f"`{step}` does not let you move to `{arguments.to}` now; open: {', '.join(choices(definition, state)) or 'only `go`'}")
        if not is_line(arguments.reason):
            raise Refused("say why, in one line, with `--reason`; for a choice of the user, their words")
        log_flow(state, arguments, "note", f"moved to {arguments.to}: {arguments.reason}")
        target = resolve(definition, state, arguments.to)
    else:
        if "finishedAt" in state:
            raise Refused(flow_text(definition, state, progress))
        if arguments.failed is not None:
            if not is_line(arguments.failed):
                raise Refused("say in one line why it failed")
            fail(workspace, arguments, definition, progress, extension, state, arguments.failed)
        try:
            data = run_gates(workspace, definition, state, definition["by_name"][step].get("verify_cmd", []))
        except Failed as failure:
            fail(workspace, arguments, definition, progress, extension, state, str(failure))
        if awaits_approval(definition, state):
            raise Refused(f"the user has not approved `{step}`; show them the result, then record their words with `approve`")
        if definition["by_name"][step].get("require_clarified_plan"):
            refuse_open_plan(progress, step)
        if "outcome" in definition["by_name"][step]:
            if not is_line(arguments.result):
                raise Refused(f"`{step}` has an outcome: say in one line what you produced, with `go --result \"...\"`")
            log_flow(state, arguments, "result", arguments.result)
        spec = target_spec(definition, state, "success")
        if spec in ("_USER_INPUT_", "_AGENT_INPUT_"):
            choose, target = "user" if spec == "_USER_INPUT_" else "agent", step
        else:
            target = resolve(definition, state, spec)
    if target is not None:
        refuse_no_plan(progress)
    pending = due_in(workspace, step, state.get("enteredAt", ""))
    log_flow(state, arguments, "go", target or "finished")
    state["data"] = data
    state.pop("finishedAt", None)
    if target is None:
        state.pop("approval", None)
        state.pop("choose", None)
        state["finishedAt"] = now_text()
    else:
        move(definition, state, target)
    if choose:
        state["choose"] = choose
        if choose == "user":
            progress["state"] = "waiting"
            progress["waitingFor"] = [f"`{step}` is done. Say what to do next."]
    write_flow(workspace, definition, progress, extension, state)
    take_snapshot(workspace)
    print(step_report(workspace, definition, state, progress, arguments.agent, left=step, pending=pending))


def flow_approve(workspace, arguments):
    definition, progress, extension, state = running_flow(workspace, arguments)
    if "finishedAt" in state or not awaits_approval(definition, state):
        raise Refused(f"`{state['step']}` waits for no approval; use `go`")
    if not is_line(arguments.words):
        raise Refused("give the user's own words, in one line")
    # What the user approves must be complete.
    try:
        run_gates(workspace, definition, state, definition["by_name"][state["step"]].get("verify_cmd", []))
    except Failed as failure:
        fail(workspace, arguments, definition, progress, extension, state, str(failure))
    state["approval"] = arguments.words
    log_flow(state, arguments, "approve", arguments.words)
    if progress["state"] == "waiting":
        progress["state"] = "working"
        progress.pop("waitingFor", None)
        if current_step(progress) is not None:
            progress["stepSince"] = now_text()
    write_flow(workspace, definition, progress, extension, state)
    print("Recorded. Go on with `go`.")


def flow_note(workspace, arguments):
    definition, progress, extension, state = running_flow(workspace, arguments)
    if not all(is_line(text) for text in arguments.text):
        raise Refused("each note must be one line")
    for text in arguments.text:
        log_flow(state, arguments, "note", text)
    write_flow(workspace, definition, progress, extension, state)
    print("Noted.")


def unfinished_flows(workspace, progress):
    """The extensions of this work whose flow has not come to its end."""
    for name in progress.get("extensions", []):
        try:
            extension = read_extension(workspace, name)
        except Refused:
            continue
        state = (extension or {}).get("flow")
        if isinstance(state, dict) and "finishedAt" not in state and "givenUpAt" not in state:
            yield name, extension


def give_up_flow(workspace, name, extension):
    """Leaves no current step behind, and never says that the flow was finished."""
    extension["flow"]["givenUpAt"] = now_text()
    for item in extension.get("items", []):
        for step in item.get("steps", []) if isinstance(item, dict) else []:
            if step["state"] == "current":
                step.update(state="next")
                step.pop("status", None)
    write_text(inside(workspace, extension_file(name)), json.dumps(extension, ensure_ascii=False, indent=2) + "\n")


# What the agent says about its work


def decide(workspace, arguments):
    progress = running(workspace, arguments)
    if not arguments.decision and not arguments.replace:
        raise Refused("say what you decided")
    before = [] if arguments.replace else progress.get("decisions", [])
    made = {"at": now_text(), "agent": arguments.agent}
    progress["decisions"] = [*before, *({"text": text, **made} for text in arguments.decision)]
    write_progress(workspace, progress)
    print(describe(progress))


def screenshot(workspace, arguments):
    """Adds images that confirm the result of the current part."""
    progress = running(workspace, arguments)
    current = next((part for part in progress.get("plan", []) if part["state"] == "current"), None)
    if current is None:
        raise Refused("a screenshot needs a current part in the plan")
    shots = current.setdefault("screenshots", [])
    for given in arguments.path:
        # A path is meant from where the agent is, or from the workspace.
        for base in (Path("."), workspace):
            path = (base / given).resolve()
            if path.is_file():
                break
        else:
            raise Refused(f"there is no file {given}")
        if not path.is_relative_to(workspace):
            raise Refused(f"{given} is outside the workspace; copy it to {SCREENSHOTS} first")
        shot = path.relative_to(workspace).as_posix()
        if shot.startswith(f"{SCREENSHOTS}/"):
            exclude_from_git(workspace, SCREENSHOTS)
        if shot not in shots:
            shots.append(shot)
    write_progress(workspace, progress)
    print(describe(progress))


def status(workspace, arguments):
    if arguments.record is not None:
        record_folder(workspace, arguments.record)
        progress = read_progress(workspace, f"{HISTORY}/{arguments.record}/progress.json")
        print(describe(progress, record=True))
        if "doneWhen" in progress:
            done_when = progress["doneWhen"]
            items = [done_when] if isinstance(done_when, str) else done_when
            print("Done when: " + "; ".join(items))
        for part in progress.get("plan", []):
            print(f"  [{part['state']}] {part['name']}")
        for decision in progress.get("decisions", []):
            print(f"Decided: {decision_text(decision)}")
        return
    progress = read_progress(workspace)
    print("No work is running." if progress is None else describe(progress))
    records = record_names(workspace)
    if records:
        print(f"Earlier work: {len(records)} record(s) (run `history` to list, `status --record <name>` to read one).")


def finish(workspace, arguments):
    """Marks the work finished and keeps it, so the user can read it, build on
    it, or object to a decision. Only `clear` removes it."""
    refuse_foreign(workspace)
    progress = read_progress(workspace)
    if progress is None:
        raise Refused("no work is running here; there is nothing to finish")
    left = [part["name"] for part in progress.get("plan", []) if part["state"] == "next"]
    if progress["state"] != "finished" and left and not arguments.unfinished:
        raise Refused(
            f"the plan is not done; left: {'; '.join(left)}. Do these parts, or drop what is not needed "
            "with `update --plan`. Work that is given up ends with `finish --unfinished`"
        )
    flows = list(unfinished_flows(workspace, progress)) if progress["state"] != "finished" else []
    if flows and not arguments.unfinished:
        raise Refused(
            f"the flow of {flows[0][0]} is not finished; go on with `flow`. "
            "Work that is given up ends with `finish --unfinished`"
        )
    remove_section(workspace)
    for name, extension in flows:
        give_up_flow(workspace, name, extension)
    if progress["state"] != "finished":
        sign(progress, arguments)
        progress["state"] = "finished"
        for part in progress.get("plan", []):
            if part["state"] == "current":
                part["state"] = "next" if arguments.unfinished else "done"
                part.pop("status", None)
        progress.pop("waitingFor", None)
        progress.pop("step", None)
        progress.pop("stepSince", None)
        progress["finishedAt"] = now_text()
        write_progress(workspace, progress)
    set_viewer(workspace)
    print(f"Finished. Kept for the user: {workspace / PROGRESS}")
    print(f"The user opens it with {workspace / OPENER}; run `clear` only once they agree.")


def history(workspace, _arguments):
    names = record_names(workspace)
    if not names:
        print("There is no earlier work.")
    for name in names:
        try:
            line = describe(read_progress(workspace, f"{HISTORY}/{name}/progress.json"), record=True)
        except Refused:
            line = "cannot be read"
        print(f"{name}  {line}")


def clear(workspace, arguments):
    """Removes finished work, or one record; run it only when the user agrees."""
    if arguments.record is not None:
        remove_record(workspace, arguments.record)
        print(f"Cleared {arguments.record}.")
        return
    refuse_foreign(workspace)
    try:
        progress = read_progress(workspace)
    except Refused as problem:
        raise Refused(f"{problem}. It may be unfinished work, so nothing was removed; ask the user to repair or move it") from problem
    if progress is not None and progress["state"] != "finished":
        raise Refused("the work here is not finished; run `finish` first, or ask the user")
    remove_section(workspace)
    remove_extensions(workspace)
    remove_screenshots(workspace)
    inside(workspace, PROGRESS).unlink(missing_ok=True)
    for file in VIEWER:
        inside(workspace, file).unlink(missing_ok=True)
    remove_snapshot(workspace)
    folder = inside(workspace, ".transparent-agent")
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
    print("Cleared.")
    for name in extension_names(workspace):
        print(f"Kept for its owner: {workspace / extension_file(name)}")


def view(workspace, arguments):
    """Runs the live terminal UI for .transparent-agent/progress.json."""
    set_viewer(workspace)
    script = inside(workspace, OPENER)
    shown = inside(workspace, ".transparent-agent")
    command = [sys.executable, str(script), str(shown), "--interval", str(arguments.interval)]
    if arguments.record is not None:
        record_folder(workspace, arguments.record)
        command += ["--record", arguments.record]
    if arguments.once:
        command.append("--once")
    done = subprocess.run(command)
    if done.returncode != 0:
        raise SystemExit(done.returncode)


def check(workspace, _arguments):
    problems = list(workspace_problems(workspace))
    for problem in problems:
        print(problem)
    if problems:
        raise SystemExit(1)
    print("No problems.")
    progress = read_progress(workspace)
    if progress is not None and same_step_for(progress):
        print(f"But it is the {same_step_for(progress)}: run `update` with what happens now.")


def workspace_problems(workspace):
    progress = None
    has_file = (workspace / PROGRESS).exists()
    try:
        progress = read_progress(workspace)
    except Refused as problem:
        yield str(problem)
    if progress is not None and is_stale(progress):
        yield f"{PROGRESS} is stale; run `update`, or `finish` if the work is over"
    for file in VIEWER:
        path = inside(workspace, file)
        if progress is not None and path.exists() and path.read_bytes() != asset_bytes(file):
            yield f"{file} is not this skill's; run `update` to put it back"
    try:
        agents = read_text(inside(workspace, "AGENTS.md")) or ""
        section = find_section(agents)
    except Refused as problem:
        yield str(problem)
    else:
        if section is not None and (not has_file or (progress or {}).get("state") == "finished"):
            yield "AGENTS.md has the temporary section, but no work is running; run `finish`"
        elif section is not None and agents[section[1] :].strip():
            yield "the temporary section must be the last in AGENTS.md; move it to the end"
    if BEGIN in (git(workspace, "show", ":./AGENTS.md") or ""):
        yield "the temporary section is staged or committed in AGENTS.md; take it out"
    for file in (PROGRESS, *VIEWER):
        if (git(workspace, "ls-files", "--", file) or "").strip():
            yield f"{file} is staged or committed; run `git rm --cached {file}`"
    for folder in (HISTORY, SCREENSHOTS):
        if (git(workspace, "ls-files", "--", folder) or "").strip():
            yield f"{folder} is staged or committed; run `git rm -r --cached {folder}`"
    for part in (progress or {}).get("plan", []):
        for shot in part.get("screenshots", []):
            if not (workspace / shot).is_file():
                yield f"the screenshot {shot} of `{part['name']}` is missing"
    found = extension_names(workspace)
    for name in found:
        try:
            extension = read_extension(workspace, name)
        except Refused as problem:
            yield str(problem)
            continue
        if extension is not None:
            for found_problem in kept_state_problems(extension):
                yield f"{extension_file(name)} {found_problem}"
        stages = [step for item in extension.get("items", []) if isinstance(item, dict) for step in item.get("steps", [])]
        if (progress or {}).get("state") == "finished" and any(step["state"] == "current" for step in stages):
            yield f"{extension_file(name)} shows a current step, but the work is finished; its owner writes the last state before `finish`"
    if progress is not None:
        listed = progress.get("extensions", [])
        for name in listed:
            if name not in found:
                yield f"{PROGRESS} lists the extension {name}, but {extension_file(name)} is missing"
        for name in found:
            if name not in listed:
                yield f"{extension_file(name)} is not listed in {PROGRESS}, so readers ignore it"


# The command line


def parse(arguments):
    parser = argparse.ArgumentParser(
        description="Report an AI agent's work in a folder, by the Transparent Agent standard."
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"transparent-agent skill {SKILL_VERSION} (spec {SPEC_VERSION}, format {FORMAT})",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--workspace", metavar="FOLDER", help="the folder the work is in")
    work = argparse.ArgumentParser(add_help=False)
    work.add_argument("--plan", nargs="+", metavar="PART", help="what is left to do, in order")
    work.add_argument("--done", nargs="*", metavar="PART", help="with --plan: what is done already, in order")
    work.add_argument("--step", help="what happens now")
    work.add_argument(
        "--status",
        help="short progress status of the current step (1–3 words, e.g. Analysis, Design, Implementation, Testing, Review, Documentation)",
    )
    name = argparse.ArgumentParser(add_help=False)
    name.add_argument("--agent", help="your tool's name; required")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(run, text, *parents):
        command = commands.add_parser("flow" if run is flow_show else run.__name__.replace("_", "-"), help=text, parents=[common, *parents])
        command.set_defaults(run=run)
        return command

    command = add(start, "begin to report work", work, name)
    command.add_argument("--task", required=True, help="the work in one line")
    command.add_argument("--done-when", nargs="+", metavar="CONDITION", help="what will be true when it is finished, one condition each")
    command.add_argument("--replace", action="store_true", help="take the place of other work, which moves to the history")
    command.add_argument("--no-section", action="store_true", help="leave AGENTS.md alone")
    command = add(update, "say what happens now", work, name)
    command.add_argument("--task", help="the work in one line, when it changed")
    command.add_argument("--done-when", nargs="+", metavar="CONDITION", help="what will be true when it is finished, when it changed")
    command.add_argument("--next", action="store_true", help="the current part of the plan is done")
    command = add(wait, "say what the person must answer", name)
    command.add_argument("question", nargs="+")
    command = add(take_over, "continue the work of another agent or session", name)
    command.add_argument("--record", metavar="NAME", help="earlier work to go on with, as `history` names it")
    command.add_argument("--no-section", action="store_true", help="leave AGENTS.md alone when the work is reopened")
    command = add(extend, "show something of your own workflow", name)
    command.add_argument("name", help="your workflow's name, such as photo-sorter")
    command.add_argument("--schema", metavar="PATH", help="JSON Schema file of this extension, validated before writing")
    command.add_argument("--patch", metavar="JSON", help="RFC 7396 JSON Merge Patch object to apply to the extension")
    command.add_argument("--patch-file", metavar="PATH", help="file containing a JSON Merge Patch object to apply")
    command.add_argument("--data", metavar="JSON", help="full JSON object replacing the extension")
    command.add_argument("--data-file", metavar="PATH", help="file containing the full JSON object replacing the extension")
    command.add_argument("--title", help="a heading for the user")
    command.add_argument("--items", nargs="*", metavar="LINE", help="the lines under it")
    command.add_argument("--labelled", nargs=2, action="append", metavar=("LABEL", "LINE"), help="a line under a label; repeat it for more")
    command.add_argument("--items-json", metavar="JSON", help="JSON array of items (plain lines, labelled, flow, or progress)")
    command = add(flow_show, "go through a flow that a YAML file defines; alone, show the current step")
    command.add_argument("definition", help="the YAML file of the flow")
    actions = command.add_subparsers(dest="action", metavar="ACTION")
    # Without a default, which would take the place of a value given before the action.
    writes = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    writes.add_argument("--workspace", metavar="FOLDER", help="the folder the work is in")

    def act(run, text):
        action = actions.add_parser(run.__name__.removeprefix("flow_"), help=text, parents=[writes, name])
        action.set_defaults(run=run)
        return action

    action = act(flow_start, "begin the flow in the work that runs")
    action.add_argument("--flow", metavar="NAME", help="which flow, when the file has more than one")
    action.add_argument("--replace", action="store_true", help="take the place of an unfinished flow, once the user agrees; its notes stay")
    action = act(flow_go, "go on, or where a failure leads")
    action.add_argument("--to", metavar="STEP", help="move to this step, when a failure left the choice open or the flow is finished")
    action.add_argument("--reason", metavar="WHY", help="with --to: why; for a choice of the user, their words")
    action.add_argument("--result", metavar="LINE", help="what this step produced; required when it has an outcome")
    action.add_argument("--failed", metavar="WHY", help="your verification failed: go where on_fail leads")
    action = act(flow_approve, "record that the user approved this step")
    action.add_argument("words", help="the user's own words")
    action = act(flow_note, "write down what must not be lost")
    action.add_argument("text", nargs="+")
    command = commands.add_parser("extension", help="set, add to, or show a value that an extension keeps", parents=[common, name])
    command.set_defaults(run=record_value)
    command.add_argument("definition", help="the YAML definition of the extension")
    command.add_argument("action", choices=["set", "add", "show", "reset"])
    command.add_argument("values", nargs="*", help="the field, then its one line of text")
    command = add(decide, "say what you chose that the person may object to", name)
    command.add_argument("decision", nargs="*")
    command.add_argument("--replace", action="store_true", help="these take the place of all before")
    command = add(screenshot, "add images that confirm the result of the current part", name)
    command.add_argument("path", nargs="+", help="an image inside the workspace")
    command = add(status, "print the work in one line, or read one earlier record")
    command.add_argument("--record", metavar="NAME", help="read this earlier work's plan and decisions, as `history` names it")
    add(check, "find what breaks the standard")
    command = add(finish, "mark the work finished and keep it for the user", name)
    command.add_argument("--unfinished", action="store_true", help="give the work up, with parts of the plan not done")
    add(history, "list the earlier work, the newest first")
    command = add(clear, "remove finished work, once the user agrees")
    command.add_argument("--record", metavar="NAME", help="remove this earlier work instead")
    command = add(view, "open the live terminal UI for the progress file")
    command.add_argument("--interval", type=float, default=1.0, help="seconds between refreshes")
    command.add_argument("--once", action="store_true", help="print once and exit")
    command.add_argument("--record", metavar="NAME", help="show this earlier work instead")
    return parser.parse_args(arguments)


class Plain:
    """A stream that shows what a file says and obeys none of it."""

    def __init__(self, stream):
        self.stream = stream

    def write(self, text):
        return self.stream.write(CONTROL.sub("\ufffd", text))

    def __getattr__(self, name):
        return getattr(self.stream, name)


# What reads only, and so runs beside a writer.
READING = {"status", "history", "view", "check"}


def main(arguments):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stdout, sys.stderr = Plain(sys.stdout), Plain(sys.stderr)
    given = parse(arguments)
    given.handover = None
    try:
        # Without the recorded name, which another agent would only copy.
        if "agent" in given and not is_line(given.agent):
            raise Refused(f"say who you are: add --agent \"<your tool's name>\" to `{given.command}{' ' + given.action if getattr(given, 'action', None) else ''}`")
        workspace = find_workspace(given.workspace)
        with contextlib.nullcontext() if given.command in READING else locked(workspace):
            warning = guard(workspace) if given.command not in UNGUARDED else None
            if warning:
                print(warning)
            given.run(workspace, given)
            # Kept from the first step of a flow on, or from the first record.
            if given.command not in READING and (given.command in ("flow", "extension") or inside(workspace, SNAPSHOT).is_file()):
                refresh_snapshot(workspace)
    except (Refused, OSError, UnicodeError) as problem:
        print(f"transparent-agent: {problem}", file=sys.stderr)
        return 1
    if given.handover:
        print(given.handover)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
