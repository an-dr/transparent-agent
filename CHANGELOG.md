# Changelog

The standard and the skill have versions of their own.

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

[skill-v1.1.0]: https://github.com/an-dr/transparent-agent/releases/tag/skill-v1.1.0
[1.0.0]: https://github.com/an-dr/transparent-agent/releases/tag/v1.0.0
[skill-v1.0.0]: https://github.com/an-dr/transparent-agent/releases/tag/skill-v1.0.0
[0.9.0]: https://github.com/an-dr/transparent-agent/releases/tag/v0.9.0
