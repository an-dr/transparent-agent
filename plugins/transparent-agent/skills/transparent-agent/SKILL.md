---
name: transparent-agent
description: Report your work in any folder through .transparent-agent/progress.json, so that people, applications, and other agents can follow it. Use at the start of work that takes several steps or may wait for the user, in a repository or any other folder, when .transparent-agent/progress.json exists, or when AGENTS.md has an "AI work in progress" section.
metadata:
  version: "1.0.0"
---

# transparent-agent

Report your work by the [Transparent Agent standard](https://github.com/an-dr/transparent-agent/blob/main/README.md) with the script in this skill's folder; do not edit the files by hand. Skip this for a question or a one-step change, and where the folder's own instructions name another way to report progress.

```sh
python <skill>/scripts/transparent_agent.py <command>
```

Run it inside the folder you work in, or name that folder with `--workspace <folder>`.

1. **Start**, before the first change: `start --task "<the work in one line>" --done-when "<condition>" "<condition>" … --plan "<step>" "<step>" … [--status "<status>"] --agent "<your tool's name>"`. Make each plan step specific to the work (e.g. *"Design status pill menus"*, *"Fix submodule discard"*, *"Test desktop host"*), not generic phase labels. If it refuses because other work is running, ask the user which work continues: `take-over --agent "<your tool's name>"` goes on with that work and its plan, and `start … --replace` drops it for yours. Pass `--no-section` where a changed `AGENTS.md` is in the way, such as a process that needs a clean Git working tree.
2. **As a step progresses**: `update --status "<1-3 words>"` sets the current step's progress status (recommended defaults: `Analysis`, `Design`, `Implementation`, `Testing`, `Review`, `Documentation`; custom short labels allowed). **When a step is done**: `update --next` (clears its `status`). When the plan changes: `update --plan "<step>" …` with everything that is left, the current step first; to go back to a finished step, add `--done "<step>" …` with what is still done. Before a step that may take longer than ten minutes: `update --step "<what happens now>"`.
3. **When you choose something the user might have chosen otherwise**: `decide "<the choice, and why>"`; it records when, and your name. Leave routine choices out.
4. **Before asking the user** something you cannot continue without: `wait "<question>"`. After the answer: `update`.
5. **When your workflow has more to show**, such as its own stages or results: `extend <workflow-name> --title "<heading>" --items "<line>" …` replaces what it showed before. `--labelled "<label>" "<line>"`, repeated, puts lines under labels.
6. **Before you commit, and when unsure**: `check` names what breaks the standard. Fix each problem.
7. **Finish**, before you report the work as finished or abandoned: `finish`. It keeps the progress for the user to read, build on, or object to; tell them that double-clicking `.transparent-agent/open-progress.cmd` on Windows, or running `python .transparent-agent/open-progress.py`, opens it in their browser, kept up to date. `take-over` reopens finished work.
8. **Clear** only when the user agrees that the finished work may go: `clear`. Never delete the files yourself. Finished work stops a new `start`: ask the user, then `clear`, or `start … --replace`.

Put no secrets in any of these texts: other programs show them.

Without Python, follow the [specification](https://github.com/an-dr/transparent-agent/blob/main/SPECIFICATION.md) by hand.
