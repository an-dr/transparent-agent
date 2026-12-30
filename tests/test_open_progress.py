"""Tests the live terminal UI viewer (open-progress.py)."""

import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import cases

ROOT = Path(__file__).resolve().parent.parent
VIEWER = ROOT / "plugins/transparent-agent/skills/transparent-agent/assets/open-progress.py"

spec = importlib.util.spec_from_file_location("open_progress", VIEWER)
viewer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(viewer)

NOW = datetime(2026, 12, 15, 16, 25, 0, tzinfo=timezone.utc)
PAL = viewer.Palette(enabled=False)


class OpenProgressTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def write(self, name, content):
        text = content if isinstance(content, str) else json.dumps(content)
        (self.folder / name).write_text(text, encoding="utf-8")

    def render(self, width=72):
        lines, anchors = viewer.render(self.folder, width, 36, PAL, now=NOW, full_plan=True)
        return lines, anchors

    def test_reads_every_valid_progress_file_without_error(self):
        for name, value in cases.PROGRESS_VALID.items():
            with self.subTest(name):
                self.write("progress.json", value)
                lines, _ = self.render()
                joined = "\n".join(lines)
                self.assertNotIn("Cannot read progress.json", joined)

    def test_reports_missing_unreadable_stale_waiting_and_finished_states(self):
        lines, _ = self.render()
        self.assertIn("No work is running", "\n".join(lines))

        for bad in ("{", "[]", '{"format": 2}', '{"format": 1, "state": "working"}'):
            self.write("progress.json", bad)
            lines, _ = self.render()
            self.assertIn("Cannot read progress.json", "\n".join(lines))

        stale = {**cases.MINIMAL, "updatedAt": "2026-12-15T15:00:00Z"}
        self.write("progress.json", stale)
        self.assertIn("STALE", "\n".join(self.render()[0]))

        waiting = {**stale, "state": "waiting", "waitingFor": ["Which folder?"]}
        self.write("progress.json", waiting)
        shown = "\n".join(self.render()[0])
        self.assertIn("WAITING", shown)
        self.assertNotIn("STALE", shown)
        self.assertIn("Which folder?", shown)

        finished = {**cases.MINIMAL, "state": "finished", "finishedAt": "2026-12-15T16:22:00Z"}
        self.write("progress.json", finished)
        self.assertIn("FINISHED", "\n".join(self.render()[0]))

    def test_renders_extension_flow_and_progress_and_keeps_box_width(self):
        work = {
            **cases.MINIMAL,
            "doneWhen": ["First condition", "Second condition"],
            "decisions": [{"text": "Use TUI", "at": "2026-12-15T16:21:00Z", "agent": "Tester"}],
            "extensions": ["an-dr-agents"],
        }
        ext = {
            "title": "an-dr agents",
            "items": [
                {
                    "kind": "flow",
                    "label": "Spec workflow with a long label that must wrap cleanly inside the box",
                    "steps": [
                        {"name": "Request", "state": "done"},
                        {
                            "name": "Design a very long architecture stage name that exceeds the card width",
                            "state": "current",
                            "status": "Waiting",
                        },
                        {"name": "Build", "state": "next"},
                    ],
                },
                {
                    "kind": "progress",
                    "label": "Build iterations",
                    "done": 5,
                    "total": 3,
                    "text": "Over-complete progress still clamps bar width cleanly",
                },
                {"label": "Page", "text": "tmp-agent-progress.html"},
            ],
        }
        self.write("progress.json", work)
        self.write("progress.an-dr-agents.json", ext)
        width = 64
        lines, _ = self.render(width=width)
        joined = "\n".join(lines)
        self.assertIn("✓ Request", joined)
        self.assertIn("[Waiting]", joined)
        self.assertIn("5/3 (100%)", joined)
        self.assertIn("tmp-agent-progress.html", joined)
        for line in lines:
            if line:
                self.assertEqual(viewer.visible_len(line), width, f"Line overflowed box width {width}: {line!r}")

    def test_shows_the_age_of_a_step_from_fifteen_minutes_on(self):
        for since, shown in (("2026-12-15T16:10:01Z", False), ("2026-12-15T16:10:00Z", True), ("broken", False)):
            self.write("progress.json", {**cases.MINIMAL, "stepSince": since})
            self.assertEqual("Same step for 15 min" in "\n".join(self.render()[0]), shown)

    def test_strips_control_characters_from_agent_text(self):
        work = {**cases.MINIMAL, "task": "\x1b[2Jhi"}
        self.write("progress.json", work)
        self.assertNotIn("\x1b", "\n".join(self.render()[0]))

    def test_renders_history_picker_and_earlier_records(self):
        self.write("progress.json", {**cases.MINIMAL, "task": "Current task"})
        older = self.folder / "history" / "2026-12-14T10-00-00Z"
        newer = self.folder / "history" / "2026-12-15T12-00-00Z"
        older.mkdir(parents=True)
        newer.mkdir(parents=True)
        (older / "progress.json").write_text(
            json.dumps({**cases.MINIMAL, "task": "Older task", "state": "finished", "finishedAt": "2026-12-14T10-00-00Z"}),
            encoding="utf-8",
        )
        (newer / "progress.json").write_text(
            json.dumps({**cases.MINIMAL, "task": "Newer task", "state": "working"}),
            encoding="utf-8",
        )

        self.assertEqual(viewer.list_records(self.folder), ["2026-12-15T12-00-00Z", "2026-12-14T10-00-00Z"])
        picker_lines, _ = viewer.render_history(self.folder, 72, PAL, selected=1, active_record=None)
        picker_text = "\n".join(picker_lines)
        self.assertIn("Live (current)", picker_text)
        self.assertIn("2026-12-15T12-00-00Z", picker_text)
        self.assertIn("2026-12-14T10-00-00Z", picker_text)
        for line in picker_lines:
            if line:
                self.assertEqual(viewer.visible_len(line), 72)

        # Viewing an unfinished history record marks it as HISTORY · UNFINISHED (never running/stale)
        rec_lines, _ = viewer.render(self.folder, 72, 36, PAL, now=NOW, record="2026-12-15T12-00-00Z")
        rec_text = "\n".join(rec_lines)
        self.assertIn("HISTORY · UNFINISHED", rec_text)
        self.assertIn("Newer task", rec_text)

        # Viewing a finished history record marks it as HISTORY · FINISHED
        fin_lines, _ = viewer.render(self.folder, 72, 36, PAL, now=NOW, record="2026-12-14T10-00-00Z")
        self.assertIn("HISTORY · FINISHED", "\n".join(fin_lines))

        # Unknown or traversal record names are refused cleanly
        bad_lines, _ = viewer.render(self.folder, 72, 36, PAL, now=NOW, record="../etc")
        self.assertIn("No earlier work named", "\n".join(bad_lines))


if __name__ == "__main__":
    unittest.main()
