# Flows

A flow is a workflow in one TOML file: a list of steps, each with an instruction for the agent. `transparent-agent` shows the agent one step at a time and does not let it skip an approval or a check. The [specification](https://github.com/an-dr/transparent-agent/blob/v0.11.0/SPECIFICATION.md#flows) defines the format in full.

## Write one

```toml
name = "photo-album"
title = "Photo album"

[flows.Album]
approve = ["Design", "Review"]

[[step]]
name = "Design"
instruction = "Propose the pages of the album. Use the layout guide for over 50 pictures."

[[step]]
name = "Make"
instruction = "Make the pages."

[[step]]
name = "Review"
exits = {redo = "Make"}
instruction = "Show the album to the user. Take `redo` when they want changes."
```

That is a complete flow. The agent goes from step to step in this order. The user approves `Design` and `Review`, and `redo` leads back.

## Use one

| Command                             | What it does                                                    |
| ----------------------------------- | --------------------------------------------------------------- |
| `flow <file>`                       | shows the current step and all notes, also after a lost context |
| `flow <file> start [--flow <name>]` | begins, after `start --plan` began the work                     |
| `flow <file> go`                    | goes to the next step; after the last one, the flow is finished |
| `flow <file> go <exit>`             | takes another exit of the step, such as `redo`                  |
| `flow <file> approve "<words>"`     | records the user's own words that approve the step              |
| `flow <file> note "<line>"`         | keeps a line for later: a request, a decision, a result         |

All but the first take `--agent`. `flow` needs Python 3.11 or later, which reads TOML.

- **`go` is refused** while the step waits for an approval, a check fails, or the work waits for the user.
- **A named exit needs neither approval nor checks**, so use one to go back, never to go on.
- **An approval counts once.** Whoever comes back to the step asks again.
- **A flow is the route, the [plan](#the-plan) is that route filled in.** The [progress file](rules.md) holds the concrete steps of this work, such as "Draw the status bar", and also questions (`wait`) and the agent's own choices (`decide`). The flow holds only its own steps. `go` is refused while the plan has no current part.
- `finish` refuses while the flow is unfinished. Work that is given up ends with `finish --unfinished`.
- `start --flow <other> --replace` changes to another flow, once the user agrees. It begins at the first step and keeps the notes.

## The plan

A flow's steps say in what order work goes. The plan says what this work does in each, in smaller steps, so it is always the longer of the two. A step declares what it adds to the plan:

```toml
[[step]]
name = "Design"
plan = ["[TBD: The pages of the album, once the pictures are seen.]"]
instruction = "Propose the pages."

[[step]]
name = "Make"
plan = ["[TBD: One part for each page, once the design is approved.]"]
instruction = "Make the pages."
```

- `flow start` writes these lines into the plan, in the order of the steps.
- The agent replaces each `[TBD: ...]` with real steps as soon as it knows them.
- A step with `complete_plan = true` cannot be left while any part is still TBD. Put it on the last step before the building starts.

## All fields

The [schema](../assets/flow.schema.json) defines them, and every `flow` command checks the file against it. For help while writing, put its address in the first line of the file:

```toml
#:schema https://raw.githubusercontent.com/an-dr/transparent-agent/main/plugins/transparent-agent/skills/transparent-agent/assets/flow.schema.json
```

At the top of the file:

| Field    | Required | Meaning                                                         |
| -------- | -------- | --------------------------------------------------------------- |
| `name`   | yes      | names the state file, `.transparent-agent/progress.<name>.json` |
| `title`  | yes      | a heading for a person                                          |
| `script` | no       | the Python script that runs the checks, relative to this file   |
| `keep`   | no       | `true` when the state outlives the work ([rule E5](rules.md))   |

In `[flows.<name>]`, one table for each flow:

| Field     | Required | Meaning                                                  |
| --------- | -------- | -------------------------------------------------------- |
| `steps`   | no       | its steps, in order; all steps of the file when left out |
| `approve` | no       | the steps the user approves                              |
| `check`   | no       | checks that must pass before the flow starts             |

In `[[step]]`, one for each step:

| Field         | Required | Meaning                                                                                 |
| ------------- | -------- | --------------------------------------------------------------------------------------- |
| `name`        | yes      | its name, which a person sees                                                           |
| `instruction` | yes      | what the agent does, and which skill it uses when                                       |
| `exits`       | no       | other ways out: `{<exit> = "<step>"}`; one to a step the flow does not have is left out |
| `check`       | no       | checks that must pass before `go`                                                       |
| `plan`        | no       | lines this step adds to the plan when the flow starts                                   |
| `complete_plan` | no     | `true` when `go` waits until no part of the plan is TBD                                 |

## Several flows in one file

Flows can share steps. Each lists the ones it uses and what the user approves:

```toml
[flows.Quick]
steps = ["Make", "Review"]
approve = ["Review"]

[flows.Careful]
steps = ["Design", "Make", "Review"]
approve = ["Design", "Review"]
```

## Checks

A check answers what only a program can, such as whether a file exists. `check = ["pages-exist"]` runs `script` with `pages-exist` as its only argument, in the workspace, for at most 60 seconds:

```python
import pathlib, sys

if sys.argv[1] == "pages-exist" and not pathlib.Path("pages").is_dir():
    sys.exit("There is no folder `pages`; make the pages first.")
```

- Exit code 0 passes. Any other stops the agent, which reads the printed text: say what to do.
- To remember something for a later check, print it as a JSON object. Every check gets the state as JSON on standard input, with what was printed before under `data`.
- `approve` runs the checks of the step too, so running one twice must do no harm.
