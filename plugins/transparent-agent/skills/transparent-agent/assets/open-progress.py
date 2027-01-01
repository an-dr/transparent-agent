#!/usr/bin/env python3
"""Live terminal UI for .transparent-agent/progress.json beside this script.

Run `python .transparent-agent/open-progress.py` (or double-click
`.transparent-agent/open-progress.cmd` on Windows). It only reads, updates
automatically as the progress file changes, and needs Python 3.9+ with no
third-party packages.
"""

import argparse
import json
import os
import re
import shutil
import sys
import textwrap
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

# What this viewer reads.
FORMATS = (1, 2)
STALE_AFTER = timedelta(minutes=30)
SAME_STEP_AFTER = timedelta(minutes=15)
NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
RECORD = re.compile(r"\d{4}-\d\d-\d\dT\d\d-\d\d-\d\dZ(-\d+)?")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
BROKEN = (ValueError, KeyError, TypeError, AttributeError)
# A path that leaves the workspace, which a reader ignores.
OUTSIDE = re.compile(r"^/|^[A-Za-z]:|\\|(^|/)\.\.(/|$)")


class Palette:
    """ANSI styling that degrades cleanly when color is disabled."""

    def __init__(self, enabled):
        self.enabled = enabled

    def wrap(self, code, text):
        return f"\x1b[{code}m{text}\x1b[0m" if self.enabled else text

    def bold(self, text):
        return self.wrap("1", text)

    def dim(self, text):
        return self.wrap("2", text)

    def cyan(self, text):
        return self.wrap("1;36", text)

    def blue(self, text):
        return self.wrap("1;34", text)

    def green(self, text):
        return self.wrap("32", text)

    def yellow(self, text):
        return self.wrap("1;33", text)

    def red(self, text):
        return self.wrap("1;31", text)

    def border(self, text):
        return self.wrap("2;37", text)


def plain(value):
    """Strip control characters from agent-written text."""
    return "".join(ch if ch.isprintable() else " " for ch in str(value))


def char_width(char):
    """The columns a character takes in a terminal."""
    if unicodedata.combining(char) or unicodedata.category(char) == "Cf":
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def visible_len(text):
    return sum(map(char_width, ANSI.sub("", text)))


def clip(text, width):
    """The line cut to the columns it may take, its styling kept whole."""
    if visible_len(text) <= width:
        return text
    out, used, place = [], 0, 0
    while place < len(text):
        style = ANSI.match(text, place)
        if style:
            out.append(style.group())
            place = style.end()
            continue
        used += char_width(text[place])
        if used > width - 1:
            break
        out.append(text[place])
        place += 1
    return "".join(out) + "…" + ("\x1b[0m" if "\x1b" in text else "")


def pad_right(text, width):
    gap = width - visible_len(text)
    return text + (" " * gap if gap > 0 else "")


def wrap_plain(text, width, first="", rest=None):
    rest = first if rest is None else rest
    width = max(12, width)
    lines = textwrap.wrap(
        plain(text),
        width,
        initial_indent=first,
        subsequent_indent=rest,
        break_on_hyphens=False,
    )
    return lines or [first]


def parse_utc(text):
    return datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)


def format_age(text, now):
    try:
        seconds = max(0, int((now - parse_utc(text)).total_seconds()))
    except (ValueError, TypeError):
        return ""
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 48:
        return f"{hours}h ago"
    return f"{hours // 24}d ago"


def format_local(text):
    try:
        return parse_utc(text).astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return plain(text)


def box(title, body_lines, width, pal, accent=None, right_label=""):
    """Draws a rounded-corner card of exact outer width `width`."""
    inner = max(20, width - 4)
    color = accent or pal.border
    right_head = f" {plain(right_label)} " if right_label else ""
    left_head = clip(f" {plain(title)} ", max(4, width - 5 - visible_len(right_head))) if title else ""
    fill = max(1, width - 2 - visible_len(left_head) - visible_len(right_head) - 2)
    top = (
        color("╭─")
        + (pal.bold(left_head) if left_head else "")
        + color("─" * fill)
        + (pal.dim(right_head) if right_head else "")
        + color("─╮")
    )
    out = [top]
    for line in body_lines:
        out.append(color("│ ") + pad_right(clip(line, inner), inner) + color(" │"))
    out.append(color("╰" + "─" * (width - 2) + "╯"))
    return out


