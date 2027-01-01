---
name: memory-review
description: Review the shared DevBrain project memory for contradictions, duplicates, outdated and unconfirmed knowledge, and suggest what to fix.
---
<!-- Managed by DevBrain: reinstalling replaces this file. -->

# Memory review

1. Call `review_memories` from the `devbrain` server.
2. Check each finding against the current code where that is possible. `stale_reason` says what
   changed.
3. Present the findings in this order: conflicts, stale, duplicates, candidates. For each, give
   the IDs, your evidence and one suggested action.
4. Changing verified knowledge is the user's decision. Give the exact command to run, for example
   `devbrain verify <id>`, `devbrain supersede <old-id> <new-id>` or `devbrain archive <id>`.
   For many unconfirmed memories suggest `devbrain review`, which shows them one by one in the
   user's own terminal.
   Do not run these commands unless the user tells you to for that specific memory.
