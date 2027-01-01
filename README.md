# Transparent Agent

**Shared planning, live progress tracking, and work history for AI agents and humans.**

[![Checks](https://github.com/an-dr/transparent-agent/actions/workflows/checks.yml/badge.svg)](https://github.com/an-dr/transparent-agent/actions/workflows/checks.yml) [![Standard version](https://img.shields.io/github/v/tag/an-dr/transparent-agent?filter=!skill-*&label=standard)](CHANGELOG.md) [![Skill version](https://img.shields.io/github/v/tag/an-dr/transparent-agent?filter=skill-*&label=skill)](CHANGELOG.md) [![MIT license](https://img.shields.io/github/license/an-dr/transparent-agent)](LICENSE)

When an AI agent works for minutes or hours, its plan, decisions, and history usually stay buried in one chat session. Transparent Agent gives every agent one open, structured place in the workspace — `.transparent-agent/progress.json` — to **plan work**, **track live progress**, **hand over cleanly**, and **read the history of earlier work**.

It works in any folder — a code repository or a plain directory — and with any agent.

![Live terminal UI showing the task status, plan progress bar with step status badge, completion criteria, and timestamped decisions](docs/README/tui-viewer.png)

## Why use it

- **One shared plan and live tracker** — Concrete steps, `[TBD: …]` placeholders, current step status and age, screenshots, and what blocks on a person live in one file any terminal UI, editor, or other agent can read.
- **Accountable decisions and handovers** — Every write carries the running tool's name (`--agent`), and `decisions` records only choices and assumptions the agent made without you — never buried under your own answers.
- **Readable history across sessions** — Finished, stale, and replaced tasks move to `.transparent-agent/history/` instead of being overwritten, so people and future agents can inspect past plans and decisions (`history`, `status --record <name>`) or resume them (`take-over --record <name>`).
- **Schema-validated extensions** — Any workflow skill can add its own stages, counters, or structured state by shipping a JSON Schema and submitting updates through `transparent-agent` — no custom reporting scripts required.
- **Workflows as data** — A skill can define its workflow in [one YAML file](plugins/transparent-agent/skills/transparent-agent/references/flows.md): steps with instructions, approvals, and gates. The agent gets one step at a time and cannot skip an approval.

## What is recorded

While work runs, the agent keeps `.transparent-agent/progress.json` current:

| Field                                 | Example                                                                            |
| ------------------------------------- | ---------------------------------------------------------------------------------- |
| What the work is                      | Add colorful ANSI output to the logger                                             |
| When it is done                       | Log levels render in color on TTYs, honor `NO_COLOR`, and pass the formatter suite |
| The concrete plan and current step    | Design color API ✓, **Implement ANSI formatter** `[Implementation]`, Add tests     |
| What happens right now                | Wiring level-to-color mapping in `formatter.py`                                    |
| **What waits on you**                 | Should `WARNING` use yellow or orange on 256-color terminals?                      |
| What the agent chose or assumed alone | Disabled color automatically when stdout is piped, so log files stay plain text    |
| When, and which agent, decided        | 2026-12-15 16:30, Claude Code                                                      |

Only `format`, `task`, `state`, and `updatedAt` are required. While work runs, the agent also adds a temporary reminder section to `AGENTS.md` (removed automatically on `finish`) so summarized sessions and other agents opening the folder immediately see what is in progress. Finished records stay on disk until you agree to clear them.

## Quick start

You need Python 3.9 or later and an AI agent that loads skills. That is also enough for workflows [written as a flow](plugins/transparent-agent/skills/transparent-agent/references/flows.md).

1. **Install the skill:** copy `plugins/transparent-agent/skills/transparent-agent/` into your agent's skills directory (for example `~/.claude/skills/` for Claude Code), and add one line to the instructions it always loads (`AGENTS.md` or `CLAUDE.md`):

   ```text
   Plan, track, and report multi-step work with the transparent-agent skill.
   ```

2. **Start a multi-step task** in any folder. The agent plans the work, updates progress as it moves, records its own assumptions, and pauses cleanly when it needs an answer.

3. **Follow live in the terminal** (or double-click `.transparent-agent/open-progress.cmd` on Windows):

   ```sh
   python .transparent-agent/open-progress.py
   ```

   The viewer refreshes automatically as `progress.json` updates, with keyboard scrolling (`↑`/`↓`, `j`/`k`, `PgUp`/`PgDn`), section jumps (`1`–`5`, `Tab`), a follow toggle (`f`), and history browsing (`h`, `[`/`]`, or `--record <name>`).

## Resources

| To                                             | Take                                                                                                                                                                                                      |
| ---------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| teach an agent the standard                    | [plugins/transparent-agent/](plugins/transparent-agent/plugin.json), an [Agent Plugins](https://agent-plugins.org/) package with the skill and script                                                     |
| show progress in your application              | [what a reader does](SPECIFICATION.md#what-a-reader-does), with [open-progress.py](plugins/transparent-agent/skills/transparent-agent/assets/open-progress.py) as a reference reader                      |
| validate files you read or write               | JSON Schemas for [the progress file](schema/progress.schema.json), [an extension](schema/extension.schema.json), and [a flow](plugins/transparent-agent/skills/transparent-agent/assets/flow.schema.json) |
| write a workflow as a flow file                | [Flows](SPECIFICATION.md#flows) in the specification, with a full example                                                                                                                                 |
| extend it from another skill or workflow       | [extension principles and guide](plugins/transparent-agent/skills/transparent-agent/references/extensions.md), with a prose example and schema                                                            |
| check whether a skill contradicts the standard | ask your agent *"does this skill contradict transparent-agent?"* — it follows [review-skill.md](plugins/transparent-agent/skills/transparent-agent/references/review-skill.md)                            |
| look up every rule and field                   | [SPECIFICATION.md](SPECIFICATION.md)                                                                                                                                                                      |
| contribute or change the standard              | [CONTRIBUTING.md](CONTRIBUTING.md)                                                                                                                                                                        |

## Keep the temporary section out of Git

`check` flags a staged temporary `AGENTS.md` section locally. To enforce it in a pre-commit hook or CI step:

```sh
if git grep --cached -l "ai-section:begin id=ai-progress" -- "AGENTS.md" "**/AGENTS.md"; then exit 1; fi
```

## Badge

Does your tool plan, track, or display work with Transparent Agent? Add the badge:

[![Supports Transparent Agent](https://img.shields.io/badge/supports-transparent_agent-2f7fd6?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiI%2BPHBhdGggZmlsbD0iI2ZmZiIgZD0iTTggMGwxLjkgNi4xTDE2IDhsLTYuMSAxLjlMOCAxNmwtMS45LTYuMUwwIDhsNi4xLTEuOXoiLz48L3N2Zz4%3D)](https://github.com/an-dr/transparent-agent)

```markdown
[![Supports Transparent Agent](https://img.shields.io/badge/supports-transparent_agent-2f7fd6?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiI%2BPHBhdGggZmlsbD0iI2ZmZiIgZD0iTTggMGwxLjkgNi4xTDE2IDhsLTYuMSAxLjlMOCAxNmwtMS45LTYuMUwwIDhsNi4xLTEuOXoiLz48L3N2Zz4%3D)](https://github.com/an-dr/transparent-agent)
```

## License

[MIT](LICENSE)