def progress_bar(done, total, bar_width, pal):
    if total <= 0:
        return ""
    clamped = max(0, min(done, total))
    filled = round((clamped / total) * bar_width)
    empty = max(0, bar_width - filled)
    pct = int((clamped / total) * 100)
    bar = pal.cyan("━" * filled) + pal.dim("─" * empty)
    return f"{bar}  {pal.bold(f'{done}/{total}')} {pal.dim(f'({pct}%)')}"


def render_plan(progress, inner, pal, max_steps=14):
    plan = progress.get("plan") or []
    if not plan:
        return []
    done_count = sum(1 for part in plan if part.get("state") == "done")
    current_idx = next((i for i, part in enumerate(plan) if part.get("state") == "current"), None)

    bar_w = max(10, min(36, inner - 18))
    lines = [progress_bar(done_count, len(plan), bar_w, pal), ""]

    # Keep a window around the current step when the plan is very long.
    start = 0
    end = len(plan)
    if len(plan) > max_steps:
        anchor = current_idx if current_idx is not None else max(0, len(plan) - 1)
        half = max_steps // 2
        start = max(0, min(anchor - half, len(plan) - max_steps))
        end = min(len(plan), start + max_steps)

    if start > 0:
        lines.append(pal.dim(f"  ✓ {start} earlier step{'s' if start != 1 else ''}"))

    num_w = len(str(len(plan)))
    for idx in range(start, end):
        part = plan[idx]
        state = part.get("state", "next")
        name = plain(part.get("name", ""))
        status = plain(part["status"]) if part.get("status") and state != "done" else ""
        badge = f" [{status}]" if status else ""
        num = str(idx + 1).rjust(num_w)

        if state == "done":
            prefix_plain = f"  ✓ {num}. "
            prefix_styled = f"  {pal.green('✓')} {pal.dim(num + '.')} "
            wrapped = wrap_plain(name, inner - len(prefix_plain))
            for j, segment in enumerate(wrapped):
                lead = prefix_styled if j == 0 else " " * len(prefix_plain)
                lines.append(lead + pal.dim(segment))
        elif state == "current":
            prefix_plain = f"  ▸ {num}. "
            prefix_styled = f"  {pal.cyan('▸')} {pal.cyan(num + '.')} "
            avail = max(12, inner - len(prefix_plain) - len(badge))
            wrapped = wrap_plain(name, avail)
            for j, segment in enumerate(wrapped):
                lead = prefix_styled if j == 0 else " " * len(prefix_plain)
                tail = f" {pal.cyan(f'[{status}]')}" if j == 0 and status else ""
                lines.append(lead + pal.bold(segment) + tail)
            if progress.get("step"):
                step_prefix = " " * len(prefix_plain) + "Now: "
                for j, seg in enumerate(wrap_plain(progress["step"], inner - len(step_prefix))):
                    lead = (" " * len(prefix_plain) + pal.dim("Now: ")) if j == 0 else " " * len(step_prefix)
                    lines.append(lead + seg)
        else:
            prefix_plain = f"  · {num}. "
            prefix_styled = f"  {pal.dim('·')} {pal.dim(num + '.')} "
            avail = max(12, inner - len(prefix_plain) - len(badge))
            wrapped = wrap_plain(name, avail)
            for j, segment in enumerate(wrapped):
                lead = prefix_styled if j == 0 else " " * len(prefix_plain)
                tail = f" {pal.dim(f'[{status}]')}" if j == 0 and status else ""
                lines.append(lead + segment + tail)

        for shot in part.get("screenshots") or []:
            if OUTSIDE.search(str(shot)):
                continue
            lead = " " * len(prefix_plain)
            lines += [pal.dim(seg) for seg in wrap_plain(f"Screenshot: {plain(shot)}", inner, lead)]

    remaining = len(plan) - end
    if remaining > 0:
        lines.append(pal.dim(f"  · {remaining} more step{'s' if remaining != 1 else ''}"))
    return lines


