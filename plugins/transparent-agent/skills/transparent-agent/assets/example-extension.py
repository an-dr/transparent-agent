#!/usr/bin/env python3
"""A workflow that sorts pictures by colour and shows its own stages.

An example of a reliable extension: the progress file comes first and the
extension second, so the progress is complete without it. Only at the end the
extension comes first, because finished work takes no more changes.
The pictures are made up. See ../references/extensions.md.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "transparent_agent.py"
NAME = "photo-sorter"
STAGES = ["Look", "Sort", "Review"]


class PhotoSorter:
    def __init__(self, workspace, agent):
        self.workspace = workspace
        self.agent = agent
        self.sorted = 0
        self.answer = None

    def report(self, command, *arguments):
        """Every write goes through the script, under the name of the running tool."""
        subprocess.run(
            [sys.executable, str(SCRIPT), command, *arguments,
             "--agent", self.agent, "--workspace", str(self.workspace)],
            check=True, stdout=subprocess.DEVNULL,
        )

    def extend(self, stage):
        """Builds all items anew from the state of the workflow; `stage` None is the end."""
        at = len(STAGES) if stage is None else STAGES.index(stage)
        steps = [
            {"name": name, "state": "done" if place < at else "current" if place == at else "next"}
            for place, name in enumerate(STAGES)
        ]
        items = [
            {"kind": "flow", "label": "Stages", "steps": steps},
            {"kind": "progress", "label": "Pictures", "done": self.sorted, "total": 40},
        ]
        if self.answer:
            # The user's decision: it belongs here, never into `decide`.
            items.append({"label": "You decided", "text": self.answer})
        self.report("extend", NAME, "--title", "Photo sorter", "--items-json", json.dumps(items))

    def start(self):
        # Concrete steps in the plan; the workflow's stages only in the extension.
        self.report("start", "--task", "Sort 40 wallpapers by colour",
                    "--done-when", "Every wallpaper is in the folder of its main colour",
                    "--plan", "Read the 40 wallpapers", "Copy them into colour folders", "Check for doubles")
        self.extend("Look")

    def sort(self):
        self.report("update", "--next")
        self.report("decide", "Copied instead of moved, so the originals stay")
        self.sorted = 31
        self.extend("Sort")

    def ask(self):
        self.report("wait", "Where do wallpapers without a main colour go?")

    def go_on(self, answer):
        self.answer = answer
        self.report("update", "--step", "Copying the last 9")
        self.sorted = 40
        self.extend("Sort")

    def review(self):
        self.report("update", "--next")
        self.extend("Review")

    def finish(self):
        self.extend(None)
        self.report("finish")


def main():
    parser = argparse.ArgumentParser(description="Report an example workflow with an extension.")
    parser.add_argument("--agent", required=True, help="your tool's name")
    parser.add_argument("--workspace", default=".", type=Path, help="an empty folder to report in")
    given = parser.parse_args()
    work = PhotoSorter(given.workspace, given.agent)
    work.start()
    work.sort()
    work.ask()
    work.go_on("Into a folder named mixed")
    work.review()
    work.finish()
    print(f"Done. Look at it with: {SCRIPT} view --workspace {given.workspace}")


if __name__ == "__main__":
    main()
