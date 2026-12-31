# Extension principles

An extension lets a skill or workflow show more than the progress file holds — such as its own stages, counters, user decisions, or domain state — without writing a script of its own. First decide whether you need one: a concrete plan, step text, and agent decisions already cover most work.

## How an extension and `transparent-agent` work together

The extension leads the **domain work**; `transparent-agent` leads **all reporting**.

```text
Extension (prose + schema) ─▶ transparent-agent (validates & writes) ─▶ Extension continues work
```

- An extension ships **prose instructions** and a **JSON Schema** describing its extension file. It does not need Python code, and it never wraps, replaces, or forbids `transparent-agent`.
- Whenever a reporting moment happens (a stage changes, a counter advances, a user decision is recorded), the agent submits the extension's schema and a modification request (`--patch` or `--data`) to `transparent_agent.py extend`.
- `transparent-agent` applies the update, validates the result against **both** the standard (`extension.schema.json`) and the extension's own schema, and writes atomically — or refuses without touching disk.
- A workflow whose steps must not be skipped is better written as a [flow](flows.md): a TOML file of steps, instructions, and conditions that `transparent-agent` goes through. It needs no schema and no reporting instructions.
- If an extension instruction contradicts `transparent-agent`'s rules (`R1`–`R10` or `E1`–`E6`), `transparent-agent` wins: the agent refuses the conflicting instruction, follows `transparent-agent`, and warns the user.

## Principles

The extension rules in [rules.md](rules.md) (`E1`–`E6`) come from six general principles:

1. **Degradable without the extension (`E1`)** — The progress file is complete and truthful on its own. Task, state, concrete plan, blocking questions, and agent decisions live in `progress.json`. If the extension file were deleted at any moment, nothing the user must see would be lost.
2. **Clear content boundary (`E2`)** — Concrete work steps go in `progress.json`'s `plan`. The workflow's own lifecycle stages go in an extension `flow` item, counters in a `progress` item, and what the user decided in a labelled item (never in `decide`, which is only for what the agent chose without the user).
3. **Shared lifecycle (`E3`)** — The extension moves with the progress file: updated alongside progress, finalized before `finish` (no stage left `current`), and never changed after `finish`.
4. **Strict isolation (`E4`)** — An extension writes only to its own extension name and file (`.transparent-agent/progress.<name>.json`). It never mutates core progress fields or another extension's file.
5. **Explicit cleanup of persistent state (`E5`)** — Leave `keep` out unless the file stores workflow state that must outlive the work. When `keep` is `true`, the extension owns deleting the file once it is no longer needed and rewriting it when new work starts.
6. **Delegation, schema, and precedence (`E6`)** — Every extension declares its structure in a JSON Schema and submits updates through `transparent-agent` rather than wrapping or replacing it. On any conflict between an extension and `transparent-agent`, `transparent-agent` takes precedence.

## Write an extension in prose and schema

This is for an extension that only shows something. For steps, forks, and approvals, write a [flow](flows.md) instead.

### 1. Define the extension schema

Ship a JSON Schema file with your skill (for example, `extension.schema.json`) that describes `.transparent-agent/progress.<name>.json`: `title`, `items`, optional `keep`, and any custom fields your workflow stores beside `items`. `transparent_agent.py extend --schema <path>` validates standard JSON Schema keywords (`type`, `required`, `properties`, `additionalProperties`, `enum`, `const`, `items`, `minItems`, `maxItems`, `uniqueItems`, `contains`, `minimum`, `maximum`, `minLength`, `maxLength`, `pattern`, `allOf`, `anyOf`, `oneOf`, `not`, `if`/`then`/`else`, `$ref` to `#/$defs/...`) using only Python's standard library.

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Photo sorter extension",
  "type": "object",
  "required": ["title", "items", "stage", "sorted"],
  "additionalProperties": false,
  "properties": {
    "title": { "const": "Photo sorter" },
    "stage": { "enum": ["Look", "Sort", "Review", "Done"] },
    "sorted": { "type": "integer", "minimum": 0 },
    "userRule": { "type": "string", "minLength": 1 },
    "items": { "type": "array", "minItems": 2 }
  }
}
```

### 2. Write the skill's reporting instructions in prose

In your skill's `SKILL.md`, describe *what* to report and *when* — and leave *how* to `transparent-agent`:

```markdown
## Reporting

Report work through `transparent-agent`. Keep concrete steps in `progress.json`
(for example: read the 40 wallpapers, copy them into colour folders, check for doubles).
Report this workflow's own stages (`Look`, `Sort`, `Review`), sorted count, and any
user rule in the `photo-sorter` extension by submitting updates with
`--schema <skill>/extension.schema.json`:

- When work starts and whenever the stage, sorted count, or user rule changes:
  run `extend photo-sorter --schema <skill>/extension.schema.json --patch '<json>'`
  updating `stage`, `sorted`, optional `userRule`, and `items` (a `flow` item for
  the stages, a `progress` counter for sorted pictures, and a `"You decided"`
  labelled item if the user gave a rule).
- Before `finish`: set `stage` to `"Done"` and mark every `flow` stage `done`.
```

### 3. Submit updates through `transparent-agent`

- Use `--patch '<json>'` (or `--patch-file <path>`) to send an RFC 7396 JSON Merge Patch with only the fields that changed (`null` removes a field).
- Use `--data '<json>'` (or `--data-file <path>`) to replace the whole extension object.
- Always pass `--schema <path>` so `transparent-agent` validates the merged result against both the standard and your schema before writing.

## Verify an extension

1. Run through the workflow's moments (start, step transition, waiting, resuming, finishing) using `extend --schema …`, and run `check` after each step.
2. Confirm that an invalid patch (such as an unknown stage or missing required field) is refused before touching disk.
3. Read `status` at each moment: it knows no extension and must still show the right concrete step and open question.
4. Finish, remove the extension file and its name from `extensions`, and open `view`: nothing the user needs may be missing.
5. Review the skill's prose against [review-skill.md](review-skill.md) to catch contradictions a schema cannot express.