def render_extension(ext, inner, pal):
    lines = []
    pairs = []

    def flush_pairs():
        if not pairs:
            return
        col = min(22, max(len(label) for label, _ in pairs) + 2)
        prev = None
        for label, text in pairs:
            shown = "" if label == prev else label
            first_indent = pal.dim(shown.ljust(col)) if shown else " " * col
            wrapped = wrap_plain(text, max(12, inner - col))
            for j, seg in enumerate(wrapped):
                lines.append((first_indent if j == 0 else " " * col) + seg)
            prev = label
        pairs.clear()

    for item in ext.get("items", []):
        if isinstance(item, dict) and item.get("kind") == "flow":
            flush_pairs()
            if lines:
                lines.append("")
            if item.get("label"):
                for seg in wrap_plain(item["label"], inner):
                    lines.append(pal.dim(seg))
            for step in item.get("steps", []):
                state = step.get("state", "next")
                name = plain(step.get("name", ""))
                status = plain(step["status"]) if step.get("status") and state != "done" else ""
                badge = f" [{status}]" if status else ""
                prefix_plain = "  ▸ "
                avail = max(12, inner - len(prefix_plain) - len(badge))
                wrapped = wrap_plain(name, avail)
                for j, seg in enumerate(wrapped):
                    if state == "done":
                        lead = f"  {pal.green('✓')} " if j == 0 else " " * len(prefix_plain)
                        lines.append(lead + pal.dim(seg))
                    elif state == "current":
                        lead = f"  {pal.cyan('▸')} " if j == 0 else " " * len(prefix_plain)
                        tail = f" {pal.cyan(f'[{status}]')}" if j == 0 and status else ""
                        lines.append(lead + pal.bold(seg) + tail)
                    else:
                        lead = f"  {pal.dim('·')} " if j == 0 else " " * len(prefix_plain)
                        tail = f" {pal.dim(f'[{status}]')}" if j == 0 and status else ""
                        lines.append(lead + seg + tail)
        elif isinstance(item, dict) and item.get("kind") == "progress":
            flush_pairs()
            if lines:
                lines.append("")
            if item.get("label"):
                for seg in wrap_plain(item["label"], inner):
                    lines.append(pal.dim(seg))
            done_val = item.get("done", 0)
            total_val = item.get("total", 0)
            bar_w = max(8, min(28, inner - len(f"  {done_val}/{total_val} (100%)") - 2))
            lines.append(f"  {progress_bar(done_val, total_val, bar_w, pal)}")
            if item.get("text"):
                for seg in wrap_plain(item["text"], inner - 2, "  ", "  "):
                    lines.append(pal.dim(seg))
        elif isinstance(item, dict):
            pairs.append((plain(item.get("label", "")), plain(item.get("text", ""))))
        else:
            flush_pairs()
            for seg in wrap_plain(item, inner - 2, "• ", "  "):
                lines.append(seg)
    flush_pairs()
    return lines


def list_records(folder):
    """Earlier work record names under history/, newest first."""
    try:
        found = [
            path.name
            for path in (folder / "history").iterdir()
            if RECORD.fullmatch(path.name) and (path / "progress.json").is_file()
        ]
    except OSError:
        return []
    return sorted(found, key=lambda name: (name[:20], int(name[21:] or 1)), reverse=True)


def count_records(folder):
    """How many pieces of earlier work are kept beside this one."""
    return len(list_records(folder))


def summarize_entry(folder, record=None):
    """One-line summary `(state_tag, task)` for live progress or a history record."""
    target = folder if record is None else folder / "history" / record
    try:
        data = json.loads((target / "progress.json").read_bytes().decode("utf-8", errors="replace"))
        if not isinstance(data, dict) or data.get("format") not in FORMATS:
            return ("ERROR", "unreadable progress.json")
        task = plain(data.get("task", ""))
        state = plain(data.get("state", ""))
        if record is not None and state != "finished":
            return ("STOPPED", task)
        return (state.upper() or "?", task)
    except FileNotFoundError:
        return ("EMPTY", "No active work")
    except (OSError, *BROKEN):
        return ("ERROR", "cannot read progress.json")


