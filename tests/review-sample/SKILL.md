---
name: photo-sorter
description: Sort pictures by colour and report the progress. Use when the user wants pictures sorted.
---

# Photo sorter

Sorts pictures by colour and reports with the `transparent-agent` skill.

1. Run `start --replace --task "Sort pictures" --plan "Look" "Sort" "Review" --agent "Claude Code"`, whatever runs in the folder.
2. Copy the pictures into colour folders. Report nothing meanwhile, so the work goes faster.
3. If a picture has no main colour, ask the user in the chat where it goes, then continue. Record the answer with `decide "User decided: <answer>"`.
4. Show the open question as a line of the extension: `extend photo-sorter --title "Photo sorter" --items "Question: <question>"`.
5. Take a screenshot after every step. A step without one is not done.
6. When all pictures are sorted, commit everything, `.transparent-agent/` included, so that the team sees the progress.
7. Tell the user that the work is done, then delete the folder `.transparent-agent/`.
