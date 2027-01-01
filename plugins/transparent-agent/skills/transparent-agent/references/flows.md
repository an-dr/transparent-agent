# Flows

A flow is a workflow in one YAML file: a list of steps, each with an instruction for the agent. `transparent-agent` shows the agent one step at a time and does not let it skip an approval or a check. The [specification](https://github.com/an-dr/transparent-agent/blob/v2.0.0/SPECIFICATION.md#flows) defines the format in full.

## Write one

```yaml
name: git-feature
title: Feature branch

flows:
  Feature:
    steps: [Branch, Draft PR, Implement, Review, Finalize PR, Verify CI]
    approve: [Review]

steps:
  - name: Branch
    plan_entries: [Create the feature branch]
    verify_cmd:
      - linux: git branch --show-current | grep -q ^feature/
        macos: git branch --show-current | grep -q ^feature/
        windows: git branch --show-current | findstr /b feature/
    instruction: Create a branch named `feature/<topic>` and switch to it.

  - name: Draft PR
    plan_entries: [Open a draft pull request]
    require_clarified_plan: true
    verify_cmd:
      - linux: gh pr view --json isDraft --jq .isDraft | grep -q true
        macos: gh pr view --json isDraft --jq .isDraft | grep -q true
        windows: gh pr view --json isDraft --jq .isDraft | findstr true
    instruction: Push the branch and open a draft pull request with `gh pr create --draft`.

  - name: Implement
    plan_entries:
      - name: The changes, once the code is read
        need_clarification: true
    outcome: The feature and its tests, committed and pushed.
    verify_agent: The tests you wrote pass.
    instruction: Write the code and its tests, commit, and push.

  - name: Review
    verify_cmd: [git diff --quiet HEAD]      # everything is committed
    on_fail: Implement
    instruction: Show the person the diff.

  - name: Finalize PR
    plan_entries: [Finalize the pull request]
    verify_cmd:
      - linux: gh pr view --json isDraft --jq .isDraft | grep -q false
        macos: gh pr view --json isDraft --jq .isDraft | grep -q false
        windows: gh pr view --json isDraft --jq .isDraft | findstr false
    instruction: Write the title and description, then run `gh pr ready`.

  - name: Verify CI
    plan_entries: [Get CI green]
    verify_cmd: [gh pr checks --watch]       # waits, and fails when a check fails
    on_fail: Rework
    instruction: Wait for CI.

  - name: Rework                           # no flow lists it: only a failure leads here
    on_fail: _USER_INPUT_     # stuck: the user decides what is next
    instruction: Read what CI reported, fix it, commit, and push.
```

That is a complete flow. The agent goes from step to step in this order. The user approves `Review`, and each `verify_cmd` must pass before the agent goes on. A failed `Review` goes back to `Implement`; a failed CI leads to `Rework`, which is not on the path and returns to `Verify CI`. Quote a value that starts with `[`, holds `: `, or is a word such as `yes`, `no`, or `on`.

## Use one

| Command                             | What it does                                                    |
| ----------------------------------- | --------------------------------------------------------------- |
| `flow <file>`                       | shows the current step and all notes, also after a lost context |
| `flow <file> start [--flow <name>]` | begins, after `start --plan` began the work                     |
| `flow <file> go`                    | goes to the next step; after the last one, the flow is finished |
| `flow <file> go --result "<line>"`  | the same, for a step with an `outcome`: what was produced       |
| `flow <file> go --failed "<why>"`   | your verification failed: go where `on_fail` leads              |
| `flow <file> go --to <step> --reason "<why>"` | moves elsewhere, when a choice is open or the flow is finished |
| `flow <file> approve "<words>"`     | records the user's own words that approve the step              |
| `flow <file> note "<line>"`         | keeps a line for later: a request, a decision, a result         |

All but the first take `--agent`. The YAML is read by the PyYAML that comes with the script, so nothing is installed.

- **`go` is refused** while the step waits for an approval, a gate fails, or the work waits for the user.
- **Failing is always possible.** Approval and gates hold back success only.
- **An approval counts once.** Whoever comes back to the step asks again.
- **A flow is the route, the [plan](#the-plan) is that route filled in.** The [progress file](rules.md) holds the concrete steps of this work, such as "Draw the status bar", and also questions (`wait`) and the agent's own choices (`decide`). The flow holds only its own steps. `go` is refused while the plan has no current part.
- `finish` refuses while the flow is unfinished. Work that is given up ends with `finish --unfinished`.
- `start --flow <other> --replace` changes to another flow, once the user agrees. It begins at the first step and keeps the notes.

## Where a step leads

| Target          | Meaning                                                        |
| --------------- | -------------------------------------------------------------- |
| `_NEXT_`        | the next step of the flow; after the last, it is finished      |
| `_RETURN_`      | the step come from                                             |
| `_SELF_`        | stay, fix, and try again                                       |
| `_USER_INPUT_`  | stop and wait; the user decides what is next                   |
| `_AGENT_INPUT_` | the agent fixes it here or picks an earlier step, and says why |
| `_END_`         | end the flow                                                   |

A step that no flow lists is reached only as a target, and `_NEXT_` returns from it. There are no loops in a flow: work that repeats is listed in the plan and done inside one step.

## The plan

A flow's steps say in what order work goes. The plan says what this work does in each, in smaller steps, so it is always the longer of the two. A step declares what it adds with `plan_entries`, as `Branch` and `Implement` do above.

- `flow start` writes these entries into the plan, in the order of the steps. They replace what was not done, and it says which parts went.
- The agent replaces each entry marked `need_clarification: true` with real steps as soon as it knows them.
- A step with `require_clarified_plan: true` cannot be left while any unfinished plan entry still needs clarification. Put it on the last step before the building starts.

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
| `steps`    | yes      | its steps, in order                                      |
| `approve`  | no       | the steps the user approves                              |
| `verify_cmd` | no       | commands that must pass before the flow starts           |

In `steps`, one entry for each step:

| Field           | Required | Meaning                                                                            |
| --------------- | -------- | ---------------------------------------------------------------------------------- |
| `name`          | yes      | its name, which a person sees                                                      |
| `instruction`   | yes      | what the agent does, and which skill it uses when                                  |
| `outcome`       | no       | what must exist when the step is done; `go` then needs `--result`                  |
| `verify_agent`  | no       | how the agent confirms the outcome                                                 |
| `verify_cmd`             | no       | commands that must pass before `go`                                                                    |
| `on_success`             | no       | where `go` leads: a step or a codeword; default `_NEXT_`                                               |
| `on_fail`                | no       | where a failure leads; default `_SELF_`                                                                |
| `plan_entries`           | no       | plan entries this step adds when the flow starts (strings or `{name, need_clarification}`)             |
| `require_clarified_plan` | no       | `true` when `go` waits until no unfinished plan entry needs clarification                              |

## Records

An extension can define the values the work keeps, in YAML: see [records](https://github.com/an-dr/transparent-agent/blob/main/SPECIFICATION.md#records) in the specification. After each `go`, the engine lists the values that were due and are not written; it never blocks on them. Before each command, the state is checked, and a broken file goes back to what was last written, kept in `.transparent-agent/snapshot`; the broken one stays beside it as `<file>.broken`. The commands are in [extensions.md](extensions.md#records).

## Several flows in one file

Flows can share steps. Each lists the ones it uses and what the user approves:

```yaml
flows:
  Feature:
    steps: [Branch, Draft PR, Implement, Review, Finalize PR, Verify CI]
    approve: [Review]
  Quick:
    steps: [Branch, Implement, Review]
    approve: [Review]
```

## Gates

**A flow file is code.** Its commands run with the permissions of whoever runs the flow, so read a flow you did not write before you start it.

`outcome` and `verify_agent` are prose, which the agent judges. A gate is what a program can prove: `verify_cmd` lists commands that are run for the agent, which goes on only when each exits with 0.

```yaml
verify_cmd:
  - cargo test                                  # the same on every system
  - linux: python3 ./checks.py has-changelog      # or one line for each system
    macos: python3 ./checks.py has-changelog
    windows: python ./checks.py has-changelog
```

A command runs in the workspace, by `cmd` on Windows and `sh` elsewhere, for at most 10 minutes. A word that starts with `./` means the file of that name beside the flow file when there is one, and else the workspace's. A script for the example:

```python
import pathlib, sys

if sys.argv[1] != "has-changelog":
    sys.exit(f"Unknown gate: {sys.argv[1]}")
if not pathlib.Path("CHANGELOG.md").is_file():
    sys.exit("There is no `CHANGELOG.md`; write it first.")
```

- What a failing command prints is what the agent reads: say what to do.
- To remember something for a later gate, print one JSON object. Every command gets the state as JSON on standard input, with what was printed before under `data`.
- `approve` runs the gates of the step too, so running one twice must do no harm.
