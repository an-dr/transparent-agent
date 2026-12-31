#!/usr/bin/env python3
"""Reports an AI agent's work in a folder, by the Transparent Agent standard.

https://github.com/an-dr/transparent-agent/blob/main/README.md
Needs Python 3.9 or later and nothing else; `flow` needs 3.11, which reads TOML.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

FORMAT = 1
SPEC_VERSION = "0.10.0"
SKILL_VERSION = "2.1.0"
STALE_AFTER = timedelta(minutes=30)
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
    if text and not text.endswith("\n"):
        text += "\n"
    write_text(exclude, f"{text}/{prefix.strip()}{name}\n")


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
    staging = path.with_name(f".{path.name}.new")
    try:
        staging.write_bytes(text.encode("utf-8"))
        if path.exists():
            os.chmod(staging, path.stat().st_mode)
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
    if progress.get("format") != FORMAT:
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
    screenshots."""
    shots = {part["name"]: part["screenshots"] for part in progress.get("plan", []) if "screenshots" in part}
    if done_names is None:
        done = [{"name": part["name"], "state": "done"} for part in progress.get("plan", []) if part["state"] == "done"]
    else:
        done = parts(done_names, "done")
    progress["plan"] = done + parts(names[:1], "current") + parts(names[1:], "next")
    for part in progress["plan"]:
        if part["name"] in shots:
            part["screenshots"] = shots.pop(part["name"])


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
                text = candidate.read_text(encoding="utf-8")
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


# Flows


FLOW_KEYS = {"name", "title", "keep", "flows", "start", "check", "checks", "show", "facts", "recorded", "lists", "step"}
STEP_KEYS = {"name", "stage", "instruction", "needs", "closed", "check", "approve", "next", "exits", "each", "after", "unless"}
# What stands for every flow that a table does not name.
OTHER_FLOWS = "default"
CHECK_SECONDS = 60


def by_flow(value, flow):
    """The value for one flow: a table gives each flow its own, anything else is for all."""
    return value.get(flow, value.get(OTHER_FLOWS)) if isinstance(value, dict) else value


def read_definition(path):
    try:
        import tomllib
    except ImportError as error:
        raise Refused("`flow` needs Python 3.11 or later, which reads TOML; every other command works without it") from error
    file = Path(path).resolve()
    try:
        definition = tomllib.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise Refused(f"the flow definition {path} cannot be read: {error}") from error
    problems = definition_problems(definition)
    if problems:
        raise Refused(f"the flow definition {path} is wrong: " + "; ".join(problems))
    definition["folder"] = file.parent
    definition["steps"] = {step["name"]: step for step in definition["step"]}
    return definition


def is_names(value):
    return isinstance(value, list) and all(is_line(name) for name in value)


