"""Runs the script as an agent does, in temporary folders.

Run with `python -m unittest discover -s tests`.
"""

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

import cases

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins/transparent-agent/skills/transparent-agent/scripts/transparent_agent.py"


# The commands that write progress, each with what it needs besides the agent's name.
NAMED = {
    "start": ["--task", "Other", "--replace"],
    "update": ["--step", "Now"],
    "wait": ["Which?"],
    "decide": ["Copy"],
    "extend": ["mine", "--title", "Mine"],
    "drive": ["mine", "go"],
    "screenshot": ["a.png"],
    "take-over": [],
    "finish": [],
}


class TransparentAgent(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.progress = self.folder / ".transparent-agent/progress.json"
        self.agents = self.folder / "AGENTS.md"
        # The temporary folder must not count as part of a repository around it.
        self.environment = {**os.environ, "GIT_CEILING_DIRECTORIES": str(self.folder.parent)}

    def run_script(self, *arguments, code=0, agent="Tester"):
        if arguments[0] in NAMED and "--agent" not in arguments and agent is not None:
            arguments = (*arguments, "--agent", agent)
        done = subprocess.run(
            [sys.executable, str(SCRIPT), *arguments],
            cwd=self.folder,
            env=self.environment,
            capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def git(self, *arguments):
        subprocess.run(["git", *arguments], cwd=self.folder, check=True, capture_output=True)

    def read(self):
        return json.loads(self.progress.read_text(encoding="utf-8"))

    def test_work_is_reported_from_start_to_finish_in_any_folder(self):
        self.run_script("start", "--task", "Sort pictures", "--agent", "Tester",
                        "--done-when", "All sorted", "--plan", "Read", "Sort", "Check",
                        "--step", "Listing")
        self.assertEqual((self.read()["doneWhen"], self.read()["step"]), ("All sorted", "Listing"))
        self.assertIn("No problems", self.run_script("check"))

        self.run_script("update", "--next")
        self.assertEqual(self.states(), {"Read": "done", "Sort": "current", "Check": "next"})
        self.assertNotIn("step", self.read())
        self.run_script("decide", "Copy instead of move")
        decision = self.read()["decisions"][0]
        self.assertEqual((decision["text"], decision["agent"]), ("Copy instead of move", "Tester"))
        self.assertRegex(decision["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.run_script("decide", code=1)
        self.run_script("decide", "A", "B", "--replace")
        self.run_script("decide", "C")
        self.assertEqual([made["text"] for made in self.read()["decisions"]], ["A", "B", "C"])
        self.run_script("decide", "--replace")
        self.assertEqual(self.read()["decisions"], [])

        line = self.run_script("wait", "Which folder?")
        self.assertEqual(
            line.strip(), "Tester: Sort pictures; Sort (2 of 3); waiting for you: Which folder?"
        )
        self.assertEqual(self.read()["state"], "waiting")
        self.run_script("update", "--plan", "Sort again", "Report")
        self.assertNotIn("waitingFor", self.read())
        self.assertEqual(
            self.states(), {"Read": "done", "Sort again": "current", "Report": "next"}
        )
        self.run_script("update", "--next")
        self.assertTrue(self.agents.exists())
        self.run_script("update", "--next")
        self.assertIn("no part left", self.run_script("update", "--next", code=1))

        self.run_script("finish")
        self.assertEqual(self.read()["state"], "finished")
        self.assertEqual(set(self.states().values()), {"done"})
        self.assertIn("finishedAt", self.read())
        self.assertTrue(self.viewer.exists())
        self.assertFalse(self.agents.exists())
        self.assertIn("finished at", self.run_script("status"))
        self.assertIn("No problems", self.run_script("check"))
        self.assertIn("finished", self.run_script("update", "--next", code=1))
        self.run_script("clear")
        self.assertFalse(self.progress.parent.exists())
        self.assertIn("No work", self.run_script("status"))

    @property
    def viewer(self):
        return self.progress.parent / "open-progress.py"

    def test_finished_work_is_kept_until_cleared_and_can_be_taken_up_again(self):
        self.run_script("start", "--task", "Work", "--plan", "A", "--done-when", "One", "Two")
        self.assertEqual(self.read()["doneWhen"], ["One", "Two"])
        self.assertIn("not finished", self.run_script("clear", code=1))
        self.run_script("wait", "Which?")
        self.run_script("finish")
        self.assertNotIn("waitingFor", self.read())
        self.run_script("take-over", "--agent", "Other")
        self.assertEqual((self.read()["state"], self.read()["agent"]), ("working", "Other"))
        self.assertNotIn("finishedAt", self.read())
        self.run_script("finish")
        self.run_script("start", "--task", "New", "--replace")
        self.assertEqual(self.read()["task"], "New")

    def records(self):
        folder = self.progress.parent / "history"
        return sorted(folder.iterdir()) if folder.exists() else []

    def age(self, **fields):
        old = {**self.read(), "updatedAt": "2020-01-01T00:00:00Z", **fields}
        self.progress.write_text(json.dumps(old), encoding="utf-8")

    def test_new_work_keeps_the_earlier_record_unchanged(self):
        self.run_script("start", "--task", "Finished", "--plan", "A")
        self.run_script("extend", "shown", "--title", "Shown")
        self.run_script("extend", "state", "--title", "State")
        self.extension("state").write_text('{"title": "State", "keep": true}', encoding="utf-8")
        self.run_script("finish")
        kept = {path.name: path.read_bytes() for path in (self.progress, self.extension("shown"))}
        self.run_script("start", "--task", "Stale")
        self.assertEqual(
            {path.name: path.read_bytes() for path in self.records()[0].iterdir()}, kept
        )
        self.assertEqual(self.read()["extensions"], ["state"])
        self.assertFalse(self.extension("shown").exists())
        self.age()
        self.run_script("start", "--task", "Replaced")
        self.run_script("start", "--task", "Refused", code=1)
        self.run_script("start", "--task", "Now", "--replace")
        listed = self.run_script("history")
        self.assertEqual(len(self.records()), 3)
        lines = listed.splitlines()
        self.assertEqual([word in line for word, line in zip(("Replaced", "Stale", "Finished"), lines)], [True] * 3)
        self.assertIn("No problems", self.run_script("check"))

    def test_a_refused_start_moves_nothing(self):
        self.run_script("start", "--task", "First")
        self.run_script("finish")
        before = self.progress.read_bytes()
        self.run_script("start", "--task", "two\nlines", code=1)
        self.run_script("start", "--task", "Second", "--status", "Testing", code=1)
        self.assertEqual((self.progress.read_bytes(), self.records()), (before, []))

    def test_an_unreadable_record_is_kept_and_listed(self):
        self.run_script("start", "--task", "First")
        self.progress.write_text('{"format": 1, "task": 3}', encoding="utf-8")
        self.run_script("start", "--task", "Second", code=1)
        self.run_script("start", "--task", "Second", "--replace")
        self.assertIn("cannot be read", self.run_script("history"))
        name = self.records()[0].name
        self.run_script("finish")
        self.assertIn("cannot be taken over", self.run_script("take-over", "--agent", "B", "--record", name, code=1))
        self.assertEqual(self.read()["task"], "Second")

    def test_a_record_is_never_running_and_never_guessed(self):
        old = {"format": 1, "task": "Old", "state": "working", "updatedAt": "2026-01-02T03:04:05Z"}
        files = {
            "2026-01-02T03-04-05Z": old,
            "2026-01-02T03-04-06Z": {**old, "state": "waiting", "waitingFor": ["Which?"]},
            "2026-01-02T03-04-07Z": {**old, "format": 2},
            "backup": old,
        }
        for name, progress in files.items():
            folder = self.progress.parent / "history" / name
            folder.mkdir(parents=True)
            (folder / "progress.json").write_text(json.dumps(progress), encoding="utf-8")
        unfinished = "Old; not finished, last updated at 2026-01-02T03:04:05Z"
        self.assertEqual(
            [line.split("  ", 1)[1] for line in self.run_script("history").splitlines()],
            ["cannot be read", unfinished, unfinished],
        )
        self.run_script("start", "--task", "New")
        self.assertIn("Earlier work kept: 3 in", self.run_script("view", "--once"))

    def test_a_record_is_shown_continued_and_deleted(self):
        self.assertIn("no earlier work", self.run_script("history"))
        self.run_script("start", "--task", "First", "--plan", "A", "B")
        self.run_script("decide", "Chose A first")
        self.run_script("extend", "shown", "--title", "Shown")
        self.run_script("finish", "--unfinished")
        self.run_script("start", "--task", "Second")
        name = self.records()[0].name
        self.assertIn("First", self.run_script("view", "--once", "--record", name))
        self.assertIn("Earlier work: 1 record(s)", self.run_script("status"))
        record_status = self.run_script("status", "--record", name)
        self.assertIn("First", record_status)
        self.assertIn("[next] A", record_status)
        self.assertIn("Decided: Chose A first", record_status)
        self.run_script("status", "--record", "2099-01-01T00-00-00Z", code=1)
        self.assertIn("Earlier work kept: 1", self.run_script("view", "--once"))
        self.assertIn("other work is running", self.run_script("take-over", "--agent", "B", "--record", name, code=1))
        self.run_script("finish")
        self.run_script("take-over", "--agent", "B", "--record", name)
        work = self.read()
        self.assertEqual((work["task"], work["state"], work["agent"]), ("First", "working", "B"))
        self.assertEqual(work["extensions"], ["shown"])
        self.assertIn("No problems", self.run_script("check"))
        self.assertEqual(len(self.records()), 1)
        self.run_script("clear", code=1)
        for wrong in ("..", "../..", ".", "", name):
            self.assertIn("no earlier work named", self.run_script("clear", "--record", wrong, code=1))
        self.run_script("clear", "--record", self.records()[0].name)
        self.assertFalse((self.progress.parent / "history").exists())
        self.assertEqual(self.read()["task"], "First")

    def test_a_kept_extension_is_not_overwritten_by_a_record(self):
        self.run_script("start", "--task", "First")
        self.run_script("extend", "mine", "--title", "Old")
        self.run_script("start", "--task", "Second", "--replace")
        self.extension("mine").write_text('{"title": "New", "keep": true}', encoding="utf-8")
        self.run_script("finish")
        name = self.records()[0].name
        self.run_script("take-over", "--agent", "B", "--record", name, code=1)
        self.assertEqual((self.read()["task"], len(self.records())), ("Second", 1))
        self.assertIn("New", self.extension("mine").read_text("utf-8"))

    def test_only_a_change_of_the_step_resets_its_age(self):
        old, stamp = "2026-01-01T00:00:00Z", r"^20\d\d-"
        self.run_script("start", "--task", "Work")
        self.assertNotIn("stepSince", self.read())
        self.run_script("update", "--plan", "A", "B", "C", "--status", "Design", "--step", "One")
        self.assertRegex(self.read()["stepSince"], stamp)
        same = ["update", "--done", "--plan", "A", "B", "C", "--status", "Design", "--step", "One"]
        for change, resets in (
            (same, False),
            (["decide", "Copy"], False),
            (["update", "--task", "Renamed"], False),
            (["take-over", "--agent", "B"], False),
            (["update", "--step", "Two"], True),
            (["update", "--status", "Testing"], True),
            (["update", "--next"], True),
            (["update", "--done", "A", "--plan", "C"], True),
        ):
            self.progress.write_text(json.dumps({**self.read(), "stepSince": old}), encoding="utf-8")
            self.run_script(*change)
            with self.subTest(change):
                self.assertEqual(self.read()["stepSince"] != old, resets)
        self.progress.write_text(json.dumps({**self.read(), "stepSince": old}), encoding="utf-8")
        for shown in ("status", "check"):
            self.assertRegex(self.run_script(shown), r"same step for \d+ min")
        self.assertRegex(self.run_script("view", "--once"), r"Same step for \d+ min")
        self.run_script("wait", "Which?")
        self.assertNotIn("same step", self.run_script("status"))
        self.run_script("update")
        self.assertNotEqual(self.read()["stepSince"], old)
        self.assertNotIn("same step", self.run_script("status"))
        self.run_script("finish")
        self.assertNotIn("stepSince", self.read())

    def test_a_step_from_before_its_age_was_kept_counts_from_the_last_write(self):
        self.run_script("start", "--task", "Work", "--plan", "A")
        work = {**self.read(), "updatedAt": "2026-01-01T00:00:00Z"}
        del work["stepSince"]
        self.progress.write_text(json.dumps(work), encoding="utf-8")
        self.run_script("update")
        self.assertEqual(self.read()["stepSince"], work["updatedAt"])

    def test_finish_refuses_while_the_plan_is_not_done(self):
        self.run_script("start", "--task", "Work", "--plan", "A", "B", "C", "--status", "Testing")
        before = (self.progress.read_bytes(), self.agents.read_bytes())
        self.assertIn("left: B; C", self.run_script("finish", code=1))
        self.assertEqual((self.progress.read_bytes(), self.agents.read_bytes()), before)
        self.run_script("finish", "--unfinished")
        self.assertEqual(self.states(), {"A": "next", "B": "next", "C": "next"})
        self.assertEqual(self.read()["state"], "finished")
        self.assertFalse(self.agents.exists())
        self.assertIn("No problems", self.run_script("check"))
        self.run_script("finish")

        self.run_script("take-over", "--agent", "B")
        self.assertIn("must report it", self.agents.read_text("utf-8"))
        self.run_script("update", "--next")
        self.assertEqual(self.states(), {"A": "current", "B": "next", "C": "next"})
        self.run_script("update", "--plan", "A")
        self.run_script("finish")
        self.assertEqual(self.states(), {"A": "done"})
        self.run_script("take-over", "--agent", "B", "--no-section")
        self.assertFalse(self.agents.exists())

    def test_the_search_in_the_readme_finds_a_staged_section(self):
        command = shlex.split(re.search(r"^if (git grep.*); then exit 1; fi$", read("README.md"), re.M).group(1))
        self.git("init", "-q")
        self.run_script("start", "--task", "Work")

        def search():
            return subprocess.run(command, cwd=self.folder, capture_output=True, encoding="utf-8").stdout.split()

        self.assertEqual(search(), [])
        (self.folder / "inner").mkdir()
        (self.folder / "inner/AGENTS.md").write_bytes(self.agents.read_bytes())
        self.git("add", ".")
        self.assertEqual(search(), ["AGENTS.md", "inner/AGENTS.md"])

    def test_no_progress_is_written_without_the_name_of_the_agent(self):
        self.run_script("start", "--task", "Work", "--plan", "A", agent="Secret Name")
        self.picture("a.png")
        before = self.progress.read_bytes()
        for command, needed in NAMED.items():
            for unnamed in ([], ["--agent", " "]):
                with self.subTest(command, unnamed=unnamed):
                    said = self.run_script(command, *needed, *unnamed, code=1, agent=None)
                    self.assertIn("--agent", said)
                    self.assertNotIn("Secret Name", said)
                    self.assertEqual(self.progress.read_bytes(), before)

    def test_a_new_name_is_a_handover(self):
        self.picture("a.png")
        for command in ("update", "wait", "decide", "extend", "screenshot", "finish"):
            with self.subTest(command):
                self.run_script("start", "--task", "Work", "--plan", "A", "--replace", agent="First")
                self.run_script("extend", "mine", "--title", "Mine", agent="First")
                said = self.run_script(command, *NAMED[command], agent="Second")
                self.assertIn("Second goes on with the work of First.", said)
                self.assertEqual(self.read()["agent"], "Second")
        self.run_script("take-over", agent="Third")
        self.run_script("decide", "Copy", agent="Fourth")
        self.assertEqual(self.read()["decisions"][-1]["agent"], "Fourth")
        self.assertNotIn("goes on", self.run_script("update", agent="Fourth"))
        self.run_script("update", "--status", "x" * 40, code=1, agent="Fifth")
        self.assertEqual(self.read()["agent"], "Fourth")

    def test_a_finished_work_has_no_current_stage_in_an_extension(self):
        self.run_script("start", "--task", "Work")
        flow = [{"kind": "flow", "steps": [{"name": "Build", "state": "current"}]}, "a line"]
        self.run_script("extend", "mine", "--title", "Mine", "--items-json", json.dumps(flow))
        self.assertIn("No problems", self.run_script("check"))
        self.run_script("finish")
        self.assertIn("progress.mine.json shows a current step", self.run_script("check", code=1))

    def test_a_controller_decides_what_an_event_means_for_its_extension_and_the_plan(self):
        controller = self.folder / "controller.py"
        controller.write_text(
            "import json, sys\n"
            "request = json.load(sys.stdin)\n"
            "stage = request['extension'].get('stage', 'design')\n"
            "if sys.argv[1] == 'approve' and stage != 'design':\n"
            "    print(json.dumps({'refuse': 'nothing to approve in ' + stage}))\n"
            "elif sys.argv[1] == 'approve':\n"
            "    print(json.dumps({'extension': {'stage': 'build'}, 'plan': ['Build the part'], 'say': 'Design approved.'}))\n"
            "else:\n"
            "    sys.exit('unknown event')\n",
            encoding="utf-8",
        )
        self.run_script("start", "--task", "Flow", "--plan", "Design")
        self.run_script("extend", "mine", "--title", "Mine",
                        "--patch", json.dumps({"controller": {"command": [sys.executable, str(controller)]}}))

        said = self.run_script("drive", "mine", "approve")
        self.assertIn("Design approved.", said)
        self.assertEqual(self.states(), {"Design": "current", "Build the part": "next"})
        extension = json.loads((self.folder / ".transparent-agent/progress.mine.json").read_text(encoding="utf-8"))
        self.assertEqual(extension["stage"], "build")

        # A refusal changes nothing; so does a controller that fails.
        self.assertIn("nothing to approve in build", self.run_script("drive", "mine", "approve", code=1))
        self.assertIn("unknown event", self.run_script("drive", "mine", "other", code=1))
        self.assertEqual(self.states(), {"Design": "current", "Build the part": "next"})

    def test_drive_needs_an_extension_with_a_controller(self):
        self.run_script("start", "--task", "Flow")
        self.run_script("extend", "mine", "--title", "Mine")
        self.assertIn("no controller", self.run_script("drive", "mine", "go", code=1))
        self.run_script("extend", "mine", "--patch", '{"controller": {"command": []}}', code=1)
    def test_schema_validated_extend_supports_patch_data_and_rejects_invalid_updates(self):
        schema_file = self.folder / "photo-sorter.schema.json"
        schema_file.write_text(
            json.dumps({
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "title": "Photo sorter extension",
                "type": "object",
                "required": ["title", "items", "stage", "sorted"],
                "additionalProperties": False,
                "properties": {
                    "title": {"const": "Photo sorter"},
                    "stage": {"enum": ["Look", "Sort", "Review", "Done"]},
                    "sorted": {"type": "integer", "minimum": 0},
                    "userRule": {"type": "string", "minLength": 1},
                    "items": {"type": "array", "minItems": 2},
                },
            }),
            encoding="utf-8",
        )
        self.run_script(
            "start",
            "--task", "Sort 40 wallpapers by colour",
            "--done-when", "Every wallpaper is in the folder of its main colour",
            "--plan", "Read the 40 wallpapers", "Copy them into colour folders", "Check for doubles",
        )

        def flow(stage):
            stages = ["Look", "Sort", "Review"]
            at = len(stages) if stage == "Done" else stages.index(stage)
            return {
                "kind": "flow",
                "label": "Stages",
                "steps": [
                    {"name": name, "state": "done" if i < at else "current" if i == at else "next"}
                    for i, name in enumerate(stages)
                ],
            }

        # Initial write via --data + --schema
        initial = {
            "title": "Photo sorter",
            "stage": "Look",
            "sorted": 0,
            "items": [flow("Look"), {"kind": "progress", "label": "Pictures", "done": 0, "total": 40}],
        }
        self.run_script("extend", "photo-sorter", "--schema", str(schema_file), "--data", json.dumps(initial))
        self.assertIn("No problems", self.run_script("check"))

        # Invalid patch (bad enum value and extra field) is refused without modifying disk
        before = self.extension("photo-sorter").read_text(encoding="utf-8")
        err = self.run_script(
            "extend", "photo-sorter", "--schema", str(schema_file),
            "--patch", json.dumps({"stage": "Bogus", "extra": 1}),
            code=1,
        )
        self.assertIn("does not match its schema", err)
        self.assertEqual(self.extension("photo-sorter").read_text(encoding="utf-8"), before)

        # Valid patch via --patch-file updates fields and adds userRule
        patch_file = self.folder / "update.patch.json"
        patch_file.write_text(
            json.dumps({
                "stage": "Sort",
                "sorted": 31,
                "userRule": "Into a folder named mixed",
                "items": [
                    flow("Sort"),
                    {"kind": "progress", "label": "Pictures", "done": 31, "total": 40},
                    {"label": "You decided", "text": "Into a folder named mixed"},
                ],
            }),
            encoding="utf-8",
        )
        self.run_script("update", "--next")
        self.run_script("decide", "Copied instead of moved, so the originals stay")
        self.run_script("extend", "photo-sorter", "--schema", str(schema_file), "--patch-file", str(patch_file))
        stored = json.loads(self.extension("photo-sorter").read_text(encoding="utf-8"))
        self.assertEqual(stored["stage"], "Sort")
        self.assertEqual(stored["sorted"], 31)
        self.assertEqual(stored["userRule"], "Into a folder named mixed")
        self.assertIn("No problems", self.run_script("check"))

        # RFC 7396 null removes an optional field, and finishing with all stages done passes check
        self.run_script("update", "--next")
        self.run_script(
            "extend", "photo-sorter", "--schema", str(schema_file),
            "--patch", json.dumps({
                "stage": "Done",
                "sorted": 40,
                "userRule": None,
                "items": [flow("Done"), {"kind": "progress", "label": "Pictures", "done": 40, "total": 40}],
            }),
        )
        stored = json.loads(self.extension("photo-sorter").read_text(encoding="utf-8"))
        self.assertNotIn("userRule", stored)
        self.run_script("finish")
        self.assertIn("No problems", self.run_script("check"))

        # Mutually exclusive flags and missing schema file are refused
        self.run_script("take-over")
        self.run_script("extend", "photo-sorter", "--data", "{}", "--patch", "{}", code=1)
        self.run_script("extend", "photo-sorter", "--schema", "missing.schema.json", "--patch", "{}", code=1)

        # Without the extension the progress is still whole (E1)
        self.run_script("finish")
        self.extension("photo-sorter").unlink()
        self.progress.write_text(json.dumps({**self.read(), "extensions": []}), encoding="utf-8")
        self.assertIn("No problems", self.run_script("check"))
        shown = self.run_script("view", "--once")
        for text in ("Sort 40 wallpapers", "FINISHED", "Copy them into colour folders", "Copied instead of moved"):
            self.assertIn(text, shown)

    def picture(self, path):
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(path.encode())
        return file

    def shots(self):
        return {part["name"]: part.get("screenshots") for part in self.read()["plan"]}

    def test_screenshots_stay_with_their_step(self):
        taken, other = ".transparent-agent/screenshots/a.png", "docs/b.png"
        self.git("init", "-q")
        self.run_script("start", "--task", "Work", "--plan", "A", "B")
        self.picture(taken)
        self.run_script("screenshot", taken)
        self.git("check-ignore", "-q", taken)
        self.run_script("screenshot", str(self.picture(other)), taken)
        self.assertEqual(self.shots(), {"A": [taken, other], "B": None})
        self.run_script("update", "--next")
        self.run_script("update", "--plan", "C")
        self.run_script("update", "--done", "A", "--plan", "D")
        self.assertEqual(self.shots(), {"A": [taken, other], "D": None})
        self.assertIn(f"Screenshot: {taken}", self.run_script("view", "--once"))
        self.assertIn("No problems", self.run_script("check"))
        (self.folder / other).unlink()
        self.assertIn(f"{other} of `A` is missing", self.run_script("check", code=1))

    def test_a_screenshot_must_be_a_file_in_the_workspace_and_belong_to_a_step(self):
        self.run_script("start", "--task", "Work")
        self.picture("a.png")
        self.assertIn("current part", self.run_script("screenshot", "a.png", code=1))
        self.run_script("update", "--plan", "A")
        before = self.read()
        with tempfile.TemporaryDirectory() as outside:
            file = Path(outside) / "b.png"
            file.write_bytes(b"")
            self.assertIn("outside", self.run_script("screenshot", "a.png", str(file), code=1))
        self.assertIn("no file", self.run_script("screenshot", "none.png", code=1))
        self.assertEqual(self.read(), before)

    def test_screenshots_move_to_the_history_and_back_and_end_with_the_work(self):
        taken, other = ".transparent-agent/screenshots/a.png", "docs/b.png"
        self.run_script("start", "--task", "First", "--plan", "A")
        self.run_script("screenshot", str(self.picture(taken)), str(self.picture(other)))
        self.run_script("finish")
        self.run_script("start", "--task", "Second", "--plan", "A")
        self.assertFalse((self.folder / taken).exists())
        record = self.records()[0]
        kept = json.loads((record / "progress.json").read_text("utf-8"))["plan"][0]["screenshots"]
        self.assertEqual(kept, [f".transparent-agent/history/{record.name}/screenshots/a.png", other])
        self.assertEqual((self.folder / kept[0]).read_bytes(), taken.encode())
        self.run_script("screenshot", str(self.picture(taken)))
        self.run_script("finish")
        self.run_script("take-over", "--agent", "B", "--record", record.name)
        self.assertEqual(self.shots(), {"A": [taken, other]})
        self.assertIn("No problems", self.run_script("check"))
        self.run_script("clear", "--record", self.records()[0].name)
        self.run_script("finish")
        self.run_script("clear")
        self.assertFalse(self.progress.parent.exists())
        self.assertTrue((self.folder / other).exists())

    def test_view_renders_the_progress_in_the_terminal_ui(self):
        self.run_script("start", "--task", "Work", "--plan", "First", "--status", "Testing")
        for command in (
            [str(SCRIPT), "view", "--workspace", str(self.folder), "--once"],
            [str(self.viewer), "--once"],
        ):
            done = subprocess.run(
                [sys.executable, *command],
                capture_output=True,
                env=self.environment,
                encoding="utf-8",
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("Work", done.stdout)
            self.assertIn("First [Testing]", done.stdout)

    def test_the_viewer_is_put_beside_the_progress_and_kept_as_the_skill_has_it(self):
        self.run_script("start", "--task", "Work")
        viewer = (SCRIPT.parent.parent / "assets" / "open-progress.py").read_bytes()
        self.assertEqual(self.viewer.read_bytes(), viewer)
        if os.name != "nt":
            self.assertTrue(os.access(self.viewer, os.X_OK))
        self.viewer.write_bytes(b"mine")
        self.assertIn("open-progress.py", self.run_script("check", code=1))
        self.run_script("update")
        self.assertEqual(self.viewer.read_bytes(), viewer)

    def extension(self, name):
        return self.progress.parent / f"progress.{name}.json"

    def test_a_plan_can_be_told_with_what_is_done_and_go_back(self):
        self.run_script("start", "--task", "Work", "--done", "A", "B", "--plan", "C", "D")
        self.assertEqual(self.states(), {"A": "done", "B": "done", "C": "current", "D": "next"})
        self.run_script("update", "--done", "A", "--plan", "B", "C", "D")
        self.assertEqual(self.states(), {"A": "done", "B": "current", "C": "next", "D": "next"})
        self.run_script("update", "--done", "--plan", "A", "--task", "Again", "--done-when", "Good")
        self.assertEqual(self.states(), {"A": "current"})
        self.assertEqual((self.read()["task"], self.read()["doneWhen"]), ("Again", "Good"))
        self.run_script("update", "--done", "A", code=1)

    def states(self):
        return {part["name"]: part["state"] for part in self.read()["plan"]}

    def test_another_agent_takes_the_work_over(self):
        self.run_script("take-over", "--agent", "Second", code=1)
        self.run_script("start", "--task", "Work", "--agent", "First", "--plan", "A", "B")
        self.run_script("decide", "Copy")
        self.run_script("wait", "Which?")
        before = self.read()
        self.assertIn("Decided: Copy", self.run_script("take-over", "--agent", "Second"))
        after = self.read()
        self.assertEqual(after.pop("agent"), "Second")
        for progress in (before, after):
            progress.pop("updatedAt")
        before.pop("agent")
        self.assertEqual(after, before)

    def test_a_workflow_shows_its_own_and_keeps_its_further_data(self):
        self.run_script("extend", "my-flow", "--title", "Mine", code=1)
        self.run_script("start", "--task", "Work")
        self.run_script("extend", "my-flow", "--title", "Mine", "--items", "one", "two")
        mine = self.extension("my-flow")
        self.assertEqual(self.read()["extensions"], ["my-flow"])
        self.assertEqual(json.loads(mine.read_text("utf-8")), {"title": "Mine", "items": ["one", "two"]})
        mine.write_text('{"title": "Mine", "level": 3}', encoding="utf-8")
        self.run_script("extend", "my-flow", "--items", "three")
        self.assertEqual(
            json.loads(mine.read_text("utf-8")), {"title": "Mine", "level": 3, "items": ["three"]}
        )
        self.run_script("extend", "my-flow", "--labelled", "Next", "four", "--labelled", "Next", "five")
        self.assertEqual(
            json.loads(mine.read_text("utf-8"))["items"],
            [{"label": "Next", "text": "four"}, {"label": "Next", "text": "five"}],
        )
        typed = [
            {"kind": "flow", "label": "Spec", "steps": [{"name": "Request", "state": "done"}, {"name": "Design", "state": "current"}]},
            {"kind": "progress", "label": "Iterations", "done": 1, "total": 3},
        ]
        self.run_script("extend", "my-flow", "--items-json", json.dumps(typed))
        self.assertEqual(json.loads(mine.read_text("utf-8"))["items"], typed)
        self.assertIn("No problems", self.run_script("check"))
        self.assertEqual(self.read()["extensions"], ["my-flow"])
        self.run_script("update", "--step", "More")
        self.assertEqual(self.read()["extensions"], ["my-flow"])
        self.assertIn("No problems", self.run_script("check"))
        for name in ("new", "My Flow", "../progress", "my.flow"):
            self.run_script("extend", name, "--items", "a line", code=1)
        opener = self.progress.parent / "open-progress.py"
        windows = self.progress.parent / "open-progress.cmd"
        self.assertEqual(set(self.progress.parent.iterdir()), {mine, self.progress, opener, windows})

    def test_the_list_and_the_files_must_agree(self):
        self.run_script("start", "--task", "Work")
        self.run_script("extend", "my-flow", "--title", "Mine")
        self.extension("my-flow").rename(self.extension("other"))
        found = self.run_script("check", code=1)
        self.assertIn("lists the extension my-flow", found)
        self.assertIn("progress.other.json is not listed", found)

    def test_extensions_end_with_the_work_unless_their_owner_keeps_them(self):
        for end in (["finish"], ["start", "--task", "Second", "--replace"]):
            self.run_script("start", "--task", "First", "--replace")
            self.run_script("extend", "shown", "--title", "Shown")
            texts = {"state": '{"title": "State", "keep": true}', "broken": "{"}
            for name, text in texts.items():
                self.extension(name).write_text(text, encoding="utf-8")
            self.assertIn("broken.json cannot be read", self.run_script("check", code=1))
            self.run_script(*end)
            if end == ["finish"]:
                self.assertTrue(self.extension("shown").exists())
                self.run_script("clear")
            self.assertFalse(self.extension("shown").exists())
            for name, text in texts.items():
                self.assertEqual(self.extension(name).read_text("utf-8"), text)
        self.assertEqual(self.read()["extensions"], ["broken", "state"])

    def test_agents_md_can_be_left_alone(self):
        self.run_script("start", "--task", "Work", "--no-section")
        self.assertFalse(self.agents.exists())
        self.assertIn("No problems", self.run_script("check"))
        self.run_script("finish")

    def test_waiting_work_does_not_go_stale(self):
        self.run_script("start", "--task", "First")
        self.run_script("wait", "Which?")
        old = {**self.read(), "updatedAt": "2020-01-01T00:00:00Z"}
        self.progress.write_text(json.dumps(old), encoding="utf-8")
        self.assertIn("No problems", self.run_script("check"))
        self.run_script("start", "--task", "Second", code=1)

    def test_other_work_is_not_replaced_unless_asked_or_stale(self):
        self.run_script("start", "--task", "First")
        self.assertIn("First", self.run_script("start", "--task", "Second", code=1))
        self.assertEqual(self.read()["task"], "First")
        self.run_script("start", "--task", "Second", "--replace")
        self.assertEqual(self.read()["task"], "Second")

        old = {**self.read(), "updatedAt": "2020-01-01T00:00:00Z"}
        self.progress.write_text(json.dumps(old), encoding="utf-8")
        self.assertIn("stale", self.run_script("check", code=1))
        self.run_script("start", "--task", "Third")
        self.assertEqual(self.read()["task"], "Third")

    def test_a_file_that_is_not_of_the_standard_is_never_touched(self):
        self.progress.parent.mkdir()
        for text in ('{"done": 3}', "[]", "{", '{"format": "mine"}'):
            self.progress.write_text(text, encoding="utf-8")
            self.run_script("start", "--task", "Work", "--replace", code=1)
            self.run_script("finish", code=1)
            self.assertEqual(self.progress.read_text(encoding="utf-8"), text)
            self.assertFalse(self.agents.exists())

    def test_clear_leaves_no_folder_behind(self):
        self.run_script("start", "--task", "Work")
        self.run_script("extend", "my-flow", "--title", "Mine")
        self.run_script("finish")
        self.run_script("clear")
        self.assertFalse(self.progress.parent.exists())

    def test_the_rest_of_agents_md_keeps_its_bytes(self):
        for text in (b"# Rules\n", b"# Rules\r\n\r\nBe kind.\r\n", "# Régles\n\n\n".encode()):
            self.agents.write_bytes(text)
            self.run_script("start", "--task", "Work")
            self.assertTrue(self.agents.read_bytes().startswith(text))
            self.run_script("finish")
            self.assertEqual(self.agents.read_bytes(), text)
            self.run_script("clear")

    def test_broken_markers_stop_the_start_before_anything_is_written(self):
        text = "<!-- ai-section:begin id=ai-progress mode=temporary -->\nmine\n"
        self.agents.write_text(text, encoding="utf-8")
        self.run_script("start", "--task", "Work", code=1)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), text)
        self.assertFalse(self.progress.exists())

    def test_git_ignores_the_progress_file_and_a_commit_of_the_section_is_found(self):
        self.git("init", "-q")
        (self.folder / "inner").mkdir()
        for where in (".", "inner"):
            self.run_script("start", "--task", "Work", "--workspace", where)
            self.git("check-ignore", "-q", f"{where}/.transparent-agent/progress.json")
            self.run_script("extend", "my-flow", "--title", "Mine", "--workspace", where)
            self.git("check-ignore", "-q", f"{where}/.transparent-agent/progress.my-flow.json")
            self.git("check-ignore", "-q", f"{where}/.transparent-agent/open-progress.py")
            self.git("check-ignore", "-q", f"{where}/.transparent-agent/open-progress.cmd")
            self.run_script("start", "--task", "Next", "--replace", "--workspace", where)
            self.git("check-ignore", "-q", f"{where}/.transparent-agent/history/any/progress.json")
            self.run_script("finish", "--workspace", where)
            self.run_script("clear", "--workspace", where)
        self.run_script("start", "--task", "Work")
        self.git("add", "AGENTS.md")
        self.assertIn("staged", self.run_script("check", code=1))

    def test_the_workspace_is_the_whole_working_tree(self):
        self.git("init", "-q")
        (self.folder / "deep").mkdir()
        done = subprocess.run(
            [sys.executable, str(SCRIPT), "start", "--task", "Work", "--agent", "Tester"],
            cwd=self.folder / "deep",
            env=self.environment,
            capture_output=True,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(self.progress.exists())

    def test_check_names_each_broken_field(self):
        self.progress.parent.mkdir()
        for broken, named in (
            ("{", "cannot be read"),
            ('{"format": 2}', "format 2"),
            ('{"format": 1, "state": "waiting", "updatedAt": "today"}', "waitingFor"),
            ('{"format": 1, "plan": [{"name": "A"}]}', "`plan`"),
        ):
            self.progress.write_text(broken, encoding="utf-8")
            self.assertIn(named, self.run_script("check", code=1))
            self.run_script("update", code=1)
            self.assertEqual(self.progress.read_text(encoding="utf-8"), broken)

    def test_the_script_accepts_exactly_the_valid_files(self):
        self.progress.parent.mkdir()
        for name, value, valid in cases.PROGRESS:
            self.progress.write_text(json.dumps(value), encoding="utf-8")
            with self.subTest(name):
                self.run_script("status", code=0 if valid else 1)

    def test_step_status_sets_updates_and_clears_on_done(self):
        out = self.run_script("start", "--task", "Work", "--plan", "First", "Second", "--status", "Analysis")
        self.assertIn("First [Analysis] (1 of 2)", out)
        self.assertEqual(self.read()["plan"][0]["status"], "Analysis")

        self.run_script("update", "--status", "Implementation")
        self.assertEqual(self.read()["plan"][0]["status"], "Implementation")

        self.run_script("update", "--next")
        plan = self.read()["plan"]
        self.assertEqual(plan[0], {"name": "First", "state": "done"})
        self.assertEqual(plan[1], {"name": "Second", "state": "current"})

        self.run_script("update", "--status", "Testing")
        self.assertEqual(self.read()["plan"][1]["status"], "Testing")

        self.run_script("finish")
        self.assertNotIn("status", self.read()["plan"][1])

    def test_the_script_accepts_exactly_the_valid_extensions(self):
        self.run_script("start", "--task", "Work")
        self.run_script("extend", "example", "--title", "Example")
        for name, value, valid in cases.EXTENSION:
            self.extension("example").write_text(json.dumps(value), encoding="utf-8")
            with self.subTest(name):
                self.run_script("check", code=0 if valid else 1)


class Rules(unittest.TestCase):
    def test_every_rule_that_is_named_exists(self):
        folder = SCRIPT.parent.parent / "references"
        known = re.findall(r"^\| ([RE]\d+) ", read(folder / "rules.md"), re.M)
        self.assertEqual(len(known), len(set(known)))
        for page in (folder / "extensions.md", folder / "review-skill.md", ROOT / "tests/review-sample/README.md"):
            self.assertLessEqual(set(re.findall(r"\b[RE]\d+\b", read(page))), set(known), page.name)

    def test_the_skill_links_only_to_what_is_installed_with_it(self):
        skill = SCRIPT.parent.parent
        for page in skill.rglob("*.md"):
            for link in re.findall(r"\]\((?!https?://|#)([^)#]+)", read(page)):
                target = (page.parent / link).resolve()
                self.assertTrue(target.exists() and target.is_relative_to(skill), f"{page.name}: {link}")


class Version(unittest.TestCase):
    def test_the_specification_and_the_changelog_name_the_same(self):
        version = re.search(r"\*\*Version:\*\* (\S+)", read("SPECIFICATION.md")).group(1)
        self.assertIn(f"## [{version}]", read("CHANGELOG.md"))
        skill = read(SCRIPT.parent.parent / "SKILL.md")
        self.assertIn(f'spec-version: "{version}"', skill)
        rules = read(SCRIPT.parent.parent / "references/rules.md")
        for text in (skill, rules):
            self.assertIn(f"blob/v{version}/SPECIFICATION.md", text)

    def test_the_skill_its_plugin_and_the_changelog_name_the_same(self):
        spec_version = re.search(r"\*\*Version:\*\* (\S+)", read("SPECIFICATION.md")).group(1)
        version = json.loads(read("plugins/transparent-agent/plugin.json"))["version"]
        self.assertIn(f'version: "{version}"', read(SCRIPT.parent.parent / "SKILL.md"))
        self.assertIn(f"## [skill-v{version}]", read("CHANGELOG.md"))
        done = subprocess.run([sys.executable, str(SCRIPT), "--version"], capture_output=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), f"transparent-agent skill {version} (spec {spec_version}, format 1)")


class Schema(unittest.TestCase):
    def test_it_accepts_exactly_the_valid_files(self):
        for kind, files in (("progress", cases.PROGRESS), ("extension", cases.EXTENSION)):
            schema = json.loads(read(f"schema/{kind}.schema.json"))
            for name, value, valid in files:
                with self.subTest(f"{kind}: {name}"):
                    self.assertEqual(matches(value, schema, schema), valid)


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def matches(value, schema, root):
    """Whether the value fits, for the few JSON Schema keywords the schema uses.

    Python has no validator of its own, and these tests need nothing installed.
    An unknown keyword fails, so that the schema cannot outgrow this silently.
    """
    types = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}
    for keyword, rule in schema.items():
        if keyword in ("$schema", "$id", "$defs", "title", "description", "format", "then", "else",
                       "minContains", "maxContains"):
            fits = True
        elif keyword == "$ref":
            fits = matches(value, root["$defs"][rule.removeprefix("#/$defs/")], root)
        elif keyword == "type":
            fits = isinstance(value, types[rule]) and isinstance(value, bool) == (rule == "boolean")
        elif keyword == "const":
            fits = value == rule
        elif keyword == "enum":
            fits = value in rule
        elif keyword == "required":
            fits = not isinstance(value, dict) or all(name in value for name in rule)
        elif keyword == "properties":
            fits = not isinstance(value, dict) or all(
                matches(value[name], inner, root) for name, inner in rule.items() if name in value
            )
        elif keyword == "items":
            fits = not isinstance(value, list) or all(matches(item, rule, root) for item in value)
        elif keyword == "contains":
            found = [matches(item, rule, root) for item in value] if isinstance(value, list) else []
            fits = schema["minContains"] <= sum(found) <= schema["maxContains"]
        elif keyword == "uniqueItems":
            fits = not isinstance(value, list) or len(set(value)) == len(value)
        elif keyword == "minItems":
            fits = not isinstance(value, list) or len(value) >= rule
        elif keyword == "maxItems":
            fits = not isinstance(value, list) or len(value) <= rule
        elif keyword == "minimum":
            fits = not isinstance(value, int) or value >= rule
        elif keyword == "pattern":
            fits = not isinstance(value, str) or re.search(rule, value) is not None
        elif keyword == "maxLength":
            fits = not isinstance(value, str) or len(value) <= rule
        elif keyword == "allOf":
            fits = all(matches(value, inner, root) for inner in rule)
        elif keyword == "anyOf":
            fits = any(matches(value, inner, root) for inner in rule)
        elif keyword == "not":
            fits = not matches(value, rule, root)
        elif keyword == "if":
            if matches(value, rule, root):
                fits = matches(value, schema["then"], root) if "then" in schema else True
            else:
                fits = matches(value, schema["else"], root) if "else" in schema else True
        else:
            raise AssertionError(f"teach this test the keyword {keyword}")
        if not fits:
            return False
    return True


if __name__ == "__main__":
    unittest.main()