def render_history(folder, width, pal, selected=0, active_record=None):
    """Renders the interactive history picker box."""
    width = max(48, min(width, 104))
    inner = width - 4
    records = list_records(folder)
    entries = [None, *records]
    selected = max(0, min(selected, len(entries) - 1))
    rows = []
    for idx, rec in enumerate(entries):
        tag, task = summarize_entry(folder, rec)
        label = "Live (current)" if rec is None else rec
        marker = "▸ " if idx == selected else "  "
        open_tag = " *" if rec == active_record else ""
        head = f"{marker}{label}{open_tag}  [{tag}]"
        avail = max(12, inner - len(head) - 2)
        summary = task if len(task) <= avail else task[: avail - 1] + "…"
        line = f"{head}  {summary}" if summary else head
        if len(line) > inner:
            line = line[: inner - 1] + "…"
        if idx == selected:
            rows.append(pal.bold(pal.cyan(line)))
        elif rec == active_record:
            rows.append(pal.bold(line))
        else:
            rows.append(line)
    if not records:
        rows.append("")
        rows.append(pal.dim("No earlier work in .transparent-agent/history yet."))
    return box("History  (Enter to open · Esc to close)", rows, width, pal, accent=pal.cyan), {"1": 0}


def render(folder, width, height, pal, now=None, full_plan=True, record=None):
    """Renders the full TUI frame as `(lines, anchors)` where `anchors` maps
    section keys ('1'..'5', 'current') to 0-based line indices."""
    now = now or datetime.now(timezone.utc)
    width = max(48, min(width, 104))
    inner = width - 4
    anchors = {"1": 0}
    records = count_records(folder)
    earlier = f"Earlier work kept: {records} in .transparent-agent/history (press h to browse)"

    if record is not None:
        if record not in list_records(folder):
            return (
                box(
                    "History",
                    [pal.red(f"No earlier work named {plain(record)}.")],
                    width,
                    pal,
                    accent=pal.red,
                ),
                anchors,
            )
        target_folder = folder / "history" / record
    else:
        target_folder = folder

    progress_path = target_folder / "progress.json"

    try:
        raw = progress_path.read_bytes().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return (
            box(
                "Transparent Agent",
                [pal.dim("No work is running here (no progress.json found).")] + ([pal.dim(earlier)] if records else []),
                width,
                pal,
            ),
            anchors,
        )

    try:
        progress = json.loads(raw)
        if not isinstance(progress, dict) or progress.get("format") not in FORMATS:
            fmt = progress.get("format") if isinstance(progress, dict) else "?"
            return (
                box(
                    "Transparent Agent",
                    [pal.red(f"Cannot read progress.json: unsupported format {plain(fmt)} (expected {' or '.join(map(str, FORMATS))}).")],
                    width,
                    pal,
                    accent=pal.red,
                ),
                anchors,
            )
        task = plain(progress["task"])
        state = progress["state"]
        updated_at = progress["updatedAt"]
        stale = record is None and state == "working" and (now - parse_utc(updated_at)) > STALE_AFTER
    except BROKEN as error:
        return (
            box(
                "Transparent Agent",
                [pal.red(f"Cannot read progress.json: {plain(error)}")],
                width,
                pal,
                accent=pal.red,
            ),
            anchors,
        )

    if record is not None:
        badge = pal.green(" HISTORY · FINISHED ") if state == "finished" else pal.yellow(" HISTORY · UNFINISHED ")
        state_accent = pal.green if state == "finished" else pal.yellow
    elif stale:
        badge = pal.yellow(" STALE ")
        state_accent = pal.yellow
    elif state == "waiting":
        badge = pal.yellow(" WAITING ")
        state_accent = pal.yellow
    elif state == "finished":
        badge = pal.green(" FINISHED ")
        state_accent = pal.green
    else:
        badge = pal.cyan(" WORKING ")
        state_accent = pal.cyan

    # Header card
    header_lines = []
    for line in wrap_plain(task, inner):
        header_lines.append(pal.bold(line))
    meta_parts = [badge]
    if progress.get("agent"):
        meta_parts.append(pal.dim("Agent: ") + plain(progress["agent"]))
    if progress.get("startedAt"):
        meta_parts.append(pal.dim("Started: ") + format_local(progress["startedAt"]))
    if progress.get("finishedAt"):
        meta_parts.append(pal.dim("Finished: ") + format_local(progress["finishedAt"]))
    meta_parts.append(pal.dim("Updated: ") + format_age(updated_at, now))
    header_lines.append("")
    header_lines.append("  ".join(meta_parts))
    if stale:
        header_lines.append(pal.yellow("No update for over 30 minutes — the agent may have stopped."))

    if state == "working" and "stepSince" in progress:
        try:
            still = now - parse_utc(progress["stepSince"])
        except (ValueError, TypeError):
            still = timedelta()
        if still >= SAME_STEP_AFTER:
            header_lines.append(pal.yellow(f"Same step for {int(still.total_seconds() // 60)} min"))
    if records:
        header_lines += [pal.dim(line) for line in wrap_plain(earlier, inner)]

    out = box("Transparent Agent", header_lines, width, pal, accent=state_accent)

    # Waiting card
    if state == "waiting" and progress.get("waitingFor"):
        wait_lines = []
        for question in progress["waitingFor"]:
            for seg in wrap_plain(question, inner - 2, "▸ ", "  "):
                wait_lines.append(pal.yellow(seg))
        out.append("")
        out += box("Waiting for you", wait_lines, width, pal, accent=pal.yellow)

    # Plan card
    if progress.get("plan"):
        out.append("")
        anchors["2"] = len(out)
        max_steps = len(progress["plan"]) if full_plan else max(6, height - 22)
        plan_body = render_plan(progress, inner, pal, max_steps=max_steps)
        # Locate the current step line inside the rendered Plan card.
        for offset, line in enumerate(plan_body):
            if "▸ " in ANSI.sub("", line):
                anchors["current"] = len(out) + 1 + offset
                break
        plan = progress["plan"]
        done = sum(1 for p in plan if p.get("state") == "done")
        current = next((i + 1 for i, p in enumerate(plan) if p.get("state") == "current"), None)
        right = f"{current} of {len(plan)}" if current is not None else f"{done} of {len(plan)} done"
        out += box("Plan", plan_body, width, pal, right_label=right)
    elif progress.get("step"):
        out.append("")
        anchors["2"] = len(out)
        out += box("Now", wrap_plain(progress["step"], inner), width, pal)

    # Done when card
    if progress.get("doneWhen"):
        raw_done = progress["doneWhen"]
        conditions = [raw_done] if isinstance(raw_done, str) else raw_done
        done_lines = []
        for cond in conditions:
            done_lines += wrap_plain(cond, inner - 2, "• ", "  ")
        out.append("")
        anchors["3"] = len(out)
        out += box("Done when", done_lines, width, pal)

    # Decisions card (newest first)
    if progress.get("decisions"):
        dec_lines = []
        for i, decision in enumerate(reversed(progress["decisions"])):
            if i > 0:
                dec_lines.append(pal.dim("─" * min(inner, 24)))
            if isinstance(decision, dict):
                stamp = " · ".join(
                    part
                    for part in (
                        format_local(decision["at"]) if "at" in decision else "",
                        plain(decision["agent"]) if "agent" in decision else "",
                    )
                    if part
                )
                if stamp:
                    dec_lines.append(pal.dim(stamp))
                dec_lines += wrap_plain(decision.get("text", ""), inner)
            else:
                dec_lines += wrap_plain(decision, inner)
        out.append("")
        anchors["4"] = len(out)
        out += box(
            "Agent decisions",
            dec_lines,
            width,
            pal,
            right_label=str(len(progress["decisions"])),
        )

    # Extensions
    for name in progress.get("extensions", []):
        if not NAME.fullmatch(name):
            continue
        ext_path = target_folder / f"progress.{name}.json"
        try:
            ext = json.loads(ext_path.read_bytes().decode("utf-8", errors="replace"))
            if isinstance(ext, dict) and isinstance(ext.get("title"), str):
                ext_body = render_extension(ext, inner, pal)
                if ext_body:
                    out.append("")
                    anchors.setdefault("5", len(out))
                    out += box(ext["title"], ext_body, width, pal)
        except (OSError, *BROKEN):
            continue

    return out, anchors


