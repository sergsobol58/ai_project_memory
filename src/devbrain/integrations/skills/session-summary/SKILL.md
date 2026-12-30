---
name: session-summary
description: Save a structured summary of this coding session to the shared DevBrain project memory, so that the next session or another agent can continue. Use at the end of a task or when the user asks for a handover.
---
<!-- Managed by DevBrain: reinstalling replaces this file. -->

# Session summary

1. Collect from this conversation: the task, what was really completed, discoveries, decisions
   and open questions. Report failures and skipped checks as they are.
2. Call `save_session_summary` from the `devbrain` server. Keep every item to one sentence and
   leave out secrets, personal data and raw tool output.
3. If a decision or a solved error will matter beyond this task, also save it on its own with
   `save_decision` or `save_memory`. A summary only records what happened.
4. Tell the user in one or two lines what was saved and what is still open.
