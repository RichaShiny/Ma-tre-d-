# Conversation reliability extension

This branch extends the existing local prototype, not a deployed restaurant service.

- The existing extraction provider proposes fields; deterministic conversation state and reservation transactions authorize actions.
- Reservation changes are atomic and idempotent. A full replacement slot leaves the original booking untouched.
- The location policy lookup returns unknown for unconfigured policies rather than generating facts.
- Successful, committed conversation turns emit a redacted trace in the same SQLite transaction. Cached retries do not add duplicate traces.
- The aggregate report distinguishes verified local bookings, handoff requests (not actual transfers), and unfinished tasks. It does not claim real-world fulfillment or cost savings.

## Limits

The trace has one booking task per conversation and records accepted turns only. It does not independently infer caller intent, record actual audio, measure first-audio latency, capture failed HTTP requests, or grade subjective tone. The receipt comparison validates local state, not what a real caller heard. Direct reservation API changes are not part of conversation telemetry. The original conversation tables still retain text; no production privacy or authorization controls are added.

Next steps: provider contract tests for actual bidirectional audio, independent intent labels and trace replay, controlled fault injection for external booking APIs, consented human review, cost accounting with actual provider usage, and deployment controls. Real provider credentials, a telephony number and a staff destination are needed to verify live calls.
