"""Goes through flows that a YAML file defines, as an agent does.

Run with `python -m unittest discover -s tests`.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from environment import isolated

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins/transparent-agent/skills/transparent-agent/scripts/transparent_agent.py"

GATE = "{linux: python3 ./checks.py %s, macos: python3 ./checks.py %s, windows: python ./checks.py %s}"

FLOW = """
name: album
title: Photo album

flows:
  Quick:
    steps: [Make, Review]
    approve: [Review]
    verify_cmd: [BEGAN]
  Careful:
    steps: [Design, Make, Review]
    approve: [Design, Review]

steps:
  - name: Design
    instruction: Use the layout guide for over 50 pictures.
  - name: Make
    verify_cmd: [MADE]
    on_fail: _AGENT_INPUT_
    instruction: Make the pages.
  - name: Review
    on_fail: Make
    instruction: Show the album.
""".replace("BEGAN", GATE % (("began",) * 3)).replace("MADE", GATE % (("made",) * 3))

NOTEBOOK = """
name: album-notes
title: Album notes
keep: true
fields:
  pages:
    type: text
    instruction: The pages made, in one line.
    due: [Make]
  picks:
    type: log
    instruction: The pictures chosen, one line.
    due: [Design]
"""

CHECKS = """
import json, os, sys
state = json.load(sys.stdin)
if sys.argv[1] == "began":
    print(json.dumps({"seen": state["name"]}))
elif not os.path.exists("pages.txt"):
    sys.exit("no page was made")
