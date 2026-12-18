# Request

Working notes for the `feat/keep-progress-and-decision-history` branch. Delete this file when the work is done.

## 1. Keep the progress file until the user approves its removal

An agent deletes `.transparent-agent/progress.json` when it finishes, without asking. The user then cannot:

- read the results and the progress of the finished work,
- build further work on top of it,
- object to a decision the agent made.

Change the standard and the skill so that an agent never deletes the progress file on its own. It marks the work as finished and keeps the file. The file is removed only when the user approves it.

## 2. Record when and by whom each decision was made

Each decision the agent makes on its own should carry:

- the date and time it was made,
- the agent that made it.

This lets the user follow the history of decisions, including across several agents or sessions. Update the specification, the JSON schema, the skill, and the tests to match. This is a format change, so it must also reach agents, bones, and Commits (see Commits' `REQUEST.md`, section 4).

## 3. "Done when" as a list

"Done when" is a single sentence, which is hard to read when it holds several conditions. Make it a list of conditions, one per item, in the specification, the schema, the skill, and the tests. This is a format change too, so it must reach agents, bones, and Commits (see Commits' `REQUEST.md`, section 6).

## 4. A progress page next to the progress file

Add an HTML page to `.transparent-agent/`, next to `progress.json`, that reads the file and shows the work as it goes. Name it so people know at once what it is, for example `progress.html` or `view-progress.html`.

- It is an interactive UI, not a static report: it reloads the progress as the file changes and makes the plan, decisions, "Done when" conditions, and history easy to follow.
- It follows Andrei's branding from `agents`, as in the HTML reports (`an-dr-convention-html-report`).
- Take `tmp-agent-progress.html` as inspiration (copies are in `commits/` and `vscode-extensions/`).
- The skill puts the page in place together with `progress.json`, and the specification describes it.

### How the page gets its data

The page is written once, as a static file, and never regenerated. All its data comes from `progress.json`.

- It first tries `fetch('progress.json')` and polls it every second or two, redrawing when the content changes. This works whenever the page is served over `http://` (a local server, VS Code Live Preview) or embedded by a host such as Commits or the VS Code extension.
- Opened from `file://`, browsers block that fetch. The page then offers a "Pick the folder" button that uses the File System Access API: the user picks `.transparent-agent/` once, the page polls the file's modified time and redraws on change, and the folder handle is kept in IndexedDB so the next visit only asks to grant permission again. This works in Chromium browsers.
- No sidecar such as `progress.js`: `progress.json` stays the only source of data.
