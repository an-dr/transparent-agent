# Changelog

The standard and the skill have versions of their own.

## Unreleased

### Changed

- Finishing keeps the progress file: `state` becomes `finished`, with `finishedAt`, so the person can read the results, build on them, or object to a decision. Only the new `clear` command removes it, once the person agrees. `take-over` reopens finished work.
- `doneWhen` may be a list of conditions; `start --done-when` and `update --done-when` take several.
- A decision is an object with its `text`, when it was made (`at`), and the `agent` that made it; a plain line is still read.

### Added

- `.transparent-agent/progress.html`, a static page that reads the progress file beside it and updates itself: over HTTP it polls the file, and opened from disk it reads a folder the person picks once. Its plan scrolls and follows the current part until the person scrolls it. `.transparent-agent/open-progress.py` beside it, with `open-progress.cmd` to double-click on Windows, and the script's `view` command, serve `.transparent-agent/` on 127.0.0.1 and open the page, so it updates by itself with nothing to pick.

## [skill-v1.0.0] - 2026-12-16

### Added

- A skill and its Python script, which report by version 0.9.0 of the standard and check a folder against it, as an Agent Plugins package.
- `instructions.md`, the line that makes an agent use the skill.

## [0.9.0] - 2026-12-16

### Added

- The progress file `.transparent-agent/progress.json`, its extensions `.transparent-agent/progress.<name>.json`, and the temporary `AGENTS.md` section, as a specification for agents and for tools that show their work.
- JSON Schemas of the progress file and of an extension.
- `tools/watch.py`, which shows an agent's progress in a terminal.

[skill-v1.0.0]: https://github.com/an-dr/transparent-agent/releases/tag/skill-v1.0.0
[0.9.0]: https://github.com/an-dr/transparent-agent/releases/tag/v0.9.0