"""


class Flow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve() / "work"
        self.folder.mkdir()
        # The definition is a skill's, outside the workspace.
        self.definition = self.folder.parent / "flow.yaml"
        self.definition.write_text(FLOW, encoding="utf-8")
        (self.folder.parent / "checks.py").write_text(CHECKS, encoding="utf-8")
        self.environment = isolated(self.folder)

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

    def test_the_agent_may_move_back_and_an_approval_counts_once(self):
        self.begin()
        self.flow("approve", "yes")
        self.assertIn("waits for no approval", self.flow("approve", "again", code=1))
        self.flow("go")
        self.assertIn("does not let you move", self.flow("go", "--to", "Design", "--reason", "no", code=1))
        self.assertIn("move back with", self.flow("go", code=1))
        self.assertIn("does not let you move", self.flow("go", "--to", "Review", "--reason", "no", code=1))
        self.assertIn("step Design", self.flow("go", "--to", "Design", "--reason", "the layout is wrong"))
        self.assertIn("has not approved", self.flow("go", code=1))

    def test_a_failure_leads_to_its_target_and_an_off_path_step_returns(self):
        text = FLOW.replace("    on_fail: _AGENT_INPUT_\n", "    on_fail: Mend\n")
        text += "  - name: Mend\n    instruction: Mend the pages.\n    on_fail: _USER_INPUT_\n"
        self.definition.write_text(text, encoding="utf-8")
        self.begin()
        self.flow("approve", "fine")
        self.flow("go")
        said = self.flow("go", code=1)
        self.assertIn("no page was made", said)
        self.assertIn("step Mend", said)
        self.assertEqual(self.stages(), {"Design": "done", "Mend": "current", "Make": "next", "Review": "next"})
        self.assertIn("step Make", self.flow("go"))
        self.make_pages()
        self.flow("go")
        self.assertIn("You are now in Make", self.flow("go", "--failed", "a page is crooked", code=1))
        self.assertIn("step Review", self.flow("go"))

    def test_user_input_stops_the_work_until_the_user_chose(self):
        text = FLOW.replace("    on_fail: _AGENT_INPUT_\n", "    on_fail: _USER_INPUT_\n")
        self.definition.write_text(text, encoding="utf-8")
        self.begin()
        self.flow("approve", "fine")
        self.flow("go")
        self.assertIn("Ask the user", self.flow("go", code=1))
        self.assertIn("waits for the user", self.flow("go", code=1))
        self.run_script("update", "--agent", "Tester")
        self.assertIn("step Review", self.flow("go", "--to", "Review", "--reason", "skip it"))

    def test_an_outcome_asks_for_a_result_and_a_person_sees_it(self):
        text = FLOW.replace("- name: Design\n", "- name: Design\n    outcome: A design.\n    verify_agent: Read it again.\n")
        self.definition.write_text(text, encoding="utf-8")
        said = self.begin()
        self.assertIn("A design.", said)
        self.assertIn("Read it again.", said)
        self.flow("approve", "fine")
        self.assertIn("--result", self.flow("go", code=1))
        self.flow("go", "--result", "Three pages drawn")
        self.assertIn({"label": "Design", "text": "Three pages drawn"}, self.extension()["items"])
        self.assertIn("result: Three pages drawn", self.flow())

    def test_the_route_becomes_the_plan_and_must_be_known_before_building(self):
        text = FLOW.replace("- name: Design\n", "- name: Design\n    plan_entries: [Look at the pictures]\n    require_clarified_plan: true\n")
        text = text.replace("- name: Make\n", '- name: Make\n    plan_entries:\n      - name: The pages\n        need_clarification: true\n')
        self.definition.write_text(text, encoding="utf-8")
        self.run_script("start", "--task", "Album", "--agent", "Tester")
        said = self.flow("start", "--flow", "Careful")
        self.assertIn("1. [current] Look at the pictures", said)
        self.assertIn("2. [next] The pages (needs clarification)", said)
        self.assertIn('update --next --agent "Tester"', said)
        self.flow("approve", "fine")
        self.assertIn("clarified plan", self.flow("go", code=1))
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

    def test_a_flow_has_only_its_own_steps(self):
        said = self.begin("Quick")
        self.assertIn("step Make", said)
        self.assertNotIn("Design", said)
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
        self.assertIn("take-over", self.flow("go", "--to", "Make", "--reason", "again", code=1))
        self.run_script("take-over", "--agent", "Tester")
        # Reopened work says what it does next, as any other.
        self.assertIn("the plan has no current part", self.flow("go", "--to", "Make", "--reason", "again", code=1))
        self.run_script("update", "--plan", "Print again", "--agent", "Tester")
        self.assertIn("step Make", self.flow("go", "--to", "Make", "--reason", "again"))
        self.assertNotIn("finishedAt", self.extension()["flow"])

    def test_a_flow_that_is_given_up_does_not_look_finished(self):
        self.begin()
        self.run_script("finish", "--unfinished", "--agent", "Tester")
        self.assertNotIn("finishedAt", self.extension()["flow"])
        self.assertNotIn("current", self.stages().values())
        self.assertIn("No problems", self.run_script("check"))

    def notebook(self):
        path = self.folder.parent / "notebook.yaml"
        path.write_text(NOTEBOOK, encoding="utf-8")
        return str(path)

    def test_a_record_is_reminded_after_its_step_and_checked_before_each_step(self):
        notebook = self.notebook()
        self.begin()
        self.assertIn("picks: nothing yet", self.run_script("extension", notebook, "show", "--agent", "Tester"))
        self.assertIn("is a log", self.run_script("extension", notebook, "set", "picks", "one", "--agent", "Tester", code=1))
        self.flow("approve", "fine")
        said = self.flow("go")
        self.assertIn("Still due for Design; not blocked, write it now:", said)
        self.assertIn("picks: The pictures chosen, one line.", said)
        self.run_script("extension", notebook, "add", "picks", "IMG_1 for the cover", "--agent", "Tester")
        self.assertIn("step Make", self.flow())
        self.run_script("extension", notebook, "set", "pages", "Three pages", "--agent", "Tester")
        # An agent that breaks the state file by hand: the next command restores that file.
        file = self.folder / ".transparent-agent/progress.album-notes.json"
        broken = json.loads(file.read_text(encoding="utf-8"))
        broken["values"]["pages"] = "a bare string"
        file.write_text(json.dumps(broken), encoding="utf-8")
        said = self.flow("go", code=1)
        self.assertIn("was restored to what this script last wrote", said)
        # Only the broken file goes back: the flow and the other values stay.
        self.assertEqual(sorted(self.extension_of("album-notes")["values"]), ["pages", "picks"])
        self.assertIn("step Make", self.flow())

    def extension_of(self, name):
        return json.loads((self.folder / f".transparent-agent/progress.{name}.json").read_text(encoding="utf-8"))

    def test_a_wrong_file_is_refused_before_the_work_starts(self):
        self.run_script("start", "--task", "Album", "--plan", "Sort pictures", "Print", "--agent", "Tester")
        for right, wrong, said in (
            ("steps: [Make, Review]", "steps: [Mkae]", "unknown step `Mkae`"),
            ("approve: [Review]", "approve: [Design]", "none of its steps"),
            ("on_fail: Make", "on_fail: Mkae", "unknown step `Mkae`"),
            ("on_fail: Make", "exit: Make", "unexpected field 'exit'"),
            ("    instruction: Make the pages.\n", "", "missing required field 'instruction'"),
            ("macos: python3 ./checks.py began", "mac: python3 ./checks.py began", "does not match any allowed schema"),
            ("name: Review", "name: Make", "two steps are named `Make`"),
            ("steps: [Make, Review]", "steps: [Make, Review", "cannot be read"),
        ):
            with self.subTest(said):
                self.assertIn(right, FLOW)
                self.definition.write_text(FLOW.replace(right, wrong), encoding="utf-8")
                self.assertIn(said, self.flow("start", "--flow", "Careful", code=1))
        self.assertFalse((self.folder / ".transparent-agent/progress.album.json").exists())

    def test_a_state_that_does_not_fit_the_file_is_for_the_user_to_settle(self):
        self.begin()
        self.definition.write_text(FLOW.replace("Design", "Draft"), encoding="utf-8")
        self.assertIn("Ask the user", self.flow(code=1))
        self.assertIn("step Draft", self.flow("start", "--flow", "Careful", "--replace"))

    def test_the_guide_shows_a_right_file_and_every_field(self):
        guide = (SCRIPT.parent.parent / "references/flows.md").read_text(encoding="utf-8")
        self.definition.write_text(guide.split("```yaml\n")[1].split("```")[0], encoding="utf-8")
        self.assertIn("Its flows: Feature", self.flow())
        schema = json.loads((SCRIPT.parent.parent / "assets/flow.schema.json").read_text(encoding="utf-8"))
        tables = guide.split("## All fields")[1].split("## Several")[0].split("| Field ")[1:]
        for table, fields in zip(tables, (schema, schema["$defs"]["flow"], schema["$defs"]["step"])):
            shown = {line.split("`")[1] for line in table.splitlines() if line.startswith("| `")}
            self.assertEqual(shown, set(fields["properties"]))

    def test_the_specification_shows_a_right_file_and_every_field(self):
        section = (ROOT / "SPECIFICATION.md").read_text(encoding="utf-8").split("## Flows")[1].split("\n## ")[0]
        self.definition.write_text(section.split("```yaml\n")[1].split("```")[0], encoding="utf-8")
        self.assertIn("Its flows: Feature, Quick", self.flow())
        schema = json.loads((SCRIPT.parent.parent / "assets/flow.schema.json").read_text(encoding="utf-8"))
        tables = section.split("| Field ")[1:4]
        for table, fields in zip(tables, (schema, schema["$defs"]["flow"], schema["$defs"]["step"])):
            shown = {line.split("`")[1]: "| yes" in line for line in table.splitlines() if line.startswith("| `")}
            required = fields.get("required", [])
            self.assertEqual(shown, {name: name in required for name in fields["properties"]})

    def test_every_action_that_writes_needs_the_name_of_the_agent(self):
        self.begin()
        for action in (["start"], ["go"], ["approve", "x"], ["note", "x"]):
            self.assertIn(f"to `flow {action[0]}`", self.run_script("flow", str(self.definition), *action, code=1))


if __name__ == "__main__":
    unittest.main()
