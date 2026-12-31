"""Goes through flows that a TOML file defines, as an agent does.

Run with `python -m unittest discover -s tests`.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins/transparent-agent/skills/transparent-agent/scripts/transparent_agent.py"

# Two flows over the same steps: `Quick` leaves out the design and the parts.
FLOW = """
name = "album"
title = "Photo album"
flows = ["Quick", "Careful"]
start = {Quick = "Make", default = "Design"}
checks = "checks.py"
check = ["began"]
show = ["place"]
recorded = ["seen"]

[facts]
goal = "what the album is for"
place = "the folder the album is in"

[lists]
questions = "what the user must decide"
parts = {text = "the parts of the album", plan = true}

[[step]]
name = "Design"
needs = ["goal", "parts"]
closed = ["questions"]
approve = "the design"
next = "Place"
instruction = "Design the album; use the layout guide when it has over 50 pictures."

[[step]]
name = "Place"
unless = "place"
needs = ["place"]
next = "Sketch"
instruction = "Choose the folder."

[[step]]
name = "Sketch"
stage = "Make"
each = "parts"
after = "Review"
next = "Make"
instruction = "Sketch this part."

[[step]]
name = "Make"
next = "Check"
instruction = "Make it."

[[step]]
name = "Check"
check = ["looked"]
approve = {Careful = "this part"}
next = {Quick = "Review", default = "Sketch"}
exits = {failed = "Make", rethink = {Careful = "Design"}, again = {Careful = "Sketch"}}
instruction = "Look at every page."

[[step]]
name = "Review"
approve = "the album"
exits = {more = {Careful = "Design"}, redo = "Make"}
instruction = "Show the album."
"""

CHECKS = """
import json, os, sys
state = json.load(sys.stdin)
if sys.argv[1] == "began":
    print(json.dumps({"seen": "none"}))
elif not os.path.exists("pages.txt"):
    sys.exit("no page was made")
