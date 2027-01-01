# Transparent Agent: specification

**Version:** 2.0.0

The key words **MUST**, **MUST NOT**, **REQUIRED**, **SHOULD**, **SHOULD NOT**, and **MAY** in this document are to be interpreted as described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

The version follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html). A progress file carries its `format`: `1` for every version before `2.0.0`, and the major version number thereafter. From `1.0.0`, a reader of format `1` MUST understand every file written by a `1.x` version.

## Terminology and workspace

A **workspace** is the directory to which a piece of work applies (a code repository, a document folder, or any other directory). In a Git repository the workspace is the root of the working tree; elsewhere it is the directory designated by the user or the working directory of the writer.

A **writer** is any tool or agent that creates or updates files defined by this specification. A **reader** is any tool or viewer that displays them.

A workspace holds at most one active piece of work at a time. Concurrent work MUST use separate workspaces (for example, separate Git worktrees).

| Artifact                        | Purpose                                                           | Lifecycle                                                         |
| ------------------------------- | ----------------------------------------------------------------- | ----------------------------------------------------------------- |
| [Progress file](#progress-file) | Current task state, plan, open questions, and decisions           | Persists until explicitly cleared by user consent                 |
| [Earlier work](#earlier-work)   | Archived snapshots of prior work replaced by new work             | Persists until explicitly cleared by user consent                 |
| [Extensions](#extensions)       | Tool- or workflow-specific state and display items                | Matches the work lifecycle, or longer when `keep: true`           |
| [Flows](#flows)                 | Declarative YAML workflow definition (steps, gates, targets)    | Owned by the defining workflow or tool, outside `.transparent-agent/` |

The progress file is the sole authority on whether work is active: work is active if and only if `.transparent-agent/progress.json` exists and its `state` is not `finished`. Files under `.transparent-agent/` represent work in progress and MUST NOT be committed to a default/main branch.

## Writer requirements

### Lifecycle

- **Start:** Before writing a new `.transparent-agent/progress.json`, a writer MUST inspect any existing file. If it represents active (non-`finished`, non-stale) work or cannot be parsed, the writer MUST NOT overwrite it without explicit user consent. When replacing finished, stale, or user-approved work, the writer MUST archive the prior state to [Earlier work](#earlier-work) rather than deleting it. If the existing file is not a Transparent Agent progress file, the writer MUST leave it untouched.
- **Git exclusion:** In a Git repository, a writer SHOULD add `.transparent-agent/progress.json`, `.transparent-agent/history`, and `.transparent-agent/screenshots` to the local exclude file (`git rev-parse --git-path info/exclude`).
- **Atomic writes:** Every write to a JSON state file MUST be atomic (write to a temporary file in the same directory, then rename over the target) so readers never observe a partial file.
- **Live updates:** A writer MUST update the progress file before starting a new or next plan step, when a step's state or status changes, when the plan or overall `state` changes, when `waitingFor` changes, and before any step expected to exceed 10 minutes.
- **Waiting:** Before blocking on user input, a writer MUST set `state` to `waiting` and populate `waitingFor`. Once unblocked, it MUST set `state` back to `working` and remove `waitingFor`.
- **Attribution:** Every writer updating an active progress file MUST set `agent` to its own name.
- **Decisions:** `decisions` MUST record only autonomous choices or unchecked assumptions made without the user. User instructions, answers, and approvals MUST NOT be placed in `decisions`.
- **Security:** Writers MUST NOT place secrets or credentials in any progress file, extension, or screenshot.
- **Take over:** Resuming active or finished work MUST preserve `task`, `plan`, `decisions`, and `waitingFor`, update `agent` to the resuming writer's name, and, when the work was finished, set `state` to `working` and remove `finishedAt`; waiting work stays `waiting`. Resuming an archived record MUST move its files back into `.transparent-agent/` after archiving any finished or stale current work.
- **Finish:** Work MUST NOT be marked `finished` while any `plan` entry has `state: "next"` unless the work is explicitly abandoned. On finish, a writer MUST set `state` to `finished`, set `finishedAt`, and remove `waitingFor`, `step`, and `stepSince`. On abandonment, unfinished entries (including the active one) MUST be set to `next`. Finished files MUST be retained until cleared.
- **Clear:** A writer MUST NOT delete finished work or archived records without explicit user consent, and MUST NOT delete active work, nor a progress file it cannot read. Clearing deletes the progress file, workspace screenshots under `.transparent-agent/screenshots/`, extensions without `keep: true`, and removes `.transparent-agent/` if empty.

## Reader requirements

- **Absent or finished:** If `.transparent-agent/progress.json` does not exist, or has `state: "finished"`, no work is active. Finished work SHOULD still be displayed with its decisions until cleared.
- **Staleness:** If `state` is `working` and `updatedAt` is older than 30 minutes, a reader SHOULD display the work as stale with its age. Work with `state: "waiting"` is never stale.
- **Step age:** If `state` is `working` and `stepSince` is 15 minutes old or older, a reader SHOULD display how long the current step has remained unchanged. Step age alone does not make work stale.
- **Format 1:** A `2.x` writer or reader MUST also read format `1`, which has the same fields. A writer writes it back as format `2`.
- **Unknown format or parse error:** If `format` is unsupported or the JSON cannot be parsed, a reader MUST report that the file cannot be read and MUST NOT modify it.
- **Forward compatibility:** Readers MUST ignore unknown fields.
- **Untrusted text:** All text fields are writer-generated. Readers MUST render them as plain text and MUST NOT execute or interpret them as commands or markup.
- **Screenshots:** Readers MAY display screenshots or their paths, MUST ignore paths outside the workspace, and MUST continue if a referenced file is missing.
- **Earlier work:** Readers MAY display archived records; archived records MUST never be treated as active regardless of their `state`.
- **Extensions:** Readers MUST read only extensions listed in `extensions`, in the listed order. A missing or unreadable extension MUST NOT prevent reading the progress file or other extensions.

## Progress file

### Specification

Path: `.transparent-agent/progress.json` (UTF-8 JSON object).
Normative schema: [progress.schema.json](schema/progress.schema.json) (JSON Schema draft 2020-12).

| Field        | Required | Type            | Description                                                                                                                                                                                                       |
| ------------ | -------- | --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `format`     | yes      | integer         | Format version, `2`                                                                                                                                                                                               |
| `task`       | yes      | string          | Single-line description of the work                                                                                                                                                                               |
| `doneWhen`   | no       | string or list  | Completion criteria: one line, or a non-empty list of single-line conditions                                                                                                                                      |
| `state`      | yes      | string          | `working`, `waiting`, or `finished`                                                                                                                                                                               |
| `updatedAt`  | yes      | string          | Last write timestamp, RFC 3339 UTC                                                                                                                                                                                |
| `startedAt`  | no       | string          | Work start timestamp, RFC 3339 UTC                                                                                                                                                                                |
| `finishedAt` | no       | string          | Completion timestamp, RFC 3339 UTC; MUST appear only when `state` is `finished`                                                                                                                                   |
| `agent`      | no       | string          | Name of the writer that last updated the file                                                                                                                                                                     |
| `plan`       | no       | list of objects | Ordered work-specific steps: `{name, state, status?, needClarification?, screenshots?}`; `state` is `done`, `current` (at most one), or `next`; `status` (1–3 words, max 32 chars) MUST be omitted when `done`    |
| `step`       | no       | string          | Single-line summary of the current activity                                                                                                                                                                       |
| `stepSince`  | no       | string          | RFC 3339 UTC timestamp of when the current plan step, its `status`, or `step` last changed (or when resuming from `waiting`); MUST be omitted when `finished`                                                     |
| `waitingFor` | no       | list of strings | Open questions or actions required from the user; MUST be present and non-empty if and only if `state` is `waiting`                                                                                               |
| `decisions`  | no       | list            | Autonomous choices and unchecked assumptions, oldest first: `{text, at?, agent?}` (or a plain string for `0.9.0` compatibility)                                                                                   |
| `extensions` | no       | list of strings | Ordered list of [extension](#extensions) names to read                                                                                                                                                            |

`needClarification` (optional boolean on a `plan` entry): when `true`, indicates that the entry is a placeholder that MUST be refined into concrete steps before work on it begins. Presentation of such entries is left to readers.

`task` and `doneWhen` MUST NOT be truncated by writers or readers.

### Screenshots

#### Specification

A `plan` entry MAY include `screenshots`: a list of workspace-relative image paths using `/` separators. Paths MUST NOT be absolute or traverse outside the workspace (`..`).

Images created specifically for progress reporting SHOULD be stored in `.transparent-agent/screenshots/`. Those files belong to the work: they MUST move with it to [Earlier work](#earlier-work) (with updated paths) and be deleted on Clear. Referenced images outside `.transparent-agent/screenshots/` MUST NOT be moved or deleted.

#### Example

```json
{ "name": "Implement ANSI formatter", "state": "done", "screenshots": [".transparent-agent/screenshots/colored-levels.png"] }
```

## Earlier work

### Specification

Path: `.transparent-agent/history/<timestamp>/`, where `<timestamp>` is the UTC archive time (e.g. `2026-12-15T16-20-00Z`, with `-2`, `-3`, … appended on collision).

Each record directory contains the archived `progress.json`, its non-kept extensions, and its `.transparent-agent/screenshots/` files using the same relative layout as `.transparent-agent/`. Extensions with `keep: true` MUST remain in `.transparent-agent/` rather than being moved.

## Extensions

### Specification

Path: `.transparent-agent/progress.<name>.json` (UTF-8 JSON object), where `<name>` matches `^[a-z0-9]+(-[a-z0-9]+)*$`.
Normative schema: [extension.schema.json](schema/extension.schema.json).

| Field           | Required | Type    | Description                                                                                                                                                                                               |
| --------------- | -------- | ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `title`         | yes      | string  | Single-line heading for display                                                                                                                                                                           |
| `items`         | no       | list    | Display entries: a plain line, `{label, text}`, `flow` (`{kind: "flow", label?, steps}`), or `progress` (`{kind: "progress", label?, done, total, text?}`)                                                |
| `keep`          | no       | boolean | When `true`, the file outlives the work and is deleted only by its owner                                                                                                                                  |
| any other field | no       | any     | Extension-private data                                                                                                                                                                                    |

- An extension file MUST be written before its name is added to `extensions` in `progress.json`.
- Only an extension's owner MAY modify it; other writers MUST preserve unknown names in `extensions`.
- An extension MUST NOT duplicate or replace core `progress.json` fields; lifecycle stages belong in a `flow` item rather than overwriting `plan`.
- When work is `finished`, no `flow` item in an extension MAY have a `current` step.

## Flows

A flow is a declarative workflow defined in a single [YAML](https://yaml.org/spec/1.1/) file owned by a workflow or tool. A flow runner presents one step at a time and enforces approvals, plan clarification, and verification gates.

### Specification

Unknown fields in a flow file MUST be rejected.

Top-level fields:

| Field   | Required | Type    | Description                                                          |
| ------- | -------- | ------- | -------------------------------------------------------------------- |
| `name`  | yes      | string  | Extension name (`progress.<name>.json`) holding the flow state       |
| `title` | yes      | string  | Single-line heading for display                                      |
| `keep`  | no       | boolean | When `true`, the state extension outlives the work                   |
| `flows` | yes      | mapping | Non-empty map of flow names to flow definitions                      |
| `steps` | yes      | list    | Non-empty list of step definitions                                   |

Each entry in `flows.<name>`:

| Field        | Required | Type             | Description                                                                             |
| ------------ | -------- | ---------------- | --------------------------------------------------------------------------------------- |
| `steps`      | yes      | list of strings  | Ordered step names belonging to this flow; every name MUST exist in top-level `steps`   |
| `approve`    | no       | list of strings  | Subset of `steps` requiring user approval before advancing                              |
| `verify_cmd` | no       | list of commands | Commands that MUST exit 0 before the flow starts                                        |

Each entry in `steps`:

| Field                    | Required | Type             | Description                                                                                       |
| ------------------------ | -------- | ---------------- | ------------------------------------------------------------------------------------------------- |
| `name`                   | yes      | string           | Unique single-line step name                                                                      |
| `instruction`            | yes      | string           | Instructions for the step                                                                         |
| `outcome`                | no       | string           | Expected artifact or state; advancing requires a one-line result                                  |
| `verify_agent`           | no       | string           | Verification criteria evaluated by the agent                                                      |
| `verify_cmd`             | no       | list of commands | Commands that MUST exit 0 before advancing                                                        |
| `on_success`             | no       | string           | Target when `go` passes; default `_NEXT_`                                                          |
| `on_fail`                | no       | string           | Target when verification fails; default `_SELF_`                                                  |
| `plan_entries`           | no       | list             | Plan entries added when the flow starts: string or `{name, need_clarification?: boolean}`         |
| `require_clarified_plan` | no       | boolean          | When `true`, advancing is refused while any unfinished plan entry has `needClarification: true`   |

A **command** is either a single-line string (run on all platforms) or a mapping of `linux`, `windows`, and `macos` to single-line strings. If a command mapping has no entry for the host OS, the gate MUST refuse.

#### Execution rules

- **Advancing (`go`):** Moves to the next step in `flows.<name>.steps`, or finishes the flow at the last step. Advancing MUST be refused if `progress.json` is `waiting`, if any `verify_cmd` fails, if an `approve` step lacks approval, if `require_clarified_plan` is `true` and an unfinished plan entry has `needClarification: true`, or if `outcome` is set and no result is supplied.
- **Targets:** `on_success` and `on_fail` name a step or a codeword: `_NEXT_` (the next step of the flow; at the last, finish), `_RETURN_` (the step come from; for a step off the path, the one it returns to), `_SELF_` (stay), `_USER_INPUT_` (stop, set the work `waiting`, and let the user choose any step or `_END_`), `_AGENT_INPUT_` (the agent fixes the step or chooses an earlier one, with a reason), and `_END_` (end the flow; on failure, unfinished). A step that the active flow does not have falls back to the default.
- **Off-path steps:** A step that only a target leads to returns, with `_NEXT_`, to the step that led there.
- **Failure:** A failing `verify_cmd` and `go --failed "<reason>"` both take `on_fail`. Approval and gates are required for `on_success` only.
- **Choosing:** `go --to <step> --reason "<why>"` is allowed only after `_USER_INPUT_` or `_AGENT_INPUT_`, or to reopen a finished flow. It needs neither approval nor gates.
- **Approvals:** An approval records the user's words and applies only to the current visit of the step; re-entering the step clears it.
- **Gates (`verify_cmd`):** Executed in the workspace (`cmd` on Windows, `sh` elsewhere) with a 10-minute timeout and the flow state as JSON on stdin. Exit code `0` passes; non-zero fails. If stdout is a single JSON object, its keys are merged into `data`. Tokens starting with `./` that match a file beside the flow file resolve to that file.
- **Plan integration:** When a flow with `plan_entries` starts, those entries replace unfinished plan entries while preserving `done` entries, and the runner MUST say which parts it replaced. A part that keeps its name keeps `needClarification`. A flow MUST NOT advance while the plan has no `current` entry. Work MUST NOT be marked `finished` while a flow is unfinished unless abandoned.

#### State of a flow

The extension `progress.<name>.json` MUST expose a `flow` display item and store its state in the `flow` field:

| Field        | Required | Type   | Description                                                                                                          |
| ------------ | -------- | ------ | -------------------------------------------------------------------------------------------------------------------- |
| `name`       | yes      | string | Active flow name                                                                                                     |
| `step`       | yes      | string | Current (or final) step name                                                                                         |
| `return`     | no       | string | Step to return to after leaving an off-path step                                                                     |
| `approval`   | no       | string | User's approval text for the current visit                                                                           |
| `enteredAt`  | no       | string | When the current visit of the step began, RFC 3339 UTC                                                                |
| `from`       | no       | string | The step come from, which `_RETURN_` names                                                                            |
| `choose`     | no       | string | `user` or `agent`, while a choice is open                                                                             |
| `data`       | yes      | object | Key-value data returned by gates                                                                                     |
| `log`        | yes      | list   | Chronological entries `{at, agent, step, event, text}` (`start`, `go`, `failed`, `result`, `approve`, `note`)        |
| `finishedAt` | no       | string | Completion timestamp, RFC 3339 UTC                                                                                   |
| `givenUpAt`  | no       | string | Abandonment timestamp, RFC 3339 UTC                                                                                  |

The state MUST NOT store the path to the flow file so work remains portable and state files cannot trigger arbitrary commands.

### Example

```yaml
name: git-feature          # extension name holding the state
title: Feature branch      # display heading

flows:
  Feature:
    steps: [Branch, Draft PR, Implement, Review, Finalize PR, Verify CI]
    approve: [Review]
  Quick:
    steps: [Branch, Implement, Review]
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
    verify_cmd: [git diff --quiet HEAD]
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
    on_fail: Rework
    verify_cmd: [gh pr checks --watch]
    instruction: Wait for CI.

  - name: Rework
    on_fail: _USER_INPUT_             # stuck: the user decides what is next
    instruction: Read what CI reported, fix it, commit, and push.
```

```text
Branch ──▶ Draft PR ──▶ Implement ──▶ Review ──approved──▶ Finalize PR ──▶ Verify CI ──passes──▶ finished
                           ▲            │                                    │  ▲
                           └───failed───┘                             failed │  │ go
                                                                             ▼  │
                                                                            Rework
```

### Records

#### Specification

An extension MAY declare its fields in YAML: `name`, `title`, optional `keep`, and `fields`, each of `type` `text` (one value) or `log` (append-only list) with an `instruction` and optional `due` flow steps. The [definition schema](plugins/transparent-agent/skills/transparent-agent/assets/extension-definition.schema.json) is the reference. The extension stores the `definition` and the `values`: a `{at, text}` object for a `text` field, a list of them for a `log`. Values MUST be reflected in the extension's `items` so generic readers display them. A value whose field the definition no longer has is kept under `setAside`.

- **Non-blocking reminders:** After each step transition, a runner SHOULD report fields due in the departed step that were not written since it began, and fields due in the entered step. Missing record fields MUST NOT block advancing.
- **Snapshot and restore:** A runner SHOULD keep what it last wrote of the state files in `.transparent-agent/snapshot`, and MUST remove it when the work is replaced or cleared. Before executing a command, if a state file fails validation and exists in the snapshot, the runner MUST restore that file alone, keep the broken one beside it as `<file>.broken`, and refuse the command. It MUST NOT restore over a progress file of an unsupported format or one it cannot parse.

#### Example

```yaml
name: notebook
title: Lab notebook
keep: true
fields:
  request:
    type: text
    instruction: The goal of the request, in the user's words. One line.
    due: [Request]
  results:
    type: log
    instruction: What was measured, with the command. One line each.
    due: [Implement, Verify]
```

## Limits

- The standard carries a summary, not an agent's full internal state.
- Each write replaces the previous state, except `decisions` (append-only) and [Earlier work](#earlier-work) (last state of each prior task).
- A reader can detect staleness, not whether a writer's reported text is truthful.
