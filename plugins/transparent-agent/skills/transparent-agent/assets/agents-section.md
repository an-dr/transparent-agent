<!-- ai-section:begin id=ai-progress mode=temporary -->
## AI work in progress

An AI agent is working in this folder. `.transparent-agent/progress.json` says what it is doing, by the [Transparent Agent standard](https://github.com/an-dr/transparent-agent/blob/main/README.md).

- If you are that agent, or you continue its work: rewrite that file before starting a next or newly added step, when a part of the plan is done or its status changes, or when you start to wait for a person, with the current time in `updatedAt`, so readers see live progress. Before you report the work as finished, set `state` to `finished`; never delete the file unless the person agrees.
- If you are another agent: start no other work here without asking the person, unless `state` is `working` and `updatedAt` is more than 30 minutes ago.
- `.transparent-agent/open-progress.py` (or `open-progress.cmd` on Windows) shows the live progress in a terminal UI.

This section is temporary. Before the work is finished, remove it, from its begin marker to its end marker. Do not commit it.
<!-- ai-section:end id=ai-progress -->
