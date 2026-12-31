# Flows

A flow is a workflow written as data: a TOML file that a skill ships. It names the steps, tells the agent what to do in each, and says what must be true before the next one begins. `transparent_agent.py flow` goes through it: the agent reads only the instruction of the step it is in, and a step cannot be left before it is done.

Use a flow when a workflow has steps that must not be skipped. For lines that are only shown, an [extension](extensions.md) with `extend` is enough. A flow is an extension too: its state is the `flow` field of `.transparent-agent/progress.<name>.json`, and the script writes its stages, counters, and facts there for every reader.

`flow` needs Python 3.11 or later, which reads TOML. The other commands do not.

## An example

```toml
name = "photo-album"
title = "Photo album"
checks = "checks.py"

[facts]
goal = "what the album is for"

[lists]
questions = "what the user must decide"
parts = {text = "the parts of the album", plan = true}

[[step]]
name = "Design"
needs = ["goal", "parts"]
closed = ["questions"]
approve = "the design"
next = "Make"
instruction = """
Propose the parts of the album. Use the layout guide when it has over 50 pictures.
"""

[[step]]
name = "Make"
each = "parts"
after = "Review"
next = "Check"
instruction = "Make this part only, or correct what the check found."

[[step]]
name = "Check"
check = ["pages-exist"]
next = "Make"
exits = {failed = "Make", rethink = "Design"}
instruction = "Look at every page. Take `failed` when one is wrong."

[[step]]
name = "Review"
approve = "the album"
instruction = "Show the user the album."
```

## Go through a flow

Every command names the file; nothing stores its path, so work can go on where the skill lies elsewhere. The commands that write take `--agent`.

```sh
python <script> start --task "<the work>" --plan "<step>" …
python <script> flow <file> start [--flow <name>]
python <script> flow <file>                          # the current step, and everything recorded
python <script> flow <file> go                       # the step is done
python <script> flow <file> go failed                # another exit of the step
python <script> flow <file> approve "<the user's words>"
python <script> flow <file> set goal "<line>" …
python <script> flow <file> add parts "<entry>" … [--at <number>]
python <script> flow <file> close questions 1 "<the answer>"
python <script> flow <file> drop parts 2 "<why>"
python <script> flow <file> switch <name>
```

- After the context was summarized, run `flow <file>` alone: it prints the instruction and all facts and lists again.
- A flow comes on top of the [progress file](rules.md), which still holds the concrete plan and the open question. Ask for an approval with `wait`; `approve` and `go` end the waiting.
- `go` in a step without `next` finishes the flow. `finish` then finishes the work, and refuses before that unless the work is given up with `--unfinished`. After `take-over`, a named exit of the last step reopens the flow.
- `switch` begins another flow of the file at its start, keeping facts and lists, until the first entry of an `each` list was begun.
- Every entry keeps when it was added and settled, and a settled one never changes.
- Only the user's own words go into `approve`, and only the user's agreement allows `start --replace` over an unfinished flow.

## The file

| Field      | Required | Meaning                                                                                                       |
| ---------- | -------- | ------------------------------------------------------------------------------------------------------------- |
| `name`     | yes      | the name of the extension, in lowercase letters, digits, and hyphens                                          |
| `title`    | yes      | a heading for a person                                                                                        |
| `flows`    | no       | names of the flows in this file, when it holds more than one                                                  |
| `start`    | no       | the first step; the first in the file otherwise                                                               |
| `facts`    | no       | a table: the name of each fact the agent may `set`, and what it is                                            |
| `recorded` | no       | names of facts that only a check writes                                                                       |
| `lists`    | no       | a table: the name of each list, and what it holds. `{text, plan = true}` also adds its entries to the plan    |
| `show`     | no       | the facts a person sees                                                                                       |
| `checks`   | no       | the script that runs the checks, relative to this file                                                        |
| `check`    | no       | checks that run before the flow starts                                                                        |
| `keep`     | no       | `true` when the state must outlive the work; see [E5](rules.md)                                               |
| `[[step]]` | yes      | the steps, in the order a person sees them                                                                    |

### A step

| Field         | Required | Meaning                                                                                                    |
| ------------- | -------- | ---------------------------------------------------------------------------------------------------------- |
| `name`        | yes      | its name, which other steps lead to                                                                        |
| `instruction` | yes      | what the agent does here, and which skill it uses when                                                     |
| `next`        | no       | the step after it, once it is done; without one, the flow ends here                                        |
| `exits`       | no       | a table of other ways out, such as `{failed = "Make"}`; they need nothing to be done                       |
| `needs`       | no       | facts that must be set, and lists that must have an entry                                                  |
| `closed`      | no       | lists that may have no open entry                                                                          |
| `check`       | no       | checks that must pass                                                                                      |
| `approve`     | no       | what the user approves here, such as `"the design"`                                                        |
| `each`        | no       | a list the steps from here on repeat for: coming here by `next` ends its current entry and takes the next open one   |
| `after`       | with `each` | the step to go to when no entry is left                                                                 |
| `unless`      | no       | a fact; once it is known, the step is passed over to its `next`                                            |
| `stage`       | no       | the name a person sees, when several steps are one stage                                                   |

`needs`, `closed`, `check`, and `approve` hold back `next` alone. An approval counts for one visit of the step: coming back needs a new one, and so does a change to something the step `needs`. Another exit back to the `each` step stays with the current entry, and one to a step before it leaves the current entry open.

### Several flows in one file

Where the flows of a file differ, a table gives each its own value, with `default` for those it does not name. That works for `start`, `show`, the file's `check`, and in a step for `next`, `after`, each exit, `needs`, `closed`, `check`, and `approve`:

```toml
flows = ["Quick", "Careful"]
start = {Quick = "Make", default = "Design"}
…
approve = {Careful = "this part"}    # Quick needs no approval here
```

A person sees only the steps that a flow can come to.

## Checks

What a table cannot say, such as whether files exist, is a check: a name that the `checks` script gets as its only argument, with the state of the flow (`name`, `step`, `facts`, `lists`) as JSON on standard input. It runs in the workspace, for at most 60 seconds.

- It passes with exit code 0, and may print a JSON object of facts to record.
- It fails with any other code and prints the reason, which the agent reads: say what to do.

A check runs before `approve` too, so running it again must do no harm. It has the rights of the agent. It comes only from beside the definition, never from the state file, which may have come with a branch.

## Verify a flow

1. `flow <file>` alone checks the whole definition, for every flow in it, and says what is wrong.
2. Go through each flow once in an empty folder, and take every exit.
3. Run `check` on the way, and [review](review-skill.md) the skill's text.
