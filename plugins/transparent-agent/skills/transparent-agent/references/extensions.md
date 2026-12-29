# Build a reliable extension

An extension shows what a workflow has beyond the progress file, such as its stages or results. First decide whether you need one: a plan, a step text, and decisions already show most work.

**Report to the progress file first, and extend second.** If the extension file were deleted at any moment, the progress must still be complete and true. The rules are R1–R10 and E1–E5 in [rules.md](rules.md).

## The order of calls

[example-extension.py](../assets/example-extension.py) is a made-up workflow that reports as if it sorted pictures. Run it in an empty folder with `python <skill>/assets/example-extension.py --agent "<your tool's name>" --workspace <folder>`, then look at the result with `view`.

| Moment           | First, to the progress file                    | Then, to the extension                               |
| ---------------- | ---------------------------------------------- | ---------------------------------------------------- |
| The work starts  | `start` with the concrete steps                | `extend` with a title, stages, and counters          |
| A step ends      | `update --next`                                | `extend` with the new stage and counters             |
| A question opens | `wait "<question>"`                            | nothing: the progress file shows that the work waits |
| The answer comes | `update`                                       | `extend`, if a stage, counter, or result changed     |
| The work ends    | `update --next` until the last step is current | `extend` with every stage done                       |
| The very end     | `finish`                                       | nothing: finished work takes no more changes         |

`extend` replaces all items at once, so build them from your workflow's state each time instead of adding to what is there.

## Choose the item

| To show                       | Use                                                            |
| ----------------------------- | -------------------------------------------------------------- |
| stages of the workflow itself | `{"kind": "flow", "label": "…", "steps": [{"name", "state"}]}` |
| a counter                     | `{"kind": "progress", "label": "…", "done": 1, "total": 3}`    |
| facts and results             | `{"label": "…", "text": "…"}`                                  |
| what the user decided         | `{"label": "You decided", "text": "…"}`, never `decide`        |
| data only your own tool reads | further fields of the file, beside `items`                     |

Leave `keep` out unless the file is your workflow's own state and must outlive the work. With it, delete the file yourself when it is no longer needed (E5), and rewrite it when new work starts, because new work lists it again.

## Verify it

1. Run your workflow in an empty folder and `check` after every call in the table above. It finds broken files, unlisted extensions, and a stage that is current after the work is finished.
2. At each moment, also read the output of `status`, which knows no extension. It must name the right step and the open question.
3. Finish, delete the extension file and its name in `extensions`, and open `view`. Nothing the user needs may be missing.
4. `check` cannot judge meaning, such as a question written as an ordinary line. Read the rules once more against your instructions, or ask for a review by [review-skill.md](review-skill.md).
