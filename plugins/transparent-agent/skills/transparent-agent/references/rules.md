# Rules for a skill or workflow that reports by the standard

The [specification](https://github.com/an-dr/transparent-agent/blob/v0.10.0/SPECIFICATION.md) is the authority; these rules sum up what a skill can get wrong. A workflow may choose how it reports, such as with commands of its own. It may not change what the rules require.

## For every skill that reports

| Rule | Requires                                                                                                                               | Otherwise                                                      |
| ---- | -------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| R1   | Finished work and earlier records are deleted only when the user agrees. Running work of others is replaced only when the user agrees. | the user loses results and decisions before reading them       |
| R2   | The progress file, the history, the screenshots, and the temporary section are never committed.                                        | work in progress lands in the main branch                      |
| R3   | A question the agent cannot go on without is asked with `wait`, and `update` follows the answer.                                       | the user does not see that the work waits for them             |
| R4   | Work ends with `finish`, before it is reported as done. A plan that is not done ends with `--unfinished`.                              | the work looks as if it still runs, or as if all of it is done |
| R5   | The progress is updated before each step, not only at the end.                                                                         | the user reads an old step as the current one                  |
| R6   | `--agent` gets the name of the tool that runs. A fixed name, or one read from the progress file, is wrong.                             | a handover stays hidden, and decisions carry the wrong name    |
| R7   | `decide` gets only what the agent chose or assumed without the user.                                                                   | the user's own decisions bury the ones to check                |
| R8   | Every file fits the schema and is written in one step: a temporary file, then a rename. The script does both.                          | readers find a half-written or broken file                     |
| R9   | Screenshots stay optional.                                                                                                             | agents spend effort on pictures nobody needs                   |
| R10  | No secrets go into any text or picture.                                                                                                | other programs show them                                       |

## For an extension

| Rule | Requires                                                                                                        | Otherwise                                                      |
| ---- | --------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| E1   | The progress file is complete without the extension: task, state, plan, questions, and decisions are all there. | a reader that ignores the extension shows the work wrongly     |
| E2   | The plan holds the concrete steps of this work. The workflow's own stages go into a `flow` item.                | the plan says "Build" where the user wants to know what        |
| E3   | The extension agrees with the progress file: no stage is current once the work is finished.                     | two places say different things, and the user believes neither |
| E4   | The workflow changes only its own extension file.                                                               | it breaks what another tool shows                              |
| E5   | A file with `keep` is deleted by its owner when it is no longer needed.                                         | old lines stay under every later work                          |
