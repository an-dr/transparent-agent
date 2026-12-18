#!/usr/bin/env python3
"""Shows what an AI agent reports about its work in a folder, as it changes.

A small reader of the Transparent Agent standard: it follows "What a reader
does" in SPECIFICATION.md and never writes. Needs Python 3.9 or later.
"""

import argparse
import json
import os
import re
import shutil
import sys
import textwrap
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

FORMAT = 1
STALE_AFTER = timedelta(minutes=30)
FOLDER = ".transparent-agent"
NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
MARKS = {"done": "\u2713", "current": "\u25b8", "next": "\u00b7"}
# Of a long plan, the parts finished last are enough to see where the work is.
DONE_SHOWN = 3
BROKEN = (ValueError, KeyError, TypeError, AttributeError)


def plain(value):
    """An agent wrote this text: a control character must not reach the terminal."""
    return "".join(char if char.isprintable() else " " for char in str(value))


def age(updated_at):
    # Python before 3.11 knows neither `Z` nor every length of fraction.
    written = datetime.strptime(updated_at[:19], "%Y-%m-%dT%H:%M:%S")
    return datetime.now(timezone.utc) - written.replace(tzinfo=timezone.utc)


def wrapped(text, width, first="  ", rest=None):
    """The text in lines that fit, each indented like the first."""
    rest = " " * len(first) if rest is None else rest
    # A name such as feat/new-thing stays whole, so that it can be copied.
    return textwrap.wrap(
        plain(text), width, initial_indent=first, subsequent_indent=rest, break_on_hyphens=False
    ) or [first]


def heading(text):
    return ["", plain(text).upper()]


def rows(pairs, width):
    """Texts beside their labels; a label that repeats is shown once."""
    column = max(len(plain(label)) for label, _ in pairs) + 4
    lines, before = [], None
    for label, text in pairs:
        shown = "" if label == before else plain(label)
        lines += wrapped(text, width, f"  {shown}".ljust(column), " " * column)
        before = label
    return lines


def plan_lines(plan, width):
    done = [part for part in plan if part["state"] == "done"]
    place = next((number for number, part in enumerate(plan, 1) if part["state"] == "current"), None)
    lines = heading(f"Plan  {place or len(done)}/{len(plan)}")
    hidden = len(done) - DONE_SHOWN
    if hidden > 1:
        lines.append(f"  {MARKS['done']} {hidden} earlier parts")
        plan = [part for part in plan if part not in done[:hidden]]
    for part in plan:
        status = f" [{plain(part['status'])}]" if part.get("status") and part["state"] != "done" else ""
        lines += wrapped(f"{part['name']}{status}", width, f"  {MARKS[part['state']]} ")
    return lines


def extension_lines(name, text, width):
    """Its title and items. One that cannot be read does not affect the rest."""
    if text is None:
        return heading(name) + ["  Listed, but its file is missing."]
    try:
        extension = json.loads(text)
        lines = heading(extension["title"])
        pairs = []
        for item in extension.get("items", []):
            if isinstance(item, dict):
                pairs.append((item["label"], item["text"]))
            else:
                lines += wrapped(item, width, "  - ")
        return lines + (rows(pairs, width) if pairs else [])
    except BROKEN as error:
        return heading(name) + wrapped(f"Cannot be read: {error!r}", width)


def describe(text, read_extension=lambda name: None, width=80):
    """The progress in lines for a person; `None` means there is no progress file.
    Headings are the lines that are not indented."""
    if text is None:
        return ["No work is running."]
    try:
        progress = json.loads(text)
        if progress["format"] != FORMAT:
            return [f"The progress cannot be read: it has format {plain(progress['format'])}, not {FORMAT}."]
        state = progress["state"]
        waiting = {"working": False, "waiting": True, "finished": False}[state]
        lines = wrapped(f"{progress.get('agent', 'An agent')}: {progress['task']}", width, "", "  ")
        if state == "finished":
            lines += wrapped(f"Finished at {progress.get('finishedAt', progress['updatedAt'])}", width)
        if "step" in progress:
            lines += rows([("Now", progress["step"])], width)
        if "doneWhen" in progress:
            conditions = progress["doneWhen"]
            lines += heading("Done when")
            for condition in [conditions] if isinstance(conditions, str) else conditions:
                lines += wrapped(condition, width, "  - ")
        if waiting:
            lines += heading("Waiting for you")
            for question in progress["waitingFor"]:
                lines += wrapped(question, width)
        if progress.get("plan"):
            lines += plan_lines(progress["plan"], width)
        if progress.get("decisions"):
            lines += heading("Decided")
            for decision in progress["decisions"]:
                if isinstance(decision, dict):
                    made = " by ".join(plain(decision[key]) for key in ("at", "agent") if key in decision)
                    decision = f"{decision['text']} ({made})" if made else decision["text"]
                lines += wrapped(decision, width, "  - ")
        for name in progress.get("extensions", []):
            # It becomes part of a path, so it must be a name and nothing else.
            if NAME.fullmatch(name):
                lines += extension_lines(name, read_extension(name), width)
        silent = age(progress["updatedAt"])
    except BROKEN as error:
        return [f"The progress cannot be read: {plain(repr(error))}"]
    # Waiting work is never stale: a person may answer the next day.
    if state == "working" and silent > STALE_AFTER:
        minutes = int(silent.total_seconds() // 60)
        lines += ["", f"  Silent for {minutes} minutes; the agent may have stopped."]
    return lines


def read(path):
    try:
        return path.read_bytes().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return None


def styled(lines):
    """Headings in bold on a terminal, and what waits for the person in yellow."""
    if not sys.stdout.isatty() or "NO_COLOR" in os.environ:
        return lines
    codes = {"WAITING FOR YOU": "1;33"}
    return [
        f"\x1b[{codes.get(line, '1')}m{line}\x1b[0m" if line and line[0] != " " else line
        for line in lines
    ]


def watch(folder, interval):
    files = folder / FOLDER
    print(f"Watching {files / 'progress.json'}. Stop with Ctrl+C.", flush=True)
    shown = None
    while True:
        width = max(40, min(shutil.get_terminal_size().columns - 1, 100))
        try:
            lines = describe(
                read(files / "progress.json"), lambda name: read(files / f"progress.{name}.json"), width
            )
        except OSError:
            # Windows refuses to open a file in the moment it is replaced.
            time.sleep(interval)
            continue
        # The age of silent work grows; that alone is no news.
        news = [line for line in lines if not line.startswith("  Silent")], len(lines)
        if news != shown:
            shown = news
            rule = f"{datetime.now():%H:%M:%S} ".ljust(width, "\u2500")
            print("", rule, *styled(lines), sep="\n", flush=True)
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description="Show an AI agent's progress in a folder.")
    parser.add_argument("folder", nargs="?", default=".", type=Path, help="default: this folder")
    parser.add_argument("--interval", type=float, default=1, help="seconds between looks")
    given = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if os.name == "nt":
        # An empty command makes an older Windows console obey colour codes.
        os.system("")
    if not given.folder.is_dir():
        parser.error(f"{given.folder} is not a folder")
    try:
        watch(given.folder.resolve(), given.interval)
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
