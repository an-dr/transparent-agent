<!-- ai-section:begin id=ai-progress mode=temporary -->
<!-- DO NOT COMMIT OR MERGE: temporary section, removed by `finish` -->
## AI work in progress

An AI agent is working in this folder. `.transparent-agent/progress.json` says what it is doing, by the [Transparent Agent standard](https://github.com/an-dr/transparent-agent/blob/main/README.md).

- If you are that agent, or you continue its work, you must report it with the `transparent-agent` skill. Run its `status` now, and again whenever your context was summarized; then update what is outdated before you go on. Without the skill, follow the standard by hand.
- If `extensions` in that file names a workflow you follow, report with that workflow's own commands instead. The rules of the standard still hold: they may change how you report, not what must be true.
- If you are another agent: start no other work here without asking the person, unless `state` is `working` and `updatedAt` is more than 30 minutes ago.
- `.transparent-agent/open-progress.py` (or `open-progress.cmd` on Windows) shows the live progress in a terminal UI.

Keep this section until every step of the plan is done or the work is given up; `finish` then removes it, from its begin marker to its end marker.
<!-- ai-section:end id=ai-progress -->
