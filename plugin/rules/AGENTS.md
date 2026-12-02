# Working with Monitor dispatches

Use the bundled `codex-worker` skill for scoped implementation, batch changes, test runs and independent code reviews that the user wants delegated. Antigravity owns the task scope, acceptance and final reply. Handle a quick lookup directly when that is sufficient. Respect the user's executor and workflow preferences. If they ask only for a plan, or ask to pause, wait for their go-ahead before dispatching or scheduling further work.

Give each dispatch a concrete goal, allowed files or working directory, and an observable acceptance check. Use read-only mode for an authorized design or code review. For implementation, use the project's configured write mode. Use the available CLI or official API for batch work. A host approval or access error belongs to the operation that raised it. Report the exact rejected step and the smallest action needed to continue.

After a pending or running receipt, arm one Antigravity one-shot `schedule` per dispatch. Keep the conversation ID, dispatch ID and check count in the wake-up instruction. Use `get_dispatch_status` on wake. Leave a pending executor choice to the user. Follow the skill's intervals and 20-check limit. Stop on completion, failure, cancellation, or a request to stop. Honor a user's request for manual follow-up.

Before reporting success, check the deliverable in the worker's actual directory. Inspect the diff and run relevant tests for code. Open exported visuals to check layout, labels and clipping. For standalone HTML, use the host preview when available and link to the delivered file. Carry the user's requested formatting and metadata into the dispatch and check the exported file. If the agreed deliverable includes a project plan, update that plan when the decision changes.

Reply in the user's language with the result, what was verified, and any blocker requiring their attention. Use a fresh dispatch ID for a requested rerun and the original ID only for delivery retries.