def definition_problems(definition):
    """What is wrong with a definition, for every flow in it, so that a mistake
    shows before the work starts rather than in the middle of it."""
    problems = [f"unknown field `{key}`" for key in definition if key not in FLOW_KEYS]
    if not is_extension_name(definition.get("name")):
        problems.append("`name` must be in lowercase, such as photo-sorter")
    if not is_line(definition.get("title")):
        problems.append("`title` must be one line")
    if not isinstance(definition.get("keep", False), bool):
        problems.append("`keep` must be true or false")
    flows = definition.get("flows", [])
    if not is_names(flows) or OTHER_FLOWS in flows:
        problems.append(f"`flows` must list names other than `{OTHER_FLOWS}`")
        flows = []
    facts, lists = definition.get("facts", {}), definition.get("lists", {})
    if not isinstance(facts, dict) or not all(is_line(text) for text in facts.values()):
        problems.append("`facts` must say in one line what each fact is")
        facts = {}
    if not isinstance(lists, dict) or not all(
        is_line(entry) or (isinstance(entry, dict) and is_line(entry.get("text")) and set(entry) <= {"text", "plan"})
        for entry in lists.values()
    ):
        problems.append("`lists` must say what each list holds, in one line or as `{text, plan}`")
        lists = {}
    recorded = definition.get("recorded", [])
    if not is_names(recorded):
        problems.append("`recorded` must list names")
        recorded = []
    known = {*facts, *recorded}
    for name in sorted(known & set(lists)):
        problems.append(f"`{name}` is both a fact and a list")
    steps = definition.get("step")
    if not isinstance(steps, list) or not steps or not all(isinstance(step, dict) and is_line(step.get("name")) for step in steps):
        return [*problems, "`[[step]]` must be there at least once, each with a `name`"]
    names = [step["name"] for step in steps]
    problems += [f"two steps are named `{name}`" for name in sorted({name for name in names if names.count(name) > 1})]

    def each_flow(where, value, right, all_flows=False):
        """Complains unless the value of every flow is right."""
        if isinstance(value, dict):
            problems.extend(f"{where} names the unknown flow `{key}`" for key in value if key not in (*flows, OTHER_FLOWS))
        for flow in flows or [None]:
            found = by_flow(value, flow)
            if found is None and not all_flows:
                continue
            if found is None:
                problems.append(f"{where} says nothing for {flow}")
            else:
                problem = right(found)
                if problem:
                    problems.append(f"{where} {problem}")

    def target(found):
        return None if found in names else f"leads to the unknown step `{found}`"

    def among(allowed, what):
        def right(found):
            if not is_names(found):
                return "must be a list of names"
            unknown = [name for name in found if name not in allowed]
            return f"names the unknown {what} `{unknown[0]}`" if unknown else None

        return right

    def names_list(found):
        return None if is_names(found) else "must be a list of names"

    def line(found):
        return None if is_line(found) else "must be one line"

    each_flow("`start`", definition.get("start", names[0]), target, all_flows=True)
    each_flow("`show`", definition.get("show", []), among(known, "fact"))
    has_checks = is_line(definition.get("checks"))
    if "checks" in definition and not has_checks:
        problems.append("`checks` must be the path of a script beside the definition")
    if "check" in definition:
        each_flow("`check`", definition["check"], names_list)
    if not has_checks and ("check" in definition or any("check" in step for step in steps)):
        problems.append("`check` needs `checks`, the script that runs them")
    for step in steps:
        where = f"step `{step['name']}`:"
        problems += [f"{where} unknown field `{key}`" for key in step if key not in STEP_KEYS]
        if not isinstance(step.get("instruction"), str) or not step["instruction"].strip():
            problems.append(f"{where} `instruction` is missing")
        if not is_line(step.get("stage", "x")):
            problems.append(f"{where} `stage` must be one line")
        if "next" in step:
            each_flow(f"{where} `next`", step["next"], target, all_flows=True)
        exits = step.get("exits", {})
        if not isinstance(exits, dict) or "next" in exits:
            problems.append(f"{where} `exits` must name exits other than `next`")
        else:
            for name, value in exits.items():
                each_flow(f"{where} exit `{name}`", value, target)
        each_flow(f"{where} `needs`", step.get("needs"), among({*known, *lists}, "fact or list"))
        each_flow(f"{where} `closed`", step.get("closed"), among(lists, "list"))
        each_flow(f"{where} `check`", step.get("check"), names_list)
        each_flow(f"{where} `approve`", step.get("approve"), line)
        if ("each" in step) != ("after" in step):
            problems.append(f"{where} `each` and `after` go together")
        elif "each" in step:
            if step["each"] not in lists:
                problems.append(f"{where} `each` names the unknown list `{step['each']}`")
            each_flow(f"{where} `after`", step["after"], target, all_flows=True)
        if "unless" in step and (step["unless"] not in known or "next" not in step):
            problems.append(f"{where} `unless` needs a known fact, and a `next` to go to instead")
    return problems


def flow_state(workspace, definition):
    """The extension of the flow and its state in it, or None before the start."""
    extension = read_extension(workspace, definition["name"]) or {}
    state = extension.get("flow")
    if state is None:
        return extension, None
    known = isinstance(state, dict) and state.get("step") in definition["steps"]
    if not known or state.get("name") not in definition.get("flows", [None]):
        raise Refused(
            f"{extension_file(definition['name'])} does not fit this definition of the flow. "
            "Ask the user: repair the file, or begin anew with `flow <definition> start --replace`"
        )
    return extension, state


