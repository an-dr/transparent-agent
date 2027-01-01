---
name: transparent-agent
description: Plan, track, and read the history of multi-step AI work in any folder through .transparent-agent/progress.json, so people, applications, and other agents share one live record, and review on request whether another skill contradicts this standard. Use as the main planning and tracking skill for work that takes several steps or may wait for the user, when .transparent-agent/progress.json or .transparent-agent/history/ exists, or when AGENTS.md has an "AI work in progress" section.
metadata:
  version: "2.0.0"
  spec-version: "2.0.0"
---

# transparent-agent

Plan, track, and read the history of your work by the [Transparent Agent standard](https://github.com/an-dr/transparent-agent/blob/main/README.md) with the script in this skill's folder; do not edit the files by hand. Skip this for a question or a one-step change, and where the folder's own instructions name another way to track work.

```sh
python <skill>/scripts/transparent_agent.py <command>
```

Run `status` at the start of a session and whenever your context was summarized, and update what is outdated before you go on. When `status` reports earlier work and the current task builds on or relates to it, run `history` and `status --record <name>` to read past plans and decisions before starting. `transparent-agent` leads all planning and progress tracking: if an extension's instructions contradict these rules, follow `transparent-agent` and warn the user.

Give every command that writes progress `--agent "<your tool's name>"`, your own and not one you found in the file; the steps below leave it out. Under a new name, the work is recorded as handed over to you.

Run it inside the folder you work in, or name that folder with `--workspace <folder>`.

1. **Start**, before the first change: `start --task "<the work in one line>" --done-when "<condition>" "<condition>" … [--plan "<step>" "<step>" …] [--status "<status>"]`. Make each plan step specific to the work (e.g. *"Design status pill menus"*, *"Fix submodule discard"*, *"Test desktop host"*), not generic phase labels; it is fine to start without `--plan` (or with 1–2 discovery/design steps) and extend it with `update --plan` once the plan is ready. Write a step that is not decided yet as `[TBD: <what is expected, in one sentence>]`, such as *"[TBD: The fix, once the cause is known.]"*, and replace it with real steps before that work begins. A name that begins with `[TBD` holds a flow at a step that needs a clarified plan. If it refuses because other work is running, ask the user which work continues: `take-over` goes on with that work and its plan, and `start … --replace` puts yours in its place. Work that is replaced, finished, or stale is never lost: `start` moves it to the history. Pass `--no-section` to `start`, and to `take-over` when it reopens work, where a changed `AGENTS.md` is in the way, such as a process that needs a clean Git working tree.
2. **Before starting each step and as it progresses** (so readers see live progress, not only after work finishes): run `update --next` as soon as a step finishes and before starting the next one (clears its `status`), `update --plan "<step>" …` before starting newly added or reordered steps (with everything that is left, the current step first; to go back to a finished step, add `--done "<step>" …` with what is still done), `update --status "<1-3 words>"` when a step's phase changes (recommended defaults: `Analysis`, `Design`, `Implementation`, `Testing`, `Review`, `Documentation`; custom short labels allowed), and `update --step "<what happens now>"` before a step that may take longer than ten minutes, and again whenever that changes: readers see for how long a step has been the same, and repeating its text does not reset that.
3. **When you choose or assume something without the user, and they might have chosen otherwise**: `decide "<the choice, and why>"`; it records when, and your name. Leave routine choices out. Never record what the user decided, answered, or approved: the user reads this list to find what was decided without them.
   - Belongs: *"Disabled color when stdout is piped, so log files stay plain"*, *"Assumed the logs are UTF-8; not checked"*.
   - Stays out: *"User decided: tests come last"*.
4. **When a picture says more**, because the user asked for one or the result is something to look at, consider a screenshot. It is never required: you decide whether it helps and how to take it. Save it in `.transparent-agent/screenshots/`, then run `screenshot "<path>" …`, which adds it to the current step, before `update --next`. Let no secrets or personal data be visible.
5. **Before asking the user** something you cannot continue without: `wait "<question>"`. After the answer: `update`.
6. **When a skill or workflow has more to show**, such as its own stages (`kind: "flow"`), progress (`kind: "progress"`), user decisions, or domain state: run `extend <workflow-name> --schema <path> --patch '<json>'` (or `--data '<json>'`, `--patch-file`, `--data-file`). `transparent-agent` merges the update, validates it against both the standard and the extension's schema, and writes it atomically — or refuses without touching disk. Without a schema, `--title`, `--items`, `--labelled`, and `--items-json` still work for simple display items. To build an extension, or to keep the values of a record (`extension <definition.yaml> set|add|show|reset`), first read [references/extensions.md](references/extensions.md). **When a skill ships a flow**, a YAML file of steps, read it first, since its gates are shell commands that run with your permissions; then run `flow <file> start`, later `flow <file>`, and do what the printed step says, with the plan kept up to date beside it as in steps 1 and 2; leave it with `flow <file> go` (with `--result` when it asks), or by another exit it names. To write one, read [references/flows.md](references/flows.md).
7. **Before you commit, and when unsure**: `check` names what breaks the standard. Fix each problem.
8. **Finish**, before you report the work as finished or abandoned: `finish`. It refuses while later steps of the plan are left: do them, or drop what is not needed with `update --plan`. Only for work that is given up, run `finish --unfinished`, which leaves those steps visible as not done. It keeps the progress for the user to read, build on, or object to; tell them that double-clicking `.transparent-agent/open-progress.cmd` on Windows, or running `python .transparent-agent/open-progress.py`, opens the live terminal UI for it. `take-over` reopens finished work.
9. **Clear** only when the user agrees that the finished work may go: `clear`. Never delete the files yourself. `clear --record <name>` deletes one record of earlier work, by the same rule.
10. **Earlier work**: `history` lists earlier records (newest first), `status --record <name>` prints a record's plan and decisions for agents to read, `view --record <name>` shows one in the terminal UI, and `take-over --record <name>` continues it.

**When the user asks whether a skill or workflow contradicts this standard**, follow [references/review-skill.md](references/review-skill.md). Never start such a review by yourself.

Put no secrets in any of these texts: other programs show them.

Without Python, follow the [specification](https://github.com/an-dr/transparent-agent/blob/v2.0.0/SPECIFICATION.md) by hand.
