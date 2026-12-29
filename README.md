# Transparent Agent

[![Checks](https://github.com/an-dr/transparent-agent/actions/workflows/checks.yml/badge.svg)](https://github.com/an-dr/transparent-agent/actions/workflows/checks.yml) [![Standard version](https://img.shields.io/github/v/tag/an-dr/transparent-agent?filter=!skill-*&label=standard)](CHANGELOG.md) [![Skill version](https://img.shields.io/github/v/tag/an-dr/transparent-agent?filter=skill-*&label=skill)](CHANGELOG.md) [![MIT license](https://img.shields.io/github/license/an-dr/transparent-agent)](LICENSE)

When an AI agent works for minutes or hours, you usually have to read its chat to know what it is doing. Transparent Agent is a standard for writing that down: the agent keeps one small file in the folder it works in, and any person, application, or other agent can read it.

It works in any folder — a code repository or a plain directory — and with any agent.

![Live terminal UI showing the task status, plan progress bar with step status badge, completion criteria, and timestamped decisions](docs/README/tui-viewer.png)

## What is recorded

While it works, the agent keeps `.transparent-agent/progress.json` up to date:

| It says                                | For example                                                                        |
| -------------------------------------- | ---------------------------------------------------------------------------------- |
| what the work is                       | Add colorful ANSI output to the logger                                             |
| when it is done                        | Log levels render in color on TTYs, honor `NO_COLOR`, and pass the formatter suite |
| the plan, and how far it is            | Design color API ✓, **Implement ANSI formatter** `[Implementation]`, Add tests     |
| what happens now                       | Wiring level-to-color mapping in `formatter.py`                                    |
| **what it waits for from you**         | Should `WARNING` use yellow or orange on 256-color terminals?                      |
| what it decided or assumed without you | Disabled color automatically when stdout is piped, so log files stay plain text    |
| when, and which agent, decided         | 2026-12-15 16:30, Claude Code                                                      |

Besides the number of the format, only the task, whether the agent works or waits, and the time of the last update are required. It is a summary for others, not the agent's memory or a log.

The agent also adds a short section to `AGENTS.md`: it tells other agents that open the folder about the work, and reminds the working agent to report when its context was summarized, in tools that load `AGENTS.md` again after that. The section says that it must not be committed. When every step is done, the agent removes the section and marks the work finished, but keeps the file: you read the results, build on them, or object to a decision. New work never deletes it either: the earlier record moves to `.transparent-agent/history/`, and you can ask the agent to list, show, or continue it. The agent deletes a record only once you agree.

**Run `python .transparent-agent/open-progress.py` (or double-click `.transparent-agent/open-progress.cmd` on Windows)** to follow the work in a live terminal UI: the agent puts this script beside the progress file, and it updates automatically as the file changes.

**The format is extensible.** A workflow or a tool with more to show, such as its own stages or results, adds a file of its own, `.transparent-agent/progress.<name>.json`, and lists it in the progress file. Every reader can display the file's title and lines, and a reader that knows the workflow can use any further data in it. See [extensions](SPECIFICATION.md#extensions).

## Try it

You need Python 3.9 or later and an AI agent that reads skills.

1. Give the agent the skill: copy the folder `plugins/transparent-agent/skills/transparent-agent/` into its skills folder, which is `~/.claude/skills/` for Claude Code. Then add this line to the instructions it always loads, such as `AGENTS.md` or `CLAUDE.md`, because an agent may not choose the skill by itself:

   ```text
   Report work of several steps with the transparent-agent skill.
   ```

2. Start the agent in a repository (such as a logging library) and ask for work in several steps, such as adding colorful ANSI output.

3. Open the live terminal UI in that repository (or double-click `.transparent-agent/open-progress.cmd` on Windows):

   ```sh
   python .transparent-agent/open-progress.py
   ```

That is it! You will see:

- What the agent is doing
- What decisions it made
- What it will do next

The viewer redraws automatically as the agent updates `progress.json`, with keyboard scrolling (`↑`/`↓`, `j`/`k`, `PgUp`/`PgDn`), section jumps (`1`–`5`, `Tab`), and a follow toggle (`f`).

## Use it

| To                                            | Take                                                                                                                                                                                 |
| --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| teach an agent the standard                   | [plugins/transparent-agent/](plugins/transparent-agent/plugin.json), an [Agent Plugins](https://agent-plugins.org/) package with a skill and its script                              |
| show progress in your application             | [what a reader does](SPECIFICATION.md#what-a-reader-does), with [open-progress.py](plugins/transparent-agent/skills/transparent-agent/assets/open-progress.py) as a reference reader |
| check the files you read or write             | the JSON Schemas of [the progress file](schema/progress.schema.json) and of [an extension](schema/extension.schema.json)                                                             |
| show more from your own workflow              | the [guide for extensions](plugins/transparent-agent/skills/transparent-agent/references/extensions.md), with an example                                                             |
| know whether a skill contradicts the standard | your agent: ask it "does this skill contradict transparent-agent?", and it [reviews the skill](plugins/transparent-agent/skills/transparent-agent/references/review-skill.md)        |
| look up a rule or a field                     | the [specification](SPECIFICATION.md)                                                                                                                                                |
| change the standard                           | [CONTRIBUTING.md](CONTRIBUTING.md)                                                                                                                                                   |

## Keep the temporary section out of Git

The agent's `check` command finds the temporary `AGENTS.md` section when it is staged. To stop it for everyone, put this into a pre-commit hook or a CI step; it prints the files that hold the section and fails:

```sh
if git grep --cached -l "ai-section:begin id=ai-progress" -- "AGENTS.md" "**/AGENTS.md"; then exit 1; fi
```

## Show that you support it

Does your product report its work by the standard, or show work that is reported this way? Mark it with this badge:

[![Supports Transparent Agent](https://img.shields.io/badge/supports-transparent_agent-2f7fd6?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiI%2BPHBhdGggZmlsbD0iI2ZmZiIgZD0iTTggMGwxLjkgNi4xTDE2IDhsLTYuMSAxLjlMOCAxNmwtMS45LTYuMUwwIDhsNi4xLTEuOXoiLz48L3N2Zz4%3D)](https://github.com/an-dr/transparent-agent)

```markdown
[![Supports Transparent Agent](https://img.shields.io/badge/supports-transparent_agent-2f7fd6?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiI%2BPHBhdGggZmlsbD0iI2ZmZiIgZD0iTTggMGwxLjkgNi4xTDE2IDhsLTYuMSAxLjlMOCAxNmwtMS45LTYuMUwwIDhsNi4xLTEuOXoiLz48L3N2Zz4%3D)](https://github.com/an-dr/transparent-agent)
```

## License

[MIT](LICENSE)
