# Transparent Agent

[![Checks](https://github.com/an-dr/transparent-agent/actions/workflows/checks.yml/badge.svg)](https://github.com/an-dr/transparent-agent/actions/workflows/checks.yml) [![Standard version](https://img.shields.io/github/v/tag/an-dr/transparent-agent?filter=!skill-*&label=standard)](CHANGELOG.md) [![Skill version](https://img.shields.io/github/v/tag/an-dr/transparent-agent?filter=skill-*&label=skill)](CHANGELOG.md) [![MIT license](https://img.shields.io/github/license/an-dr/transparent-agent)](LICENSE)

When an AI agent works for minutes or hours, you usually have to read its chat to know what it is doing. Transparent Agent is a standard for writing that down: the agent keeps one small file in the folder it works in, and any person, application, or other agent can read it.

It works in any folder, a code repository or a folder of pictures, and with any agent.

## What is recorded

While it works, the agent keeps `.transparent-agent/progress.json` up to date:

| It says                        | For example                                              |
| ------------------------------ | -------------------------------------------------------- |
| what the work is               | Sort the pictures by colour                              |
| when it is done                | Every picture is in a folder named after its main colour |
| the plan, and how far it is    | Read the pictures ✓, **Sort them**, Remove duplicates    |
| what happens now               | 120 of 400 pictures                                      |
| **what it waits for from you** | Where do pictures without a main colour go?              |
| what it decided on its own     | Copying instead of moving, so the originals stay         |
| when, and which agent, decided | 2026-12-15 16:30, Claude Code                            |

Besides the number of the format, only the task, whether the agent works or waits, and the time of the last update are required. It is a summary for others, not the agent's memory or a log.

The agent also adds a short section to `AGENTS.md`, so that other agents that open the folder know about the work. When the work ends, it removes the section and marks the work finished, but keeps the file: you read the results, build on them, or object to a decision. It deletes the file only once you agree.

**Open `.transparent-agent/progress.html` in a browser** to follow the work: the agent puts this page beside the progress file, and it updates by itself as the file changes. The easiest way is to double-click `.transparent-agent/open-progress.cmd` on Windows, or run `python .transparent-agent/open-progress.py`: it serves the page on this computer only and opens it. Opened from disk instead, it asks you once to pick the `.transparent-agent` folder.

**The format is extensible.** A workflow or a tool with more to show, such as its own stages or results, adds a file of its own, `.transparent-agent/progress.<name>.json`, and lists it in the progress file. Every reader can display the file's title and lines, and a reader that knows the workflow can use any further data in it. See [extensions](SPECIFICATION.md#extensions).

**The standard is below version 1.0.0**, so a release may still change any part of it.

## Try it

You need Python 3.9 or later and an AI agent that reads skills.

1. Give the agent the skill: copy the folder `plugins/transparent-agent/skills/transparent-agent/` into its skills folder, which is `~/.claude/skills/` for Claude Code. Then add this line to the instructions it always loads, such as `AGENTS.md` or `CLAUDE.md`, because an agent may not choose the skill by itself:

   ```text
   Report work of several steps with the transparent-agent skill.
   ```

2. Watch a folder in a terminal:

   ```sh
   python tools/watch.py ~/Pictures
   ```

3. Start the agent in that folder and ask for work in several steps, such as sorting the pictures by colour.

The watcher prints the progress each time the agent changes it:

```text
01:08:13 ─────────────────────────────────────────────────────────────
Claude Code: Sort the pictures by colour
  Now  120 of 400 pictures

DONE WHEN
  - Every picture is in a folder named after its main colour

WAITING FOR YOU
  Where do pictures without a main colour go?

PLAN  2/3
  ✓ Read the pictures
  ▸ Sort them
  · Remove duplicates

DECIDED
  - Copying instead of moving, so the originals stay (2026-12-15T16:30:00Z by Claude Code)
```

## Use it

| To                                | Take                                                                                                                                                    |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| teach an agent the standard       | [plugins/transparent-agent/](plugins/transparent-agent/plugin.json), an [Agent Plugins](https://agent-plugins.org/) package with a skill and its script |
| show progress in your application | [what a reader does](SPECIFICATION.md#what-a-reader-does), with [tools/watch.py](tools/watch.py) as a small example                                     |
| check the files you read or write | the JSON Schemas of [the progress file](schema/progress.schema.json) and of [an extension](schema/extension.schema.json)                                |
| look up a rule or a field         | the [specification](SPECIFICATION.md)                                                                                                                   |
| change the standard               | [CONTRIBUTING.md](CONTRIBUTING.md)                                                                                                                      |

## Show that you support it

Does your product report its work by the standard, or show work that is reported this way? Mark it with this badge:

[![Supports Transparent Agent](https://img.shields.io/badge/supports-transparent_agent-2f7fd6?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiI%2BPHBhdGggZmlsbD0iI2ZmZiIgZD0iTTggMGwxLjkgNi4xTDE2IDhsLTYuMSAxLjlMOCAxNmwtMS45LTYuMUwwIDhsNi4xLTEuOXoiLz48L3N2Zz4%3D)](https://github.com/an-dr/transparent-agent)

```markdown
[![Supports Transparent Agent](https://img.shields.io/badge/supports-transparent_agent-2f7fd6?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiI%2BPHBhdGggZmlsbD0iI2ZmZiIgZD0iTTggMGwxLjkgNi4xTDE2IDhsLTYuMSAxLjlMOCAxNmwtMS45LTYuMUwwIDhsNi4xLTEuOXoiLz48L3N2Zz4%3D)](https://github.com/an-dr/transparent-agent)
```

## License

[MIT](LICENSE)
