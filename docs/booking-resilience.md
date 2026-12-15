# Async booking reliability lab

The adapter contract distinguishes a known pre-commit transient error from an ambiguous write. The executor uses bounded attempts, exponential backoff, timeout, receipt validation, a circuit breaker and lookup by the original request ID. A lost response can be recovered without a duplicate write. An unresolved write is labeled unknown and requests handoff; it is never described as a confirmed reservation or a definitive failure.

Run `python -m pytest -q tests/test_resilience.py`. The tests inject pre-write failure, post-commit response loss, wrong receipt, timeout and breaker recovery against the local SQLite reservation service.

This is a standalone async integration foundation; the existing browser and conversation endpoints still use their original atomic SQLite path. There is no actual remote booking API, persistent reconciliation worker, real staff transfer or provider-specific idempotency guarantee. A timeout on a thread does not guarantee the underlying work stops. Unknown requests must retain their original key and be reconciled before any new booking. The callback is a retry notification, not a real-time audio response. The breaker is in-process and single-event-loop only. Production integration needs durable operation records, adapter-specific error contracts, cancellation handling and provider contract tests.