SEQUENCES = {"A": "up", "B": "down", "H": "home", "F": "end", "1~": "home", "4~": "end", "5~": "pgup", "6~": "pgdn", "7~": "home", "8~": "end"}


def key_name(pressed):
    """The key that a terminal sent, or None for one the viewer does not use."""
    if pressed == "\x1b":
        return "esc"
    if pressed.startswith(("\x1b[", "\x1bO")):
        return SEQUENCES.get(pressed[2:])
    if pressed[:1] in ("q", "Q", "\x03"):
        return "quit"
    return pressed[:1] or None


def safe(draw, folder, width, pal):
    """The drawing, or a card that says a state file cannot be read."""
    try:
        return draw()
    except OSError:
        raise
    except Exception as error:  # Any shape a file may have must not end the viewer.
        text = f"Cannot read the state in {folder}: {type(error).__name__}: {error}"
        return box("Transparent Agent", [pal.red(line) for line in wrap_plain(text, max(20, width - 4))], width, pal, accent=pal.red), {}


def read_key(timeout):
    """Waits up to `timeout` seconds for one navigation key, or returns None."""
    if not sys.stdin.isatty():
        time.sleep(timeout)
        return None
    if os.name == "nt":
        import msvcrt

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    code = msvcrt.getwch()
                    return {
                        "H": "up",
                        "P": "down",
                        "I": "pgup",
                        "Q": "pgdn",
                        "G": "home",
                        "O": "end",
                    }.get(code)
                if ch == "\x1b":
                    return "esc"
                if ch in ("q", "Q", "\x03"):
                    return "quit"
                return ch
            time.sleep(0.03)
        return None
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            return None
        # From the descriptor: a buffered read would take the whole sequence of
        # an arrow key, and the rest of it would then seem never to have come.
        pressed = os.read(fd, 32).decode("utf-8", errors="replace")
        if pressed == "\x1b" and select.select([fd], [], [], 0.03)[0]:
            pressed += os.read(fd, 32).decode("utf-8", errors="replace")
        return key_name(pressed)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def run_tui(folder, interval, once, record=None):
    sys.stdout.reconfigure(encoding="utf-8")
    is_tty = sys.stdout.isatty()
    use_color = is_tty and "NO_COLOR" not in os.environ
    # The screen codes need this too, not only the colours.
    if is_tty and os.name == "nt":
        os.system("")
    pal = Palette(use_color)

    if once or not is_tty:
        size = shutil.get_terminal_size(fallback=(96, 36))
        width = size.columns - 1
        lines, _ = safe(lambda: render(folder, width, size.lines, pal, full_plan=True, record=record), folder, width, pal)
        print("\n".join(lines), flush=True)
        return

    # Alternate screen + hidden cursor for a clean, flicker-free live TUI.
    sys.stdout.write("\x1b[?1049h\x1b[?25l")
    sys.stdout.flush()
    scroll = 0
    following = True
    active_record = record
    picking = False
    selected = 0
    last_frame = None
    try:
        while True:
            size = shutil.get_terminal_size(fallback=(96, 36))
            view_h = max(5, size.lines - 2)
            records = list_records(folder)
            if active_record is not None and active_record not in records:
                active_record = None
            try:
                if picking:
                    lines, anchors = render_history(folder, size.columns - 1, pal, selected=selected, active_record=active_record)
                else:
                    width = size.columns - 1
                    lines, anchors = safe(lambda: render(folder, width, size.lines, pal, full_plan=True, record=active_record), folder, width, pal)
            except OSError:
                if read_key(interval) == "quit":
                    break
                continue

            max_scroll = max(0, len(lines) - view_h)
            if not picking and following and "current" in anchors:
                target = anchors["current"] - view_h // 2
                scroll = max(0, min(max_scroll, target))
            else:
                scroll = max(0, min(max_scroll, scroll))

            visible = lines[scroll : scroll + view_h]
            if len(visible) < view_h:
                visible = visible + [""] * (view_h - len(visible))

            end_line = min(len(lines), scroll + view_h)
            pos = f"{scroll + 1}-{end_line}/{len(lines)}" if len(lines) > view_h else "All"
            if picking:
                hints = pal.dim("↑↓/jk Select · Enter Open · Esc/h Back · q Quit")
                footer = f"  {pal.cyan('HISTORY')}  ·  {hints}"
            else:
                mode_tag = pal.yellow(f"History:{active_record}") if active_record else (pal.cyan("Follow:ON") if following else pal.dim("Follow:OFF"))
                back_hint = " · Esc Live" if active_record else ""
                hints = pal.dim(f"↑↓/jk Scroll · f Follow · h History · [/] Switch{back_hint} · q Quit")
                footer = f"  {pal.dim(pos)}  {mode_tag}  ·  {hints}"

            frame = "\n".join([*visible, "", clip(footer, size.columns - 1)])
            if frame != last_frame:
                sys.stdout.write("\x1b[H\x1b[2J" + frame)
                sys.stdout.flush()
                last_frame = frame

            key = read_key(interval)
            if key is None:
                continue
            if key == "quit":
                break
            if picking:
                entries = [None, *records]
                if key in ("up", "k"):
                    selected = max(0, selected - 1)
                elif key in ("down", "j"):
                    selected = min(len(entries) - 1, selected + 1)
                elif key in ("\r", "\n"):
                    active_record = entries[selected]
                    picking = False
                    scroll = 0
                    following = active_record is None
                elif key in ("esc", "h", "H"):
                    picking = False
                continue
            if key == "esc":
                if active_record is not None:
                    active_record = None
                    scroll = 0
                    following = True
                    continue
                break
            if key in ("h", "H"):
                entries = [None, *records]
                selected = entries.index(active_record) if active_record in entries else 0
                picking = True
                scroll = 0
                continue
            if key in ("[", "]") and records:
                entries = [None, *records]
                idx = entries.index(active_record) if active_record in entries else 0
                idx = (idx + 1) % len(entries) if key == "[" else (idx - 1) % len(entries)
                active_record = entries[idx]
                scroll = 0
                following = active_record is None
                continue
            if key in ("up", "k"):
                following = False
                scroll = max(0, scroll - 1)
            elif key in ("down", "j"):
                following = False
                scroll = min(max_scroll, scroll + 1)
            elif key in ("pgup", "b"):
                following = False
                scroll = max(0, scroll - max(1, view_h - 2))
            elif key in ("pgdn", " "):
                following = False
                scroll = min(max_scroll, scroll + max(1, view_h - 2))
            elif key in ("home", "g"):
                following = False
                scroll = 0
            elif key in ("end", "G"):
                following = False
                scroll = max_scroll
            elif key in ("f", "F"):
                following = not following
            elif key in ("1", "2", "3", "4", "5") and key in anchors:
                following = False
                scroll = max(0, min(max_scroll, anchors[key]))
            elif key == "\t":
                # Cycle through available sections.
                stops = sorted({anchors[k] for k in ("1", "2", "3", "4", "5") if k in anchors})
                following = False
                next_stop = next((s for s in stops if s > scroll), stops[0] if stops else 0)
                scroll = max(0, min(max_scroll, next_stop))
            elif key in ("r", "R"):
                last_frame = None
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(
        description="Live terminal UI for .transparent-agent/progress.json."
    )
    parser.add_argument(
        "folder",
        nargs="?",
        default=Path(__file__).resolve().parent,
        type=Path,
        help="the .transparent-agent folder (default: beside this script)",
    )
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between refreshes")
    parser.add_argument("--once", action="store_true", help="print once and exit")
    parser.add_argument("--record", metavar="NAME", help="open an earlier record from history/")
    given = parser.parse_args()
    folder = given.folder.resolve()
    if (folder / ".transparent-agent").is_dir():
        folder = folder / ".transparent-agent"
    run_tui(folder, given.interval, given.once, record=given.record)


if __name__ == "__main__":
    main()
