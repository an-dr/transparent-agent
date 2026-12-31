# Changelog

The standard and the skill have versions of their own.

## Unreleased

### Added

- `extension <definition.yaml> set|add|show` keeps the values of a record extension. Its YAML definition says each field's type, the instruction for what to write, and the flow steps in which it is due.
- After each `go`, the engine lists the fields that were due in the step left and were not written, and the fields due in the step entered. Reminders never block a step.
- Before each command, the state files are checked against the standard and the definitions. A broken state is restored from `.transparent-agent/snapshot`, which holds the state before the last step, and the command is refused with what was undone.

## [skill-v2.1.0] - 2026-12-31

### Added

- `flow <file>` goes through a workflow that a YAML file defines: steps with an instruction each, exits that lead back, approvals, and verification commands for each system. `post_fail` routes a failed step, also to steps off the path. Its [schema](plugins/transparent-agent/skills/transparent-agent/assets/flow.schema.json) is the definition. The agent gets only the instruction of the current step. A step's `outcome` makes the agent report what it produced. PyYAML comes with the script, so nothing is installed.
- A flow is the route and the plan is that route filled in: a step's `plan` lines are written into the plan when the flow starts, `complete_plan` holds the agent until no part is TBD, and every step prints the plan and the commands to type.
- `finish` refuses while such a flow is not finished, unless the work is given up.

## [skill-v2.0.0] - 2026-12-29

### Changed

- **Breaking:** `start`, `update`, `wait`, `decide`, `extend`, and `finish` stop without `--agent`, as `take-over` did before. A new name is recorded and reported as a handover.
- **Breaking:** `finish` refuses while later steps of the plan are left. `finish --unfinished` ends work that is given up and leaves those steps visible as not done.
- `start` needs no `clear` after finished work: it moves finished, stale, and replaced work to the history instead of deleting it.
- The temporary `AGENTS.md` section requires the skill, asks for `status` after the context was summarized, and warns against committing it. `take-over` puts it back when it reopens work.
- The skill keeps the user's decisions out of `decide`, includes unchecked assumptions, and names undecided steps `[TBD: …]`.

### Added

- `history` lists earlier work; `view`, `take-over`, and `clear` accept `--record`.
- `screenshot` adds images to the current step.
- `status`, `check`, and the viewer show for how long a step has been the same.
- Numbered rules, a guide and an example for extensions, and a review, on request, of whether a skill contradicts the standard.
- `check` reports missing screenshots, committed earlier work, and an extension with a current step after the work is finished.

## [0.11.0] - 2026-12-31

### Added

- [Flows](SPECIFICATION.md#flows): a workflow as a YAML file of flows and steps, how an agent goes through it, and the state it leaves in an extension.

## [0.10.0] - 2026-12-29

*Newer than 1.0.0. The number goes back below 1.0.0, so a later release may again change any part of the standard.*

### Changed

- Starting new work moves the earlier work to `.transparent-agent/history/` instead of deleting it.
- `decisions` includes what the agent assumed without checking, and excludes what the person decided.
- Work with parts of the plan left is not finished; work that is given up keeps them as `next`.
- The temporary `AGENTS.md` section requires reporting, and says that a workflow may replace how the work is reported but not the rules.

### Added

- `stepSince`, when the current step last changed.
- `screenshots` on a part of the plan.
- `[TBD: …]` as the name of a part that is not decided yet.

## [skill-v1.1.0] - 2026-12-21

### Changed

- Updated `transparent_agent.py`, `SKILL.md`, and `agents-section.md` for version 1.0.0 of the standard: `finish` keeps finished work, `take-over` reopens it, `start --done-when` and `update --done-when` accept lists, `decide` records `{text, at, agent}`, and instructions require updating before starting each step.

### Added

- `.transparent-agent/open-progress.py` (with `open-progress.cmd` to double-click on Windows, and the script's `view` command): a standalone live terminal UI that reads `progress.json` and its extensions and updates automatically as they change.
- `clear` command to remove finished work once the user agrees.
- `--status` option on `start` and `update` for active plan step badges, and `--items-json` on `extend` for typed `flow` and `progress` extension items.

## [1.0.0] - 2026-12-21

### Changed

- Finishing keeps the progress file: `state` becomes `finished`, with `finishedAt`, so the person can read the results, build on them, or object to a decision. Only clearing removes it, once the person agrees. `take-over` reopens finished work.
- `doneWhen` may be a list of conditions.
- A decision is an object with its `text`, when it was made (`at`), and the `agent` that made it; a plain line is still read.
- Clarified that `plan` is optional and work-specific, and that agents update progress before starting a next or newly added step.

### Added

- Optional short `status` (1–3 words, e.g. `Analysis`, `Design`, `Implementation`, `Testing`, `Review`, `Documentation`, or a custom label) on active `plan` steps, cleared automatically when a step becomes `done`.
- Typed `flow` (`{kind: "flow", label?, steps}`) and `progress` (`{kind: "progress", label?, done, total, text?}`) extension items in `extension.schema.json` and `SPECIFICATION.md`.

### Removed

- `tools/watch.py`, superseded by `.transparent-agent/open-progress.py`.

## [skill-v1.0.0] - 2026-12-16

### Added

- A skill and its Python script, which report by version 0.9.0 of the standard and check a folder against it, as an Agent Plugins package.
- `instructions.md`, the line that makes an agent use the skill.

## [0.9.0] - 2026-12-16

### Added

- The progress file `.transparent-agent/progress.json`, its extensions `.transparent-agent/progress.<name>.json`, and the temporary `AGENTS.md` section, as a specification for agents and for tools that show their work.
- JSON Schemas of the progress file and of an extension.
- `tools/watch.py`, which shows an agent's progress in a terminal.

[skill-v2.1.0]: https://github.com/an-dr/transparent-agent/releases/tag/skill-v2.1.0
[skill-v2.0.0]: https://github.com/an-dr/transparent-agent/releases/tag/skill-v2.0.0
[0.11.0]: https://github.com/an-dr/transparent-agent/releases/tag/v0.11.0
[0.10.0]: https://github.com/an-dr/transparent-agent/releases/tag/v0.10.0
[skill-v1.1.0]: https://github.com/an-dr/transparent-agent/releases/tag/skill-v1.1.0
[1.0.0]: https://github.com/an-dr/transparent-agent/releases/tag/v1.0.0
[skill-v1.0.0]: https://github.com/an-dr/transparent-agent/releases/tag/skill-v1.0.0
[0.9.0]: https://github.com/an-dr/transparent-agent/releases/tag/v0.9.0