"""


@unittest.skipIf(sys.version_info < (3, 11), "`flow` needs Python 3.11, which reads TOML")
class Flow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve() / "work"
        self.folder.mkdir()
        # The definition is a skill's, outside the workspace.
        self.definition = self.folder.parent / "flow.toml"
        self.definition.write_text(FLOW, encoding="utf-8")
        (self.folder.parent / "checks.py").write_text(CHECKS, encoding="utf-8")
        self.environment = {**os.environ, "GIT_CEILING_DIRECTORIES": str(self.folder.parent)}

    def run_script(self, *arguments, code=0):
        done = subprocess.run(
            [sys.executable, str(SCRIPT), *arguments],
            cwd=self.folder, env=self.environment, capture_output=True, encoding="utf-8",
        )
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def flow(self, *arguments, code=0):
        return self.run_script("flow", str(self.definition), *arguments, *(["--agent", "Tester"] if arguments else []), code=code)

    def begin(self, flow="Careful"):
        self.run_script("start", "--task", "Album", "--plan", "Plan it", "--agent", "Tester")
        return self.flow("start", "--flow", flow)

    def extension(self):
        return json.loads((self.folder / ".transparent-agent/progress.album.json").read_text(encoding="utf-8"))

    def state(self):
        return self.extension()["flow"]

    def progress(self):
        return json.loads((self.folder / ".transparent-agent/progress.json").read_text(encoding="utf-8"))

    def stages(self):
        return {step["name"]: step["state"] for step in self.extension()["items"][0]["steps"]}

    def to_sketch(self, *parts):
        self.begin()
        self.flow("set", "goal", "Summer")
        self.flow("set", "place", "D")
        self.flow("add", "parts", *parts)
        self.flow("approve", "yes")
        self.flow("go")

    def test_the_agent_gets_the_instruction_of_the_current_step_alone(self):
        self.assertIn("has not started", self.flow())
        said = self.begin()
        self.assertIn("use the layout guide", said)
        self.assertNotIn("Make it.", said)
        self.assertIn("Missing: `set goal`: what the album is for", said)
        self.assertEqual(self.state()["facts"], {"seen": "none"})
        # After a lost context, everything needed is printed again.
        self.flow("set", "goal", "Summer", "Winter")
        self.flow("add", "questions", "Which year?")
        said = self.flow()
        for text in ("use the layout guide", "goal: Summer | Winter", "1. [open] Which year?"):
            self.assertIn(text, said)
        self.assertIn("No problems", self.run_script("check"))

    def test_a_step_is_left_only_when_its_needs_and_approval_are_there(self):
        self.begin()
        self.assertIn("`set goal`", self.flow("go", code=1))
        self.flow("set", "goal", "Summer")
        self.flow("add", "parts", "Beach", "Hills")
        self.flow("add", "questions", "Which year?")
        self.assertIn("Which year?", self.flow("approve", "yes", code=1))
        self.flow("close", "questions", "1", "2026")
        self.assertIn("waits for the user to approve the design", self.flow("go", code=1))
        self.assertIn("own", self.flow("approve", "--help"))
        self.run_script("wait", "Is the design right?", "--agent", "Tester")
        self.flow("approve", "looks right")
        self.assertEqual(self.progress()["state"], "working")
        # What was approved changed, so it is approved no longer.
        self.assertIn("The approval is dropped", self.flow("add", "parts", "Lake"))
        self.assertIn("waits for the user", self.flow("go", code=1))
        self.flow("approve", "fine")
        self.assertIn("step Place", self.flow("go"))
        self.assertEqual([entry["text"] for entry in self.state()["log"] if entry["event"] == "approve"], ["looks right", "fine"])

    def test_a_loop_goes_through_the_list_and_forks_lead_back(self):
        self.to_sketch("Beach", "Hills")
        # The place was known, so its step was passed over.
        self.assertEqual(self.state()["step"], "Sketch")
        self.assertIn("1. Beach", self.flow())
        self.flow("go")
        self.flow("go")
        self.assertIn("no page was made", self.flow("go", code=1))
        self.assertIn("step Make", self.flow("go", "failed"))
        self.assertIn("no exit `more`", self.flow("go", "more", code=1))
        (self.folder / "pages.txt").write_text("1", encoding="utf-8")
        self.flow("go")
        self.flow("approve", "good")
        self.assertIn("2. Hills", self.flow("go"))
        self.assertEqual(self.extension()["items"][1], {"kind": "progress", "label": "Parts", "done": 1, "total": 2, "text": "Hills"})

        # Another exit back to the head of the loop stays with its part.
        self.flow("go")
        self.flow("go")
        self.flow("go", "again")
        self.assertEqual([item["state"] for item in self.state()["lists"]["parts"]], ["done", "current"])

        # Back before the loop: the part is not done, and is taken anew.
        self.flow("go")
        self.flow("go")
        self.flow("go", "rethink")
        self.assertEqual([item["state"] for item in self.state()["lists"]["parts"]], ["done", "open"])
        self.assertEqual(self.stages(), {"Design": "current", "Place": "next", "Make": "next", "Check": "next", "Review": "next"})
        self.flow("drop", "parts", "2", "too dark")
        self.flow("approve", "ok")
        self.assertIn("step Review", self.flow("go"))

    def test_the_example_of_the_guide_is_a_right_definition(self):
        guide = (SCRIPT.parent.parent / "references/flows.md").read_text(encoding="utf-8")
        self.definition.write_text(guide.split("```toml\n")[1].split("```")[0], encoding="utf-8")
        self.assertIn("The definition is fine", self.flow())

    def test_entries_keep_their_order_and_what_is_settled(self):
        self.to_sketch("Beach", "Hills")
        self.assertIn("after everything", self.flow("add", "parts", "Lake", "--at", "1", code=1))
        self.flow("add", "parts", "Lake", "--at", "2")
        self.assertEqual([item["text"] for item in self.state()["lists"]["parts"]], ["Beach", "Lake", "Hills"])
        self.assertIn("Lake", [part["name"] for part in self.progress()["plan"]])
        self.assertIn("not open", self.flow("drop", "parts", "1", "x", code=1))
        self.assertIn("the flow itself", self.flow("close", "parts", "2", "x", code=1))
        self.flow("drop", "parts", "2", "no lake")
        self.assertNotIn("Lake", [part["name"] for part in self.progress()["plan"]])
        self.assertIn("no fact `seen`", self.flow("set", "seen", "x", code=1))

    def test_a_flow_ends_before_the_work_and_can_be_reopened(self):
        self.assertIn("step Make", self.begin("Quick"))
        self.assertEqual(self.stages(), {"Make": "current", "Check": "next", "Review": "next"})
        (self.folder / "pages.txt").write_text("1", encoding="utf-8")
        self.flow("go")
        self.assertIn("step Review", self.flow("go"))
        self.assertIn("flow of album is not finished", self.run_script("finish", "--agent", "Tester", code=1))
        self.flow("approve", "nice")
        self.assertIn("finished", self.flow("go"))
        self.assertEqual(set(self.stages().values()), {"done"})
        self.assertIn("the flow is finished", self.flow("set", "goal", "x", code=1))
        self.run_script("finish", "--agent", "Tester")
        self.assertIn("No problems", self.run_script("check"))
        self.assertIn("take-over", self.flow("go", "redo", code=1))
        self.run_script("take-over", "--agent", "Tester")
        self.assertIn("step Make", self.flow("go", "redo"))
        self.assertNotIn("finishedAt", self.state())

    def test_a_flow_that_is_given_up_does_not_look_finished(self):
        self.begin()
        self.assertIn("unfinished flow", self.flow("start", "--flow", "Quick", code=1))
        self.run_script("finish", "--unfinished", "--agent", "Tester")
        self.assertIn("givenUpAt", self.state())
        self.assertNotIn("finishedAt", self.state())
        self.assertNotIn("current", self.stages().values())
        self.assertIn("No problems", self.run_script("check"))

    def test_another_flow_begins_at_its_start_and_keeps_what_was_said(self):
        self.begin()
        self.flow("set", "goal", "Summer")
        self.assertIn("step Make", self.flow("switch", "Quick"))
        self.flow("switch", "Careful")
        self.assertEqual((self.state()["step"], self.state()["facts"]["goal"]), ("Design", "Summer"))
        self.flow("add", "parts", "Beach")
        self.flow("set", "place", "D")
        self.flow("approve", "yes")
        self.flow("go")
        self.assertIn("has begun", self.flow("switch", "Quick", code=1))

    def test_a_wrong_definition_is_refused_before_the_work_starts(self):
        self.run_script("start", "--task", "Album", "--agent", "Tester")
        for right, wrong, said in (
            ('next = "Check"', 'next = "Chekc"', "unknown step `Chekc`"),
            ('approve = "the album"', 'aprove = "the album"', "unknown field `aprove`"),
            ('approve = {Careful =', 'approve = {Carefull =', "unknown flow `Carefull`"),
            ('needs = ["goal", "parts"]', 'needs = ["gaol"]', "unknown fact or list `gaol`"),
            ('next = {Quick = "Review", default = "Sketch"}', 'next = {Quick = "Review"}', "says nothing for Careful"),
            ('checks = "checks.py"', "", "`check` needs `checks`"),
            ('instruction = "Make it."', "", "`instruction` is missing"),
            ('name = "album"', 'name = "../album"', "`name` must be"),
            ("[facts]", "[facts", "cannot be read"),
        ):
            with self.subTest(said):
                self.assertIn(right, FLOW)
                self.definition.write_text(FLOW.replace(right, wrong), encoding="utf-8")
                self.assertIn(said, self.flow("start", "--flow", "Quick", code=1))
        self.assertFalse((self.folder / ".transparent-agent/progress.album.json").exists())

    def test_a_state_that_does_not_fit_the_definition_is_for_the_user_to_settle(self):
        self.begin()
        self.definition.write_text(FLOW.replace('"Design"', '"Draft"'), encoding="utf-8")
        self.assertIn("Ask the user", self.flow(code=1))
        self.assertIn("step Draft", self.flow("start", "--flow", "Careful", "--replace"))

    def test_every_action_that_writes_needs_the_name_of_the_agent(self):
        self.begin()
        for action in (["start"], ["go"], ["approve", "x"], ["set", "goal", "x"], ["add", "parts", "x"],
                       ["close", "parts", "1", "x"], ["drop", "parts", "1", "x"], ["switch", "Quick"]):
            self.assertIn(f"to `flow {action[0]}`", self.run_script("flow", str(self.definition), *action, code=1))


if __name__ == "__main__":
    unittest.main()
