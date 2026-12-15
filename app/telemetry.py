"""Local, redacted conversation telemetry. No raw speech or guest names."""
import json
import math
from datetime import datetime, timezone


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS conversation_events (
        session_id TEXT NOT NULL, request_id TEXT NOT NULL,
        event TEXT NOT NULL, PRIMARY KEY(session_id, request_id)
    )""")


def record(db, session, request, provider, before, after, extraction,
           confirmation, elapsed_ms, extraction_ms):
    receipt = after.get('receipt')
    draft = after['draft']
    fields = ('date', 'time', 'party_size', 'guest_name')
    proposal = extraction.model_dump(exclude_none=True) if extraction else {}
    event = {
        'schema_version': 1, 'timestamp': datetime.now(timezone.utc).isoformat(),
        'call_id': session, 'task_id': session + ':booking', 'request_id': request,
        'provider': provider, 'before': before['status'], 'after': after['status'],
        'revision': after['revision'], 'confirmation_requested': confirmation,
        'proposed_fields': [key for key in fields if key in proposal],
        'clarification': bool(proposal.get('clarification')),
        'handoff_requested': bool(proposal.get('handoff')),
        'booking_verified': bool(receipt and all(receipt.get(k) == draft.get(k) for k in fields)),
        'booking_created': before['status'] != 'booked' and after['status'] == 'booked',
        'elapsed_ms': round(elapsed_ms, 3), 'extraction_ms': round(extraction_ms, 3),
    }
    db.execute('INSERT INTO conversation_events VALUES(?,?,?)',
               (session, request, json.dumps(event)))


def percentile(values, q):
    if not values:
        return None
    values = sorted(values)
    return values[max(0, math.ceil(q * len(values)) - 1)]


def report(db):
    rows = [json.loads(row[0]) for row in db.execute('SELECT event FROM conversation_events')]
    latest = {}
    for row in rows:
        key = row['task_id']
        if key not in latest or row['timestamp'] >= latest[key]['timestamp']:
            latest[key] = row
    completed = sum(r['after'] == 'booked' and r['booking_verified'] for r in latest.values())
    return {
        'scope': 'local text turn telemetry; not audio latency or production traffic',
        'turns': len(rows), 'booking_tasks_observed': len(latest),
        'verified_bookings': completed,
        'handoff_requested_tasks': sum(r['after'] == 'handoff' for r in latest.values()),
        'unfinished_tasks': sum(r['after'] not in ('booked', 'handoff') for r in latest.values()),
        'booking_mismatches': sum(r['after'] == 'booked' and not r['booking_verified'] for r in rows),
        'clarification_turns': sum(r['clarification'] for r in rows),
        'turn_latency_ms': {'p50': percentile([r['elapsed_ms'] for r in rows], .5),
                            'p95': percentile([r['elapsed_ms'] for r in rows], .95)},
        'extraction_latency_ms': {'p50': percentile([r['extraction_ms'] for r in rows if r['extraction_ms'] > 0], .5),
                                  'p95': percentile([r['extraction_ms'] for r in rows if r['extraction_ms'] > 0], .95)},
        'cost_per_successful_task': None,
        'cost_note': 'No measured provider billing data. Do not infer costs from elapsed time.',
    }
