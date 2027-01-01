"""Each test is a way work was once lost, or a command once crashed."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from environment import isolated

SKILL = Path(__file__).resolve().parent.parent / "plugins/transparent-agent/skills/transparent-agent"
SCRIPT = SKILL / "scripts/transparent_agent.py"


class Regressions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve() / "work"
        self.folder.mkdir()
        self.state = self.folder / ".transparent-agent"

    def run_script(self, *arguments, code=0, agent=True):
        named = ["--agent", "Tester"] if agent else []
        done = subprocess.run(
            [sys.executable, str(SCRIPT), *arguments, *named],
            cwd=self.folder, env=isolated(self.folder), capture_output=True, encoding="utf-8",
        )
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def progress(self):
        return json.loads((self.state / "progress.json").read_text(encoding="utf-8"))

    def start(self, task="Work", *plan):
        self.run_script("start", "--task", task, "--no-section", *(["--plan", *plan] if plan else []))

    def test_clear_keeps_a_file_it_cannot_read(self):
        self.start()
        (self.state / "progress.json").write_text('{"format": 9}', encoding="utf-8")
        self.run_script("clear", code=1, agent=False)
        self.assertTrue((self.state / "progress.json").is_file())

    def test_parallel_writers_lose_nothing(self):
        self.start()
        command = [sys.executable, str(SCRIPT), "decide", "--agent", "Tester"]
        running = [
            subprocess.Popen([*command, f"choice {number}"], cwd=self.folder, env=isolated(self.folder), stdout=subprocess.DEVNULL)
            for number in range(8)
        ]
        self.assertEqual([process.wait() for process in running], [0] * 8)
        self.assertEqual(len(self.progress()["decisions"]), 8)

    def test_a_snapshot_never_brings_back_replaced_work(self):
        self.start("Old")
        (self.state / "snapshot").write_text("{}", encoding="utf-8")
        self.run_script("start", "--task", "New", "--replace", "--no-section")
        self.assertFalse((self.state / "snapshot").exists())

    def test_a_named_part_keeps_its_need_for_clarification(self):
        self.start("Work", "[TBD: the fix]", "Test")
        self.run_script("update", "--plan", "Look", "[TBD: the fix]")
        self.assertEqual([part.get("needClarification", False) for part in self.progress()["plan"]], [False, True])

    def test_a_format_1_file_is_read_and_written_back_as_2(self):
        self.start()
        (self.state / "progress.json").write_text(json.dumps({**self.progress(), "format": 1}), encoding="utf-8")
        self.run_script("update", "--step", "Now")
        self.assertEqual(self.progress()["format"], 2)

    def test_a_foreign_definition_field_is_not_a_record(self):
        self.start()
        self.run_script("extend", "tool", "--data", '{"title": "Tool", "definition": "mine"}')
        self.run_script("status", agent=False)
        self.run_script("update", "--step", "Now")

    def test_control_characters_are_not_sent_to_the_terminal(self):
        self.start("a\x1b]0;x\x07b")
        self.assertNotIn("\x1b", self.run_script("status", agent=False))

    def test_the_viewer_knows_the_keys_a_terminal_sends(self):
        spec = importlib.util.spec_from_file_location("viewer", SKILL / "assets/open-progress.py")
        viewer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(viewer)
        sent = ["\x1b[A", "\x1bOB", "\x1b[5~", "\x1b", "q", "j"]
        self.assertEqual([viewer.key_name(key) for key in sent], ["up", "down", "pgup", "esc", "quit", "j"])

    def test_the_skill_carries_the_license(self):
        self.assertEqual((SKILL / "LICENSE").read_bytes(), (SKILL.parents[3] / "LICENSE").read_bytes())


if __name__ == "__main__":
    unittest.main()