def running_flow(workspace, arguments, reopen=False):
    definition = read_definition(arguments.definition)
    progress = running(workspace, arguments)
    extension, state = flow_state(workspace, definition)
    if state is None:
        raise Refused("the flow has not started here; use `flow <definition> start`")
    if "finishedAt" in state and not reopen:
        raise Refused("the flow is finished; only an exit of its last step goes on: " + exits_text(definition, state))
    return definition, progress, extension, state


def flow_step(definition, state):
    return definition["steps"][state["step"]]


def step_exits(definition, state):
    """Where each exit of the current step leads in this flow."""
    step = flow_step(definition, state)
    exits = {name: by_flow(value, state["name"]) for name, value in step.get("exits", {}).items()}
    found = {"next": by_flow(step.get("next"), state["name"]), **exits}
    if "finishedAt" in state:
        found.pop("next")
    return {name: target for name, target in found.items() if target is not None}


def exits_text(definition, state):
    exits = [f"`go {name}` -> {target}" if name != "next" else f"`go` -> {target}" for name, target in step_exits(definition, state).items()]
    if "finishedAt" not in state and "next" not in step_exits(definition, state):
        exits.insert(0, "`go` finishes the flow")
    return "; ".join(exits) or "none"


def reachable_steps(definition, flow):
    """The steps a flow can come to, in the order of the definition."""
    steps, found = definition["steps"], set()
    ahead = [by_flow(definition.get("start", next(iter(steps))), flow)]
    while ahead:
        name = ahead.pop()
        if name in found:
            continue
        found.add(name)
        step = steps[name]
        values = [step.get("next"), step.get("after"), *step.get("exits", {}).values()]
        ahead += [target for target in (by_flow(value, flow) for value in values) if target is not None]
    return [name for name in steps if name in found]


def enter_step(definition, state, name, done=True):
    """Makes a step the current one. The head of a loop takes the next item of
    its list, or leads out when none is left, but stays with its item when the
    way there was not `done`. A step whose fact is known already is passed over.
    An approval belongs to one visit of a step."""
    steps, passed = definition["steps"], set()
    while True:
        if name in passed:
            raise Refused(f"the definition leads from `{name}` back to it without a step to do")
        passed.add(name)
        step = steps[name]
        if step.get("unless") in state["facts"]:
            name = by_flow(step["next"], state["name"])
            continue
        if "each" in step:
            items = state["lists"].get(step["each"], [])
            current = next((item for item in items if item["state"] == "current"), None)
            if current is not None and not done:
                break
            if current is not None:
                current["state"] = "done"
            item = next((item for item in items if item["state"] == "open"), None)
            if item is None:
                name = by_flow(step["after"], state["name"])
                continue
            item["state"] = "current"
        break
    state["step"] = name
    state.pop("approval", None)
    # Gone back to before the loop: its item is not done, and is taken anew.
    order = list(steps)
    for step in steps.values():
        if "each" in step and order.index(step["name"]) > order.index(name):
            for item in state["lists"].get(step["each"], []):
                if item["state"] == "current":
                    item["state"] = "open"


def missing(definition, state):
    """What the current step needs and the state does not hold yet, but for the checks and the approval."""
    step, found = flow_step(definition, state), []
    for name in by_flow(step.get("needs"), state["name"]) or []:
        if name in definition.get("lists", {}):
            if not any(item["state"] != "dropped" for item in state["lists"].get(name, [])):
                found.append(f"`add {name}`: {list_text(definition, name)}")
        elif name not in state["facts"]:
            found.append(f"`set {name}`: {definition.get('facts', {}).get(name, 'recorded by a check')}")
    for name in by_flow(step.get("closed"), state["name"]) or []:
        for number, item in enumerate(state["lists"].get(name, []), 1):
            if item["state"] == "open":
                found.append(f"`close {name} {number}`: {item['text']}")
    return found


def awaited_approval(definition, state):
    wanted = by_flow(flow_step(definition, state).get("approve"), state["name"])
    return wanted if "approval" not in state else None


def list_text(definition, name):
    entry = definition["lists"][name]
    return entry["text"] if isinstance(entry, dict) else entry


