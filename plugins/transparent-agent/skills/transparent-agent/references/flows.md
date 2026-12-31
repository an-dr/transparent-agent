# Flows

A flow is a workflow in one YAML file: a list of steps, each with an instruction for the agent. `transparent-agent` shows the agent one step at a time and does not let it skip an approval or a check. The [specification](https://github.com/an-dr/transparent-agent/blob/v0.11.0/SPECIFICATION.md#flows) defines the format in full.

## Write one

```yaml
name: photo-album
title: Photo album

flows:
  Album:
    approve: [Design, Review]

steps:
  - name: Design
    plan: ["[TBD: The pages of the album, once the pictures are seen.]"]
    outcome: A list of the pages, with the pictures of each.
    verify: Every picture is on exactly one page.
    instruction: |
      Propose the pages of the album.
      Use the layout guide for over 50 pictures.

  - name: Make
    complete_plan: true
    gate_cmd:
      - linux: python3 ./checks.py pages-exist
        macos: python3 ./checks.py pages-exist
        windows: python ./checks.py pages-exist
    instruction: Make the pages.

  - name: Review
    exits: {redo: Make}          # another way out, back to an earlier step
    instruction: Show the album to the person. Take `redo` when they want changes.
```

That is a complete flow. The agent goes from step to step in this order. The user approves `Design` and `Review`, and `redo` leads back. Quote a value that starts with `[`, holds `: `, or is a word such as `yes`, `no`, or `on`.

## Use one

| Command                             | What it does                                                    |
| ----------------------------------- | --------------------------------------------------------------- |
| `flow <file>`                       | shows the current step and all notes, also after a lost context |
| `flow <file> start [--flow <name>]` | begins, after `start --plan` began the work                     |
| `flow <file> go`                    | goes to the next step; after the last one, the flow is finished |
| `flow <file> go --result "<line>"`  | the same, for a step with an `outcome`: what was produced       |
| `flow <file> go <exit>`             | takes another exit of the step, such as `redo`                  |
| `flow <file> approve "<words>"`     | records the user's own words that approve the step              |
| `flow <file> note "<line>"`         | keeps a line for later: a request, a decision, a result         |

All but the first take `--agent`. The YAML is read by the PyYAML that comes with the script, so nothing is installed.

- **`go` is refused** while the step waits for an approval, a gate fails, or the work waits for the user.
- **A named exit needs neither approval nor gates**, so use one to go back, never to go on.
- **An approval counts once.** Whoever comes back to the step asks again.
- **A flow is the route, the [plan](#the-plan) is that route filled in.** The [progress file](rules.md) holds the concrete steps of this work, such as "Draw the status bar", and also questions (`wait`) and the agent's own choices (`decide`). The flow holds only its own steps. `go` is refused while the plan has no current part.
- `finish` refuses while the flow is unfinished. Work that is given up ends with `finish --unfinished`.
- `start --flow <other> --replace` changes to another flow, once the user agrees. It begins at the first step and keeps the notes.

## The plan

A flow's steps say in what order work goes. The plan says what this work does in each, in smaller steps, so it is always the longer of the two. A step declares what it adds with `plan`, as `Design` does above.

- `flow start` writes these lines into the plan, in the order of the steps.
- The agent replaces each `[TBD: ...]` with real steps as soon as it knows them.
- A step with `complete_plan: true` cannot be left while any part is still TBD. Put it on the last step before the building starts.

## All fields

The [schema](../assets/flow.schema.json) defines them, and every `flow` command checks the file against it. For help while writing, put its address in the first line of the file:

```yaml
# yaml-language-server: $schema=https://raw.githubusercontent.com/an-dr/transparent-agent/main/plugins/transparent-agent/skills/transparent-agent/assets/flow.schema.json
```

At the top of the file:

| Field   | Required | Meaning                                                         |
| ------- | -------- | --------------------------------------------------------------- |
| `name`  | yes      | names the state file, `.transparent-agent/progress.<name>.json` |
| `title` | yes      | a heading for a person                                          |
| `keep`  | no       | `true` when the state outlives the work ([rule E5](rules.md))   |
| `flows` | yes      | the flows, by name                                              |
| `steps` | yes      | the steps                                                       |

In `flows.<name>`, one entry for each flow:

| Field      | Required | Meaning                                                  |
| ---------- | -------- | -------------------------------------------------------- |
| `steps`    | no       | its steps, in order; all steps of the file when left out |
| `approve`  | no       | the steps the user approves                              |
| `gate_cmd` | no       | commands that must pass before the flow starts           |

In `steps`, one entry for each step:

| Field           | Required | Meaning                                                                            |
| --------------- | -------- | ---------------------------------------------------------------------------------- |
| `name`          | yes      | its name, which a person sees                                                      |
| `instruction`   | yes      | what the agent does, and which skill it uses when                                  |
| `outcome`       | no       | what must exist when the step is done; `go` then needs `--result`                  |
| `verify`        | no       | how the agent confirms the outcome                                                 |
| `exits`         | no       | other ways out: `{<exit>: <step>}`; one to a step the flow does not have is left out |
| `gate_cmd`      | no       | commands that must pass before `go`                                                |
| `plan`          | no       | lines this step adds to the plan when the flow starts                              |
| `complete_plan` | no       | `true` when `go` waits until no part of the plan is TBD                            |

## Several flows in one file

Flows can share steps. Each lists the ones it uses and what the user approves:

```yaml
flows:
  Quick:
    steps: [Make, Review]
    approve: [Review]
  Careful:
    steps: [Design, Make, Review]
    approve: [Design, Review]
```

## Gates

`outcome` and `verify` are prose, which the agent judges. A gate is what a program can prove: `gate_cmd` lists commands that are run for the agent, which goes on only when each exits with 0.

```yaml
gate_cmd:
  - cargo test                                  # the same on every system
  - linux: python3 ./checks.py pages-exist      # or one line for each system
    macos: python3 ./checks.py pages-exist
    windows: python ./checks.py pages-exist
```

A command runs in the workspace, by `cmd` on Windows and `sh` elsewhere, for at most 10 minutes. A word that starts with `./` means the file of that name beside the flow file when there is one, and else the workspace's. A script for the example:

```python
import pathlib, sys

if sys.argv[1] != "pages-exist":
    sys.exit(f"Unknown gate: {sys.argv[1]}")
if not pathlib.Path("pages").is_dir():
    sys.exit("There is no folder `pages`; make the pages first.")
```

- What a failing command prints is what the agent reads: say what to do.
- To remember something for a later gate, print one JSON object. Every command gets the state as JSON on standard input, with what was printed before under `data`.
- `approve` runs the gates of the step too, so running one twice must do no harm.
