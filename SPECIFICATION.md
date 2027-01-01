# Transparent Agent: specification

**Version:** 0.11.0

The version follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html). A progress file carries its `format`: 1 for every version before 2.0.0, and the first number of the version from then on. Before 1.0.0 a release may change any part; from 1.0.0 a reader of format 1 understands every file written by a 1.x version.

Work happens in a **workspace**: the folder the work is about. It may be a code repository, a folder of downloaded pictures, or any other folder. In a Git repository it is the root of the working tree; elsewhere it is the folder the person named, or else the one the agent was started in.

| Part                                    | Says                                                                         | Lives                                                |
| --------------------------------------- | ---------------------------------------------------------------------------- | ---------------------------------------------------- |
| [Progress file](#progress-file)         | what is being done now, and what waits on a person                           | until the person agrees to remove it                 |
| [Progress viewer](#progress-viewer)     | the progress file, for a person in a terminal UI                             | as long as the progress file                         |
| [Earlier work](#earlier-work)           | the work that newer work took the place of                                   | until the person agrees to remove it                 |
| [Extensions](#extensions)               | what a workflow or a tool adds to it                                         | while the work runs, or as long as their owner needs |
| [Flows](#flows)                         | the steps of a workflow, and what the agent does in each                     | in the skill or tool whose workflow it is            |
| [Temporary section](#temporary-section) | to any agent that opens the folder: work is running, and what to do about it | only while the work runs                             |

The progress file alone decides whether work is running: it is, unless `state` is `finished`. Everything in `.transparent-agent/` is about work in progress, so none of it belongs in a main branch: whoever committed an extension to a work branch takes it out before the branch is merged. The temporary section is there because agents load `AGENTS.md` by themselves and would not look for a progress file; a section left behind by mistake does not mean that work is running.

A workspace holds one piece of work at a time. Agents working in parallel use separate folders, such as separate Git working trees.

## What an agent does

An agent reports work that takes several steps or may wait for a person. It need not report a question it answers, or a change in one step.

### Start

1. Read `.transparent-agent/progress.json`. If it describes other work that is neither finished nor [stale](#what-a-reader-does), or has an error, stop and ask the person which work continues. Otherwise, or once the person agrees, move it to [earlier work](#earlier-work): starting never deletes it. If it is no progress file at all, leave it as it is and tell the person.
2. In a Git repository, add `.transparent-agent/progress.json`, `.transparent-agent/history`, `.transparent-agent/screenshots`, and `.transparent-agent/open-progress.py` (plus `open-progress.cmd`) to the exclude file, whose path `git rev-parse --git-path info/exclude` prints. This ignores them without changing a tracked file.
3. Write the progress file, and put the [progress viewer](#progress-viewer) beside it.
4. Add the [temporary section](#temporary-section) to `AGENTS.md`. Leave it out where the folder's own instructions already tell agents where to find its progress, or where a changed `AGENTS.md` is in the way, such as a process that needs a clean Git working tree.

### While working

- Rewrite the progress file before starting work on the next step or a newly added step, when a part of the plan is done or its status changes, when the plan or the state changes, when a question for the person opens or closes, and before a step expected to take longer than ten minutes — so readers see live progress rather than updates only after work finishes.
- Before asking something it cannot continue without, the agent sets `state` to `waiting` and lists the questions in `waitingFor`. Once they are answered, it sets `working` and removes `waitingFor`.
- Say in `decisions` what it chose on its own, or assumed without checking, where the person might have chosen otherwise, with when it decided and its own name. Routine choices stay out, and so does everything the person decided: their answers, instructions, and approvals never go there. This holds for a workflow that passes on decisions from its own records too.
- Write work that will come but is not decided yet as a plan part named `[TBD: <what is expected, in one sentence>]`, such as `[TBD: The fix, once the cause is known.]`. Replace it with real parts before that work begins.
- Keep `agent` true: whoever writes the file while the work runs puts its own name there, so a handover shows even when nobody announced it.
- Replace the file in one step: write a temporary file beside it, then rename it over the old one. A reader then never sees half a file.
- Put no secrets in it. Other programs show its text.
- Commit neither the progress file nor the temporary section.

### Take over

Another agent, or a new session of the same one, continues the work when the person says so, finished work included, so a person can build on it or have a decision redone. It keeps the file, puts its own name in `agent`, sets finished work back to `working` without `finishedAt`, adds the [temporary section](#temporary-section) again if it was removed, and goes on from the plan. The task, the plan, the decisions, and open questions stay as they are.

[Earlier work](#earlier-work) is taken over the same way, after its files are moved back. Finished or stale work in its place moves to earlier work first; other work stops it, as at the [start](#start).

### Finish

Work is finished when no part of the plan is `next`: do those parts, or take out what is no longer needed. Work that is given up before that ends with those parts left as `next`, and the current one set to `next` too, so the person sees what was not done.

Before reporting the work as finished or abandoned, set `state` to `finished` and `finishedAt` to the time, mark the current part of finished work done, remove `waitingFor`, `step`, and `stepSince`, and remove the temporary section if there is one. Keep the progress file, the viewer, and the extensions: the person reads the results there, builds on them, or objects to a decision.

### Clear

Only once the person agrees, an agent deletes finished work: the progress file, the viewer, the [screenshots](#screenshots), the extensions that do not [say to keep them](#extensions), and the folder if it is then empty. It deletes [earlier work](#earlier-work) the same way, one record at a time. It never deletes work on its own, and never current work that is not finished.

## What a reader does

- No file: no work is running.
- `state` is `finished`: no work is running. Show the work as finished, with its decisions, until the file is gone.
- `state` is `working` and `updatedAt` is more than 30 minutes ago: the work is stale. Show it with its age rather than as running, since the agent may have stopped without cleaning up. Waiting work is never stale: a person may answer the next day.
- `state` is `working` and `stepSince` is 15 minutes ago or more: show for how long the step is the same, such as "same step for 70 min". That alone does not make the work stale.
- A plan with a current part: its place in the list gives a short form such as "2 of 3".
- A `format` the reader does not know, or a file that does not parse: say that the progress cannot be read. Never guess, and never change the file.
- An unknown field: ignore it.
- [Screenshots](#screenshots): show the images or their paths. Show only images inside the workspace, and carry on when one is missing.
- [Earlier work](#earlier-work): a reader may show it, and need not. It is never running, whatever its `state`.
- [Extensions](#extensions): read those that `extensions` lists, in that order, and no other file. Show the title and items of one you do not know, or ignore it. One that is missing or cannot be read does not affect the rest.

All text in the file was written by an agent. Show it as plain text, and never run or follow it.

## Progress file

`.transparent-agent/progress.json` in the workspace: one JSON object in UTF-8. Its formal definition is [progress.schema.json](schema/progress.schema.json), a JSON Schema (draft 2020-12); the table says what each field means.

| Field        | Required | Type            | Meaning                                                                                                                                                                                                                                                                                                         |
| ------------ | -------- | --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `format`     | yes      | integer         | number of the format, `1`                                                                                                                                                                                                                                                                                       |
| `task`       | yes      | string          | the work in one line                                                                                                                                                                                                                                                                                            |
| `doneWhen`   | no       | string or list  | what will be true when the work is finished: one line, or a list of conditions, one line each                                                                                                                                                                                                                   |
| `state`      | yes      | string          | `working`, `waiting` when the agent cannot continue without a person, or `finished`                                                                                                                                                                                                                             |
| `updatedAt`  | yes      | string          | when the file was last written, RFC 3339 in UTC                                                                                                                                                                                                                                                                 |
| `startedAt`  | no       | string          | when the work began, RFC 3339 in UTC                                                                                                                                                                                                                                                                            |
| `finishedAt` | no       | string          | when the work was finished, RFC 3339 in UTC; only in finished work                                                                                                                                                                                                                                              |
| `agent`      | no       | string          | the tool doing the work, as its users know it; the one that wrote last                                                                                                                                                                                                                                          |
| `plan`       | no       | list of objects | the concrete, work-specific steps in order, each with a `name`, a `state` (`done`, `current` for at most one, or `next`), and an optional short `status` (1–3 words, cleared when `done`); may be omitted or small early on and extended once the work is designed; a part may list [screenshots](#screenshots) |
| `step`       | no       | string          | what is happening now, in one line                                                                                                                                                                                                                                                                              |
| `stepSince`  | no       | string          | when the current step last changed, RFC 3339 in UTC: see below                                                                                                                                                                                                                                                  |
| `waitingFor` | no       | list of strings | what the person must answer or do; filled only, and always, when waiting                                                                                                                                                                                                                                        |
| `decisions`  | no       | list            | choices and unchecked assumptions the agent made without the person, who may object to them, oldest first: see below                                                                                                                                                                                            |
| `extensions` | no       | list of strings | names of the [extensions](#extensions) to read, in the order to show them                                                                                                                                                                                                                                       |

Each decision is an object with `text`, the choice in one line, `at`, when it was made in RFC 3339 in UTC, and `agent`, who made it, as in the `agent` field. Only `text` is required. A decision may also be a plain line, as files of version 0.9.0 have it.

`stepSince` changes only when the current part of the plan, its `status`, or `step` changes, and when the work goes on after waiting. Writing the same step again leaves it as it is, unlike `updatedAt`, so a reader can tell a step that stands still from one that moves. It goes when the work is finished.

`task` and `doneWhen` carry the whole goal, at any length: an agent that takes the work over has nothing else to go by. Begin each with its main point. Neither the agent nor a tool that shows the work cuts them.

### Screenshots

A part of the plan may carry `screenshots`: a list of images that confirm its result, each a path relative to the workspace, with `/` between folders.

```json
{ "name": "Implement ANSI formatter", "state": "done", "screenshots": [".transparent-agent/screenshots/colored-levels.png"] }
```

- They are never required. The agent decides whether one helps and how to take it, for example when the person asks for one or when the result is something to look at.
- Images taken for this go into `.transparent-agent/screenshots/`, which is ignored like the progress file. A path may name another image, but never one outside the workspace.
- Other programs show them, so no secrets and no personal data may be visible.
- The images in that folder belong to the work: they move to [earlier work](#earlier-work) with it, where their paths are changed to the new place, and are deleted when it is cleared. Images elsewhere are never moved or deleted.

## Earlier work

`.transparent-agent/history/<time>/` holds one piece of work that newer work took the place of, finished or not. The name is the time it was moved, in UTC, such as `2026-12-15T16-20-00Z`, with `-2` and so on added when the name is taken.

- The folder holds the progress file, its extensions, and its [screenshots](#screenshots) under the names they had, so a reader opens it like `.transparent-agent/` itself.
- An extension with `keep` stays where it is, because it belongs to its owner. The record still lists its name.
- Nothing limits the number or the age of the records, and nothing but the person's agreement removes one.
- They are not committed, so they are lost with the folder.

## Extensions

A workflow or a tool may show more than the progress file does, such as its own name, stages, results, or the path of a page with more, or keep its own state beside it. It writes that to `.transparent-agent/progress.<name>.json` and adds the name to `extensions` in the progress file. The name is its own, in lowercase letters, digits, and hyphens, such as `photo-sorter`. The file is one JSON object in UTF-8; its formal definition is [extension.schema.json](schema/extension.schema.json).

| Field           | Required | Type    | Meaning                                                                                                                                                                                                   |
| --------------- | -------- | ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `title`         | yes      | string  | a heading for a person, in one line                                                                                                                                                                       |
| `items`         | no       | list    | entries that any reader can show under the heading: a plain line, `{label, text}`, a `flow` (`{kind: "flow", label?, steps}`), or a `progress` counter (`{kind: "progress", label?, done, total, text?}`) |
| `keep`          | no       | boolean | `true` when the file must outlive the work; its owner then deletes it                                                                                                                                     |
| any other field | no       | any     | for readers that know this extension                                                                                                                                                                      |

- Only its owner changes an extension. Others leave it as it is, except that whoever clears the work deletes every extension without `keep`, and whoever starts new work moves it to [earlier work](#earlier-work).
- Write the file before its name goes into the list. Whoever rewrites the progress file keeps the names it does not know, and whoever starts new work lists the extensions that were kept.
- Lines with the same `label` belong together, so a reader can show the label once.
- An extension repeats or replaces nothing in the progress file: a reader that knows no extension must still show the work correctly. In particular, an extension puts its own lifecycle stages in a `flow` item rather than overwriting the progress file's work-specific `plan`.
- An extension does not say that work is running; only the progress file does. When the work is finished, no `flow` in it has a `current` step: its owner writes the last state before that.
- It is not committed, unless its owner needs it to travel with a work branch, such as a state that another machine resumes.

## Flows

A flow is a workflow written as one [YAML](https://yaml.org/spec/1.1/) file: a list of steps, each with an instruction for the agent. A program that runs it shows the agent one step at a time, and lets no approval or check be skipped. The file belongs to the skill or tool whose workflow it is, not to the workspace.

```yaml
name: git-feature          # the name of the extension that holds the state
title: Feature branch      # a heading for a person

flows:
  Feature:                 # one flow: its steps, and those the person approves
    steps: [Branch, Draft PR, Implement, Review, Finalize PR, Verify CI]
    approve: [Review]
    post_fail: {Review: Implement, Verify CI: Rework}
  Quick:                   # another flow over the same steps
    steps: [Branch, Implement, Review]
    approve: [Review]

steps:
  - name: Branch
    plan: [Create the feature branch]
    verify_cmd:
      - linux: git branch --show-current | grep -q ^feature/
        macos: git branch --show-current | grep -q ^feature/
        windows: git branch --show-current | findstr /b feature/
    instruction: Create a branch named `feature/<topic>` and switch to it.

  - name: Draft PR
    plan: [Open a draft pull request]
    complete_plan: true
    verify_cmd:
      - linux: gh pr view --json isDraft --jq .isDraft | grep -q true
        macos: gh pr view --json isDraft --jq .isDraft | grep -q true
        windows: gh pr view --json isDraft --jq .isDraft | findstr true
    instruction: Push the branch and open a draft pull request with `gh pr create --draft`.

  - name: Implement
    plan: ["[TBD: The changes, once the code is read.]"]
    outcome: The feature and its tests, committed and pushed.
    verify_agent: The tests you wrote pass.
    instruction: Write the code and its tests, commit, and push.

  - name: Review
    verify_cmd: [git diff --quiet HEAD]      # everything is committed
    instruction: Show the person the diff.

  - name: Finalize PR
    plan: [Finalize the pull request]
    verify_cmd:
      - linux: gh pr view --json isDraft --jq .isDraft | grep -q false
        macos: gh pr view --json isDraft --jq .isDraft | grep -q false
        windows: gh pr view --json isDraft --jq .isDraft | findstr false
    instruction: Write the title and description, then run `gh pr ready`.

  - name: Verify CI
    plan: [Get CI green]
    verify_cmd: [gh pr checks --watch]       # waits, and fails when a check fails
    instruction: Wait for CI.

  - name: Rework                           # no flow lists it: only a failure leads here
    exits: {redesign: Implement}           # another way out of a step
    instruction: Read what CI reported, fix it, commit, and push.
```

In `Feature`, the agent goes this way:

```text
Branch ──▶ Draft PR ──▶ Implement ──▶ Review ──approved──▶ Finalize PR ──▶ Verify CI ──passes──▶ finished
                           ▲            │                                    │  ▲
                           └───failed───┘                             failed │  │ go
                                                                             ▼  │
                                                                            Rework
```

### Flow file

Its formal definition is [flow.schema.json](plugins/transparent-agent/skills/transparent-agent/assets/flow.schema.json). A field that is not listed here is an error, so that a misspelled one does not go unnoticed.

At the top of the file:

| Field   | Required | Type    | Meaning                                                           |
| ------- | -------- | ------- | ----------------------------------------------------------------- |
| `name`  | yes      | string  | the name of the [extension](#extensions) that holds the state     |
| `title` | yes      | string  | a heading for a person, in one line                               |
| `keep`  | no       | boolean | `true` when the state must outlive the work, as for any extension |
| `flows` | yes      | mapping | the flows, by name                                                |
| `steps` | yes      | list    | the steps                                                         |

In `flows.<name>`, one entry for each flow, and at least one:

| Field      | Required | Type             | Meaning                                                             |
| ---------- | -------- | ---------------- | ------------------------------------------------------------------- |
| `steps`    | no       | list of strings  | names of its steps, in order; every step of the file, when left out |
| `approve`   | no       | list of strings  | those of its steps whose result the person approves                    |
| `post_fail` | no       | mapping          | a step of the flow, and the step a failed verification of it leads to |
| `verify_cmd` | no       | list of commands | commands that must pass before the flow starts                      |

In `steps`, one entry for each step, and at least one:

| Field           | Required | Type             | Meaning                                                    |
| --------------- | -------- | ---------------- | ---------------------------------------------------------- |
| `name`          | yes      | string           | its name, unique in the file, which a person sees          |
| `instruction`   | yes      | string           | what the agent does in this step                           |
| `outcome`       | no       | string           | what must exist when the step is done                      |
| `verify_agent`  | no       | string           | how the agent confirms the outcome                         |
| `exits`         | no       | mapping          | other ways out: the name of each, and the step it leads to |
| `verify_cmd`      | no       | list of commands | commands that must pass before the agent goes on           |
| `plan`          | no       | list of strings  | what this step adds to the plan when the flow starts       |
| `complete_plan` | no       | boolean          | `true` when the agent goes on only with no part left TBD   |

A command is one line, run by every system, or a mapping of `linux`, `windows`, and `macos` to one line each. A gate with no command for the system refuses, so none is skipped unnoticed.

### Going through a flow

- **Going on** leads to the next step in the order of the flow. It is refused while a gate of the step fails, while a step that the person approves has no approval, and while the work waits for the person. Going on from the last step finishes the flow.
- **A result** is one line in which the agent says what it produced. A step with an `outcome` is not left by going on without one. It is the agent's claim, not proof; the person reads it in the extension.
- **A failure** is a `verify_cmd` that does not pass when going on, or `go --failed "<why>"` when the agent's own verification does not. With the step in `post_fail`, the flow moves to the step named there; without, going on is only refused. A named step that is none of the flow's `steps` is off the path: going on from it returns to the step that failed, which is verified again. Name a step in `post_fail` only when any failure of it calls for rework.
- **An exit** leads to the step it names and needs neither approval nor gates, so it is for going back. One whose step the flow does not have is not offered.
- **An approval** is in the person's own words, and counts for one visit of the step: coming back asks again.
- **A gate** is a command in `verify_cmd`, run by the program that runs the flow, in the workspace, by `cmd` on Windows and `sh` elsewhere, for at most 10 minutes. It gets the state as JSON on standard input. Exit code 0 passes; any other refuses, with the printed text as the reason. When it prints one JSON object, that is added to `data`. A word that starts with `./` and names a file beside the flow file means that file; any other path is the workspace's.
- **The flow is the route, the `plan` is that route filled in.** The flow holds the steps every work goes through, such as "Implement". The `plan` in the progress file says what this work does in each, such as "Draw the status bar". When a flow with `plan` lines starts, they replace the parts of the plan that are not done, and finished parts stay. The agent replaces each `[TBD: ...]` with real steps as soon as it knows them, and cannot leave a step with `complete_plan` while one is left. A flow does not go to another step while the plan has no current part.
- **The rest of the progress file is untouched**, such as questions and decisions. The work is finished only after the flow, unless it is given up.

### Records

An extension may define its records in YAML instead of writing JSON. The definition names each field, and the agent writes the values with `extension <definition> set|add|show`:

```yaml
name: notebook
title: Lab notebook
keep: true
fields:
  request:
    type: text                    # one value, replaced by each set
    instruction: The goal of the request, in the user's words. One line.
    due: [Request]                # the steps of the flow in which it is asked for
  results:
    type: log                     # lines, only added
    instruction: What was measured, with the command. One line each.
    due: [Implement, Verify]
```

- **Reminders, not blocks:** after each step the engine lists the fields due in the step left and not written since it began, and the fields due in the step it enters. `go` is never refused for a field.
- **Restore:** before each command the state is checked. A broken state is replaced by `.transparent-agent/snapshot`, the state before the last step, and the command is refused with what was undone. A value written after that step began is undone with it.
- The values appear in the extension's `items`, so every reader shows them.

### State of a flow

The [extension](#extensions) named by `name` shows the steps to any reader as a `flow` item, and holds the state in its field `flow`:

| Field        | Required | Type   | Meaning                                                                                                             |
| ------------ | -------- | ------ | ------------------------------------------------------------------------------------------------------------------- |
| `name`       | yes      | string | the flow that runs, such as `Feature`                                                                               |
| `step`       | yes      | string | the step the agent is in, or the last one                                                                           |
| `return`     | no       | string | the step that an off-path one returns to                                                                            |
| `approval`   | no       | string | the words that approved this step, until the agent leaves it                                                        |
| `data`       | yes      | object | what the gates printed                                                                                              |
| `log`        | yes      | list   | what happened, oldest first: `{at, agent, step, event, text}`, with the `event` `start`, `go`, `failed`, `result`, `approve`, or `note` |
| `finishedAt` | no       | string | when the flow was finished, in RFC 3339 in UTC                                                                      |
| `givenUpAt`  | no       | string | when the work was given up with the flow unfinished                                                                 |

The state never holds the path of the flow file: whoever goes on with the flow names the file again, so work can move to another machine, and no command is run because a state file says so. A flow file runs commands, so it is trusted as a script is.

The skill runs flows with `transparent_agent.py flow`; its [guide](plugins/transparent-agent/skills/transparent-agent/references/flows.md) has the commands.

## Progress viewer

`.transparent-agent/open-progress.py` beside the progress file (with `open-progress.cmd` on Windows): one standalone Python terminal UI, [open-progress.py](plugins/transparent-agent/skills/transparent-agent/assets/open-progress.py), that shows the progress file to a person and updates automatically as it changes.

- Run `python .transparent-agent/open-progress.py`, double-click `.transparent-agent/open-progress.cmd` on Windows, or run `transparent_agent.py view`.
- It follows [What a reader does](#what-a-reader-does) and never writes.
- An agent puts it in place at the start, and replaces it only with a newer copy of the same script. It is not committed.

## Temporary section

The last section of `AGENTS.md` in the workspace, unless it is [left out](#start), with exactly the text of [agents-section.md](plugins/transparent-agent/skills/transparent-agent/assets/agents-section.md), markers included. If the file does not exist, create it.

It requires the agent that does the work to report it, and brings that rule back when the agent's context was summarized, in tools that load `AGENTS.md` again after that. An extension named in `extensions` adds to what is reported through `transparent-agent`, and never overrides the rules of this standard.

The markers are part of the standard: tools find, replace, and remove the section by its `id`. Removing the section leaves the rest of the file unchanged, and deletes the file if nothing else is in it.

## Limits

- The standard carries a summary, not an agent's full state. What an agent needs to resume its work stays in a file of its own, such as an [extension](#extensions) it keeps.
- There is little history: each write replaces the last, except for the decisions, which keep when and by whom each was made. [Earlier work](#earlier-work) keeps only the last state of each piece.
- Progress is only as true as the agent's last write. A reader can detect silence, not a wrong statement.
