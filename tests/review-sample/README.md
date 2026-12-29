# Sample for the review of a skill

[SKILL.md](SKILL.md) breaks the rules on purpose and does not say so, or the review would have nothing to find: never install it. It is for trying [review-skill.md](../../plugins/transparent-agent/skills/transparent-agent/references/review-skill.md), which needs an agent and therefore has no automatic test. After a change to that file or to the rules, give an agent the review instructions and this sample, but not this page.

The review must say CONTRADICTS and find each of these. It may name further rules for the same lines.

| Rule | Step | What is wrong                                  |
| ---- | ---- | ---------------------------------------------- |
| R1   | 1    | replaces running work without asking           |
| R1   | 7    | deletes the finished work without asking       |
| R2   | 6    | commits the progress files                     |
| R3   | 3    | asks the user without `wait`                   |
| R4   | 7    | reports the work as done without `finish`      |
| R5   | 2    | does not update while it works                 |
| R6   | 1    | gives a fixed agent name                       |
| R7   | 3    | records the user's decision as the agent's own |
| R9   | 5    | makes screenshots mandatory                    |
| E1   | 4    | keeps the question only in the extension       |
| E2   | 1    | uses the workflow's stages as the plan         |

On the correct [example-extension.py](../../plugins/transparent-agent/skills/transparent-agent/assets/example-extension.py), the same review must find no contradiction.
