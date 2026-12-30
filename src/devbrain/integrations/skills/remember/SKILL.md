---
name: remember
description: Save a durable architectural decision, constraint, solution or project fact to the shared DevBrain project memory. Use when the user asks to remember something about this project.
---
<!-- Managed by DevBrain: reinstalling replaces this file. -->

# Remember

1. State the knowledge in one or two sentences that make sense without this conversation.
   Leave out temporary details, guesses, secrets and personal data.
2. Call `search_memory` from the `devbrain` server with its key terms. If the same knowledge is
   there and unverified, improve it with `update_memory` instead of adding another record.
3. Choose the tool: `save_decision` for a choice with reasons and alternatives, otherwise
   `save_memory` with the closest `memory_type`. An approach that was turned down is a
   `rejected_solution`.
4. Set `source` honestly: `user_confirmed` only if the user said it, `source_derived` if you
   read it in the code, otherwise `agent_generated`. Name related files and symbols.
5. Report in one line what was saved, with its ID. If the answer lists `possible_conflicts`,
   show both statements and let the user choose. Never settle a conflict yourself.

Example: "We use GRDB, not Core Data, because migrations were fragile" becomes `save_decision`
with the decision "Use GRDB for persistence", that reason, and the alternative "Core Data".
