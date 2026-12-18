"""Runs the watcher beside the script that agents report with."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

import cases

ROOT = Path(__file__).resolve().parent.parent
WATCH = ROOT / "tools/watch.py"
SCRIPT = ROOT / "plugins/transparent-agent/skills/transparent-agent/scripts/transparent_agent.py"

spec = importlib.util.spec_from_file_location("watch", WATCH)
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


WORK = {"format": 1, "task": "Sort", "state": "working", "updatedAt": now()}


class Watch(unittest.TestCase):
    def test_it_shows_each_change_of_the_work(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "shown.txt"
            with output.open("wb") as sink:
                watcher = subprocess.Popen(
                    [sys.executable, str(WATCH), folder, "--interval", "0.05"], stdout=sink
                )
            try:
                self.wait_for(output, "No work is running.")
                for arguments, shown in (
                    (["start", "--task", "Sort", "--agent", "Tester"], "Tester: Sort"),
                    (["update", "--plan", "Read", "Copy"], "▸ Read"),
                    (["update", "--next"], "✓ Read"),
                    (["decide", "Keep both"], "DECIDED\n  - Keep both ("),
                    (["extend", "my-flow", "--title", "Mine", "--items", "one"], "MINE\n  - one"),
                    (["wait", "Which folder?"], "WAITING FOR YOU\n  Which folder?"),
                ):
                    command = [sys.executable, str(SCRIPT), *arguments, "--workspace", folder]
                    subprocess.run(command, check=True, capture_output=True)
                    self.wait_for(output, shown)
            finally:
                watcher.kill()
                watcher.wait()

    def wait_for(self, output, text):
        until = time.monotonic() + 20
        while text not in output.read_text("utf-8").replace("\r\n", "\n"):
            self.assertLess(time.monotonic(), until, f"never shown: {text}")
            time.sleep(0.05)

    def test_it_reads_every_valid_file(self):
        for name, value in cases.PROGRESS_VALID.items():
            with self.subTest(name):
                self.assertNotIn("cannot be read", watch.describe(json.dumps(value))[0])

    def test_it_says_what_it_cannot_read_and_what_is_silent(self):
        for text in ("{", "[]", '{"format": 2}', '{"format": 1, "state": "working"}'):
            self.assertIn("cannot be read", watch.describe(text)[0])
        old = {"format": 1, "task": "t", "state": "working", "updatedAt": "2020-01-01T00:00:00Z"}
        self.assertIn("Silent", watch.describe(json.dumps(old))[-1])
        waiting = {**old, "state": "waiting", "waitingFor": ["Which?"]}
        self.assertNotIn("Silent", "".join(watch.describe(json.dumps(waiting))))

    def test_a_broken_extension_does_not_hide_the_work(self):
        texts = {"bad": "{", "good": '{"title": "Good"}', "unlisted": '{"title": "Unlisted"}'}
        work = {**WORK, "extensions": ["bad", "gone", "good", "../good"]}
        shown = watch.describe(json.dumps(work), texts.get)
        self.assertIn("Sort", shown[0])
        self.assertIn("BAD\n  Cannot be read", "\n".join(shown))
        self.assertIn("GONE\n  Listed, but its file is missing", "\n".join(shown))
        self.assertIn("GOOD", shown)
        self.assertNotIn("UNLISTED", shown)

    def test_long_lines_stay_under_their_label_and_a_label_shows_once(self):
        items = [{"label": "Next", "text": "word " * 12}, {"label": "Next", "text": "last"}]
        text = json.dumps({"title": "Mine", "items": items})
        shown = watch.describe(json.dumps({**WORK, "extensions": ["mine"]}), lambda name: text, 40)
        block = shown[shown.index("MINE") + 1 :]
        self.assertEqual([line[:8] for line in block], ["  Next  "] + ["        "] * (len(block) - 1))
        self.assertTrue(all(len(line) <= 40 for line in shown))
        self.assertEqual(block[-1], "        last")

    def test_a_long_plan_folds_what_was_done_early(self):
        plan = [{"name": f"part {n}", "state": "done"} for n in range(9)]
        plan.append({"name": "now", "state": "current"})
        shown = watch.describe(json.dumps({**WORK, "plan": plan}))
        self.assertIn("PLAN  10/10", shown)
        self.assertEqual(shown[-5:], ["  ✓ 6 earlier parts", "  ✓ part 6", "  ✓ part 7", "  ✓ part 8", "  ▸ now"])

    def test_text_of_an_agent_cannot_control_the_terminal(self):
        work = {"format": 1, "task": "\x1b[2Jhi", "state": "working", "updatedAt": "2020-01-01T00:00:00Z"}
        self.assertNotIn("\x1b", "".join(watch.describe(json.dumps(work))))


if __name__ == "__main__":
    unittest.main()