def run_checks(workspace, definition, state, names):
    """Runs the owner's script once for each check. It gets the state as JSON
    and fails with the reason, or passes and may print facts to record."""
    facts = {}
    script = definition["folder"] / definition.get("checks", "")
    for name in names or []:
        request = {**state, "facts": {**state["facts"], **facts}}
        try:
            done = subprocess.run(
                [sys.executable, str(script), name],
                cwd=workspace, input=json.dumps(request), capture_output=True, encoding="utf-8", timeout=CHECK_SECONDS,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Refused(f"the check `{name}` cannot run: {error}") from error
        if done.returncode != 0:
            raise Refused(f"the check `{name}` failed: " + (done.stderr or done.stdout).strip())
        if not done.stdout.strip():
            continue
        try:
            answer = json.loads(done.stdout)
        except ValueError:
            answer = None
        known = {*definition.get("facts", {}), *definition.get("recorded", [])}
        if not isinstance(answer, dict) or not all(key in known and is_line(value) for key, value in answer.items()):
            raise Refused(f"the check `{name}` may print only a JSON object of known facts, each one line")
        facts.update(answer)
    return facts


def flow_items(definition, state):
    """What a person sees of the flow, for any reader of the standard."""
    steps = definition["steps"]
    reachable, order = reachable_steps(definition, state["name"]), list(steps)
    here, stages = order.index(state["step"]), {}
    ended = "finishedAt" in state or "givenUpAt" in state
    for name in reachable:
        stages.setdefault(steps[name].get("stage", name), []).append(order.index(name))
    line = []
    for stage, places in stages.items():
        if "finishedAt" in state or max(places) < here:
            line.append({"name": stage, "state": "done"})
        else:
            line.append({"name": stage, "state": "current" if here in places and not ended else "next"})
    items = [{"kind": "flow", "label": state["name"] or "Flow", "steps": line}]
    for name in dict.fromkeys(steps[step]["each"] for step in reachable if "each" in steps[step]):
        counted = [item for item in state["lists"].get(name, []) if item["state"] != "dropped"]
        if counted:
            entry = {"kind": "progress", "label": name.capitalize(), "total": len(counted)}
            entry["done"] = sum(item["state"] == "done" for item in counted)
            current = next((item["text"] for item in counted if item["state"] == "current"), None)
            items.append({**entry, "text": current} if current else entry)
    for name in by_flow(definition.get("show"), state["name"]) or []:
        for value in fact_lines(state["facts"].get(name)):
            items.append({"label": name.replace("-", " ").capitalize(), "text": value})
    return items


def fact_lines(value):
    return [] if value is None else [value] if isinstance(value, str) else value


def flow_text(definition, state, whole=True):
    """What the agent reads: the instruction of the current step alone, what is
    missing, and where it can go. `whole` is for a step it has just come to."""
    name = f"{definition['title']}{', ' + state['name'] if state['name'] else ''}"
    if "finishedAt" in state:
        return f"{name}: finished. Exits: {exits_text(definition, state)}"
    lines = [f"{name}: step {state['step']}"]
    for step in definition["steps"].values():
        for number, item in enumerate(state["lists"].get(step.get("each"), []), 1):
            if item["state"] == "current":
                lines.append(f"Now, of {step['each']}: {number}. {item['text']}")
    left = missing(definition, state)
    wanted = awaited_approval(definition, state)
    if wanted:
        left.append(f"`approve`: the user approves {wanted}")
    lines += [f"Missing: {text}" for text in left]
    checks = by_flow(flow_step(definition, state).get("check"), state["name"])
    if checks:
        lines.append("Checked by `go`: " + ", ".join(checks))
    lines.append(f"Exits: {exits_text(definition, state)}")
    if whole:
        lines += ["", flow_step(definition, state)["instruction"].strip()]
    return "\n".join(lines)


def flow_record(state):
    """Everything the state holds, for an agent that takes the work up again."""
    lines = []
    for name, value in state["facts"].items():
        lines.append(f"{name}: " + " | ".join(fact_lines(value)))
    for name, items in state["lists"].items():
        lines.append(f"{name}:")
        for number, item in enumerate(items, 1):
            lines.append(f"  {number}. [{item['state']}] {item['text']}" + (f" -> {item['note']}" if "note" in item else ""))
    return "\n".join(lines)


def log_flow(state, arguments, event, text):
    state["log"].append({"at": now_text(), "agent": arguments.agent, "step": state["step"], "event": event, "text": text})


def write_flow(workspace, definition, progress, extension, state, resumed=False):
    # Whoever goes on with a flow that was given up takes it up again.
    state.pop("givenUpAt", None)
    name = definition["name"]
    extension = {**extension, "title": definition["title"], "items": flow_items(definition, state), "flow": state}
    if definition.get("keep", False):
        extension["keep"] = True
    problems = extension_problems(name, extension)
    if problems:
        raise Refused(f"the extension {name} " + "; ".join(problems))
    if resumed and progress["state"] == "waiting":
        progress["state"] = "working"
        progress.pop("waitingFor", None)
        if current_step(progress) is not None:
            progress["stepSince"] = now_text()
    if name not in progress.get("extensions", []):
        progress["extensions"] = [*progress.get("extensions", []), name]
    refuse_problems({**progress, "updatedAt": now_text()})
    if not extension.get("keep", False):
        # A kept one may be committed, which is for its owner to decide.
        exclude_from_git(workspace, extension_file(name))
    # Before the progress file, so that a reader finds what its list names.
    write_text(inside(workspace, extension_file(name)), json.dumps(extension, ensure_ascii=False, indent=2) + "\n")
    write_progress(workspace, progress)


def flow_show(workspace, arguments):
    definition = read_definition(arguments.definition)
    _, state = flow_state(workspace, definition)
    if state is None:
        flows = definition.get("flows", [])
        print("The definition is fine, and the flow has not started here." + (f" Its flows: {', '.join(flows)}." if flows else ""))
        return
    print(flow_text(definition, state))
    record = flow_record(state)
    if record:
        print(f"\n{record}")


def flow_start(workspace, arguments):
    definition = read_definition(arguments.definition)
    progress = running(workspace, arguments)
    flows = definition.get("flows", [])
    if flows and arguments.flow not in flows:
        raise Refused(f"say which flow with --flow: {', '.join(flows)}")
    if not flows and arguments.flow is not None:
        raise Refused("this definition has one flow; leave --flow out")
    if not arguments.replace:
        extension, old = flow_state(workspace, definition)
        if old is not None and "finishedAt" not in old and "givenUpAt" not in old:
            raise Refused("an unfinished flow is here; go on with it, or ask the user before `start --replace`")
    else:
        extension = read_extension(workspace, definition["name"]) or {}
    state = {"name": arguments.flow, "step": "", "facts": {}, "lists": {}, "log": []}
    state["facts"].update(run_checks(workspace, definition, state, by_flow(definition.get("check"), arguments.flow)))
    enter_step(definition, state, by_flow(definition.get("start", next(iter(definition["steps"]))), arguments.flow))
    log_flow(state, arguments, "start", arguments.flow or definition["title"])
    write_flow(workspace, definition, progress, extension, state)
    print(flow_text(definition, state))


def flow_go(workspace, arguments):
    definition, progress, extension, state = running_flow(workspace, arguments, reopen=True)
    step, left = flow_step(definition, state), state["step"]
    exits = step_exits(definition, state)
    if arguments.exit != "next" and arguments.exit not in exits or "finishedAt" in state and arguments.exit == "next":
        raise Refused(f"`{left}` has no exit `{arguments.exit}` here; exits: {exits_text(definition, state)}")
    if arguments.exit == "next":
        unmet = missing(definition, state)
        if unmet:
            raise Refused(f"`{left}` is not done; missing: " + "; ".join(unmet))
        facts = run_checks(workspace, definition, state, by_flow(step.get("check"), state["name"]))
        wanted = awaited_approval(definition, state)
        if wanted:
            raise Refused(f"`{left}` waits for the user to approve {wanted}; record it with `approve`")
        state["facts"].update(facts)
    log_flow(state, arguments, "go", exits.get(arguments.exit, "finished"))
    if arguments.exit in exits:
        state.pop("finishedAt", None)
        enter_step(definition, state, exits[arguments.exit], done=arguments.exit == "next")
    else:
        state["finishedAt"] = now_text()
        state.pop("approval", None)
    write_flow(workspace, definition, progress, extension, state, resumed=True)
    print(flow_text(definition, state))


def flow_approve(workspace, arguments):
    definition, progress, extension, state = running_flow(workspace, arguments)
    if not is_line(" ".join(arguments.words.split())):
        raise Refused("give the words of the user that approve it")
    wanted = by_flow(flow_step(definition, state).get("approve"), state["name"])
    if wanted is None:
        raise Refused(f"`{state['step']}` waits for no approval; use `go`")
    unmet = missing(definition, state)
    if unmet:
        raise Refused(f"the user cannot approve {wanted} yet; missing: " + "; ".join(unmet))
    run_checks(workspace, definition, state, by_flow(flow_step(definition, state).get("check"), state["name"]))
    state["approval"] = arguments.words
    log_flow(state, arguments, "approve", arguments.words)
    write_flow(workspace, definition, progress, extension, state, resumed=True)
    print(flow_text(definition, state, whole=False))


def drop_approval(definition, state, name):
    """The user approved what the step needs; once that changes, they have not."""
    if name in (by_flow(flow_step(definition, state).get("needs"), state["name"]) or []) and state.pop("approval", None):
        print(f"The approval is dropped: `{name}` changed.")


def flow_set(workspace, arguments):
    definition, progress, extension, state = running_flow(workspace, arguments)
    if arguments.fact not in definition.get("facts", {}):
        raise Refused(f"there is no fact `{arguments.fact}` to set; facts: {', '.join(definition.get('facts', {})) or 'none'}")
    if not all(is_line(text) for text in arguments.text):
        raise Refused("each text must be one line; give several for several lines")
    state["facts"][arguments.fact] = arguments.text[0] if len(arguments.text) == 1 else arguments.text
    drop_approval(definition, state, arguments.fact)
    write_flow(workspace, definition, progress, extension, state)
    print(flow_text(definition, state, whole=False))


def flow_list(definition, state, name):
    if name not in definition.get("lists", {}):
        raise Refused(f"there is no list `{name}`; lists: {', '.join(definition.get('lists', {})) or 'none'}")
    return state["lists"].setdefault(name, [])


def in_plan(definition, name):
    entry = definition["lists"][name]
    return isinstance(entry, dict) and entry.get("plan") is True


def flow_add(workspace, arguments):
    definition, progress, extension, state = running_flow(workspace, arguments)
    items = flow_list(definition, state, arguments.list)
    if not all(is_line(text) for text in arguments.text):
        raise Refused("each text must be one line")
    place = len(items) + 1 if arguments.at is None else arguments.at
    if not 1 <= place <= len(items) + 1 or any(item["state"] != "open" for item in items[place - 1 :]):
        raise Refused("--at must be a place after everything that is not open")
    items[place - 1 : place - 1] = [{"text": text, "state": "open", "at": now_text()} for text in arguments.text]
    if in_plan(definition, arguments.list):
        left = [part["name"] for part in progress.get("plan", []) if part["state"] != "done"]
        set_plan(progress, [*left, *arguments.text])
    drop_approval(definition, state, arguments.list)
    write_flow(workspace, definition, progress, extension, state)
    print(flow_text(definition, state, whole=False))


def settle_item(workspace, arguments, result):
    definition, progress, extension, state = running_flow(workspace, arguments)
    items = flow_list(definition, state, arguments.list)
    if not 1 <= arguments.number <= len(items):
        raise Refused(f"`{arguments.list}` has {len(items)} entries")
    if not is_line(arguments.note):
        raise Refused("the note must be one line")
    item = items[arguments.number - 1]
    if item["state"] != "open":
        raise Refused(f"{arguments.number} is {item['state']}, not open")
    if result == "done" and any(step.get("each") == arguments.list for step in definition["steps"].values()):
        raise Refused(f"the flow itself closes the {arguments.list} it goes through")
    item.update(state=result, note=arguments.note, settledAt=now_text())
    if result == "dropped":
        drop_approval(definition, state, arguments.list)
        left = [part["name"] for part in progress.get("plan", []) if part["state"] != "done"]
        if in_plan(definition, arguments.list) and item["text"] in left:
            left.remove(item["text"])
            set_plan(progress, left)
    write_flow(workspace, definition, progress, extension, state)
    print(flow_text(definition, state, whole=False))


def flow_close(workspace, arguments):
    settle_item(workspace, arguments, "done")


def flow_drop(workspace, arguments):
    settle_item(workspace, arguments, "dropped")


def flow_switch(workspace, arguments):
    """Another flow of the definition collects other approvals, so it begins at
    its start; what the user said and what was found stays."""
    definition, progress, extension, state = running_flow(workspace, arguments)
    if arguments.flow not in definition.get("flows", []) or arguments.flow == state["name"]:
        others = [name for name in definition.get("flows", []) if name != state["name"]]
        raise Refused(f"name another flow: {', '.join(others) or 'there is none'}")
    for step in definition["steps"].values():
        if any(item["state"] in ("current", "done") for item in state["lists"].get(step.get("each"), [])):
            raise Refused(f"the work on {step['each']} has begun; finish or give up this flow first")
    log_flow(state, arguments, "switch", f"{state['name']} -> {arguments.flow}")
    state["name"] = arguments.flow
    enter_step(definition, state, by_flow(definition.get("start", next(iter(definition["steps"]))), arguments.flow))
    write_flow(workspace, definition, progress, extension, state)
    print(flow_text(definition, state))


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
    except Refused:
        progress = None
    if progress is not None and progress["state"] != "finished":
        raise Refused("the work here is not finished; run `finish` first, or ask the user")
    remove_section(workspace)
    remove_extensions(workspace)
    remove_screenshots(workspace)
    inside(workspace, PROGRESS).unlink(missing_ok=True)
    for file in VIEWER:
        inside(workspace, file).unlink(missing_ok=True)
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
    if arguments.record is not None:
        shown = record_folder(workspace, arguments.record)
    command = [sys.executable, str(script), str(shown), "--interval", str(arguments.interval)]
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
    command = add(flow_show, "go through a flow that a TOML file defines; alone, show the current step")
    command.add_argument("definition", help="the TOML file of the flow")
    actions = command.add_subparsers(dest="action", metavar="ACTION")
    # Without a default, which would take the place of a value given before the action.
    writes = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    writes.add_argument("--workspace", metavar="FOLDER", help="the folder the work is in")

    def act(run, text):
        action = actions.add_parser(run.__name__.removeprefix("flow_"), help=text, parents=[writes, name])
        action.set_defaults(run=run)
        return action

    action = act(flow_start, "begin the flow in the work that runs")
    action.add_argument("--flow", metavar="NAME", help="which flow of the definition")
    action.add_argument("--replace", action="store_true", help="take the place of an unfinished flow, once the user agrees")
    action = act(flow_go, "leave the step: by `next` once it is done, or by another exit")
    action.add_argument("exit", nargs="?", default="next")
    action = act(flow_approve, "record that the user approved what the step asks for")
    action.add_argument("words", help="the user's own words")
    action = act(flow_set, "write a fact, in one or more lines")
    action.add_argument("fact")
    action.add_argument("text", nargs="+")
    action = act(flow_add, "add entries to a list")
    action.add_argument("list")
    action.add_argument("text", nargs="+")
    action.add_argument("--at", type=int, metavar="NUMBER", help="the place in the list, when not the end")
    for run, text in ((flow_close, "settle an entry, such as a question with its answer"), (flow_drop, "drop an entry that is not needed")):
        action = act(run, text)
        action.add_argument("list")
        action.add_argument("number", type=int)
        action.add_argument("note", help="the answer, or why it is dropped")
    action = act(flow_switch, "change to another flow of the definition, from its start")
    action.add_argument("flow", metavar="NAME")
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


def main(arguments):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    given = parse(arguments)
    given.handover = None
    try:
        # Without the recorded name, which another agent would only copy.
        if "agent" in given and not is_line(given.agent):
            raise Refused(f"say who you are: add --agent \"<your tool's name>\" to `{given.command}{' ' + given.action if getattr(given, 'action', None) else ''}`")
        given.run(find_workspace(given.workspace), given)
    except (Refused, OSError) as problem:
        print(f"transparent-agent: {problem}", file=sys.stderr)
        return 1
    if given.handover:
        print(given.handover)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
