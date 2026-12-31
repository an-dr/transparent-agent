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

FLOW = """
name = "album"
title = "Photo album"
script = "checks.py"

[flows.Quick]
steps = ["Make", "Review"]
approve = ["Review"]
check = ["began"]

[flows.Careful]
approve = ["Design", "Review"]

[[step]]
name = "Design"
instruction = "Use the layout guide for over 50 pictures."

[[step]]
name = "Make"
check = ["made"]
exits = {rethink = "Design"}
instruction = "Make the pages."

[[step]]
name = "Review"
exits = {redo = "Make"}
instruction = "Show the album."
"""

CHECKS = """
import json, os, sys
state = json.load(sys.stdin)
if sys.argv[1] == "began":
    print(json.dumps({"seen": state["name"]}))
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
        self.run_script("start", "--task", "Album", "--plan", "Sort pictures", "Print", "--agent", "Tester")
        return self.flow("start", "--flow", flow)

    def extension(self):
        return json.loads((self.folder / ".transparent-agent/progress.album.json").read_text(encoding="utf-8"))

    def stages(self):
        return {step["name"]: step["state"] for step in self.extension()["items"][0]["steps"]}

    def make_pages(self):
        (self.folder / "pages.txt").write_text("1", encoding="utf-8")

    def test_the_agent_goes_from_step_to_step_and_sees_one_at_a_time(self):
        self.assertIn("no flow has started", self.flow())
        said = self.begin()
        self.assertIn("layout guide", said)
        self.assertNotIn("Make the pages", said)
        self.assertIn("has not approved `Design`", self.flow("go", code=1))
        self.run_script("wait", "Is the design right?", "--agent", "Tester")
        self.assertIn("waits for the user", self.flow("go", code=1))
        self.flow("approve", "looks right")
        self.assertIn("step Make", self.flow("go"))
        self.assertEqual(self.stages(), {"Design": "done", "Make": "current", "Review": "next"})
        self.assertIn("no page was made", self.flow("go", code=1))
        self.make_pages()
        self.assertIn("step Review", self.flow("go"))
        self.flow("approve", "nice")
        self.assertIn("finished", self.flow("go"))
        self.assertEqual(set(self.stages().values()), {"done"})
        self.assertIn("No problems", self.run_script("check"))

    def test_an_exit_leads_back_and_an_approval_counts_once(self):
        self.begin()
        self.flow("approve", "yes")
        self.assertIn("waits for no approval", self.flow("approve", "again", code=1))
        self.flow("go")
        self.assertIn("no exit `redo`", self.flow("go", "redo", code=1))
        self.assertIn("step Design", self.flow("go", "rethink"))
        self.assertIn("has not approved", self.flow("go", code=1))

    def test_the_route_becomes_the_plan_and_must_be_known_before_building(self):
        text = FLOW.replace('name = "Design"\n', 'name = "Design"\nplan = ["Look at the pictures"]\ncomplete_plan = true\n')
        text = text.replace('name = "Make"\n', 'name = "Make"\nplan = ["[TBD: The pages.]"]\n')
        self.definition.write_text(text, encoding="utf-8")
        self.run_script("start", "--task", "Album", "--agent", "Tester")
        said = self.flow("start", "--flow", "Careful")
        self.assertIn("1. [current] Look at the pictures", said)
        self.assertIn("2. [next] [TBD: The pages.]", said)
        self.assertIn('update --next --agent "Tester"', said)
        self.flow("approve", "fine")
        self.assertIn("every part is known", self.flow("go", code=1))
        self.run_script("update", "--plan", "Look at the pictures", "Page one", "Page two", "--agent", "Tester")
        self.assertIn("step Make", self.flow("go"))

    def test_a_flow_adds_to_the_plan_and_never_replaces_it(self):
        self.run_script("start", "--task", "Album", "--agent", "Tester")
        self.assertIn("the plan has no current part", self.flow("start", "--flow", "Quick", code=1))
        self.run_script("update", "--plan", "Sort pictures", "Print", "--agent", "Tester")
        self.assertIn("1. [current] Sort pictures", self.flow("start", "--flow", "Quick"))
        self.make_pages()
        self.run_script("update", "--next", "--agent", "Tester")
        self.run_script("update", "--next", "--agent", "Tester")
        self.assertIn("the plan has no current part", self.flow("go", code=1))
        self.run_script("update", "--plan", "Show it", "--agent", "Tester")
        self.assertIn("3. [current] Show it", self.flow("go"))
        plan = json.loads((self.folder / ".transparent-agent/progress.json").read_text(encoding="utf-8"))["plan"]
        self.assertEqual([part["name"] for part in plan], ["Sort pictures", "Print", "Show it"])

    def test_a_flow_has_only_its_own_steps_and_exits(self):
        said = self.begin("Quick")
        self.assertIn("step Make", said)
        self.assertNotIn("rethink", said)
        self.assertEqual(self.stages(), {"Make": "current", "Review": "next"})
        self.assertEqual(self.extension()["flow"]["data"], {"seen": "Quick"})

    def test_notes_and_approvals_are_shown_after_a_lost_context(self):
        self.begin()
        self.flow("note", "The user wants 2026", "No beach")
        self.flow("approve", "looks right")
        said = self.flow()
        for text in ("layout guide", "Design: The user wants 2026", "No beach", "the user approved: looks right"):
            self.assertIn(text, said)
        # Another flow keeps what was noted, but no approval.
        self.assertIn("unfinished flow", self.flow("start", "--flow", "Quick", code=1))
        self.flow("start", "--flow", "Quick", "--replace")
        self.assertIn("No beach", self.flow())
        self.assertNotIn("looks right", self.flow())

    def test_the_work_ends_after_its_flow_and_can_be_reopened(self):
        self.begin("Quick")
        self.make_pages()
        self.run_script("update", "--next", "--agent", "Tester")
        self.assertIn("flow of album is not finished", self.run_script("finish", "--agent", "Tester", code=1))
        self.flow("go")
        self.flow("approve", "nice")
        self.flow("go")
        self.run_script("finish", "--agent", "Tester")
        self.assertIn("take-over", self.flow("go", "redo", code=1))
        self.run_script("take-over", "--agent", "Tester")
        # Reopened work says what it does next, as any other.
        self.assertIn("the plan has no current part", self.flow("go", "redo", code=1))
        self.run_script("update", "--plan", "Print again", "--agent", "Tester")
        self.assertIn("step Make", self.flow("go", "redo"))
        self.assertNotIn("finishedAt", self.extension()["flow"])

    def test_a_flow_that_is_given_up_does_not_look_finished(self):
        self.begin()
        self.run_script("finish", "--unfinished", "--agent", "Tester")
        self.assertNotIn("finishedAt", self.extension()["flow"])
        self.assertNotIn("current", self.stages().values())
        self.assertIn("No problems", self.run_script("check"))

    def test_a_wrong_file_is_refused_before_the_work_starts(self):
        self.run_script("start", "--task", "Album", "--plan", "Sort pictures", "Print", "--agent", "Tester")
        for right, wrong, said in (
            ('steps = ["Make", "Review"]', 'steps = ["Mkae"]', "unknown step `Mkae`"),
            ('approve = ["Review"]', 'approve = ["Design"]', "none of its steps"),
            ('redo = "Make"', 'redo = "Mkae"', "unknown step `Mkae`"),
            ('exits = {redo', 'exit = {redo', "unexpected field 'exit'"),
            ('instruction = "Make the pages."', "", "missing required field 'instruction'"),
            ('script = "checks.py"', "", "`check` needs `script`"),
            ('name = "Review"', 'name = "Make"', "two steps are named `Make`"),
            ("[flows.Quick]", "[flows.Quick", "cannot be read"),
        ):
            with self.subTest(said):
                self.assertIn(right, FLOW)
                self.definition.write_text(FLOW.replace(right, wrong), encoding="utf-8")
                self.assertIn(said, self.flow("start", "--flow", "Careful", code=1))
        self.assertFalse((self.folder / ".transparent-agent/progress.album.json").exists())

    def test_a_state_that_does_not_fit_the_file_is_for_the_user_to_settle(self):
        self.begin()
        self.definition.write_text(FLOW.replace('"Design"', '"Draft"'), encoding="utf-8")
        self.assertIn("Ask the user", self.flow(code=1))
        self.assertIn("step Draft", self.flow("start", "--flow", "Careful", "--replace"))

    def test_the_guide_shows_a_right_file_and_every_field(self):
        guide = (SCRIPT.parent.parent / "references/flows.md").read_text(encoding="utf-8")
        self.definition.write_text(guide.split("```toml\n")[1].split("```")[0], encoding="utf-8")
        self.assertIn("Its flows: Album", self.flow())
        schema = json.loads((SCRIPT.parent.parent / "assets/flow.schema.json").read_text(encoding="utf-8"))
        tables = guide.split("## All fields")[1].split("## Several")[0].split("| Field ")[1:]
        for table, fields in zip(tables, (schema, schema["$defs"]["flow"], schema["$defs"]["step"])):
            shown = {line.split("`")[1] for line in table.splitlines() if line.startswith("| `")}
            self.assertEqual(shown, set(fields["properties"]) - {"flows", "step"})

    def test_the_specification_shows_a_right_file_and_every_field(self):
        section = (ROOT / "SPECIFICATION.md").read_text(encoding="utf-8").split("## Flows")[1].split("\n## ")[0]
        self.definition.write_text(section.split("```toml\n")[1].split("```")[0], encoding="utf-8")
        self.assertIn("Its flows: Quick, Careful", self.flow())
        schema = json.loads((SCRIPT.parent.parent / "assets/flow.schema.json").read_text(encoding="utf-8"))
        tables = section.split("| Field ")[1:4]
        for table, fields in zip(tables, (schema, schema["$defs"]["flow"], schema["$defs"]["step"])):
            shown = {line.split("`")[1]: "| yes" in line for line in table.splitlines() if line.startswith("| `")}
            required = fields.get("required", [])
            self.assertEqual(shown, {name: name in required for name in fields["properties"] if name not in ("flows", "step")})

    def test_every_action_that_writes_needs_the_name_of_the_agent(self):
        self.begin()
        for action in (["start"], ["go"], ["approve", "x"], ["note", "x"]):
            self.assertIn(f"to `flow {action[0]}`", self.run_script("flow", str(self.definition), *action, code=1))


if __name__ == "__main__":
    unittest.main()
