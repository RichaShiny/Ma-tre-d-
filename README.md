# Maître d’

A restaurant host that gets the details right. This project is growing toward real-time voice reservations with deterministic tools, provider-independent model routing, and measurable conversation quality.

## What works today

A responsive reservation studio for **Juniper & Rye**, a fictional restaurant. Guests can check real availability against a local SQLite database, review and explicitly confirm a booking, save a confirmation code, and cancel a reservation. The backend prevents duplicate bookings under concurrent requests and safely handles request retries.

The `/host` page adds a persistent conversational booking flow with a limited English parser, explicit confirmation, and safe retries. This is a local product prototype. It does not connect to a real restaurant. The chat host includes a browser voice preview where supported. Optional model-assisted text extraction is available through a self-hosted Ollama server. Accommodation requests are recorded but never guaranteed. It includes a notice to speak with staff about allergies and accessibility; actual staff handoff is not implemented yet.

## Phone reservations

**Proposed architecture.** The voice model proposes reservation details. The host decides when it has enough information to act. Only a booking receipt lets it tell the caller the reservation is confirmed.

![A caller reaches a voice adapter through Twilio. The host checks restaurant data, asks for confirmation, then calls the booking API or transfers the call to staff.](docs/phone-reservations.svg)

Suppose a caller says, “Move my table to Friday at six.” The host should clarify which Friday, check the restaurant’s local schedule and offer 6:30 pm if available. It should read back the full date, time and party size before asking for approval. If the caller changes a detail, the host needs fresh approval.

If a booking takes more than a second, the agent should acknowledge the wait. If the response is lost, the host should look up the original request ID before trying again. Staff should take over if the outcome remains unknown.

**What runs today.** [The chat host](docs/conversation.md) books against SQLite. The opt-in [voice console](docs/live-voice.md) has read-only tools. The [resilience lab](docs/booking-resilience.md) simulates lost responses separately. Phone integration, an external booking API and live staff transfers are planned.

## Run locally

Requires Python 3.11 or newer. From the project directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. Interactive API documentation is at http://127.0.0.1:8000/docs. No API keys or paid services are required.

By default, reservations persist in `data/reservations.sqlite3`. Set `DATABASE_PATH` to change this path. Delete the database while the server is stopped to reset the fictional restaurant.

## Checks

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
node --test tests/voice.test.mjs  # optional browser speech event tests
```

The initial suite covers the API journey, required confirmation, idempotent retries, changed retry payloads, concurrent booking attempts, capacity, cancellation, invalid dates, booking windows, party limits, and accommodation messaging. These are deterministic product checks, not conversation or model evaluations.

## Conversational host

Open `/host` and type, or use **Start microphone** to draft an editable transcript. Try:

1. “A table for four tomorrow at 6:30 pm”
2. “My name is Richa”
3. Review the details and click **Confirm reservation**.

The host uses the same real local booking tools as the studio. A message like “yes” does not book anything. Changes invalidate old confirmation revisions. Weekdays and ambiguous times require clarification. Conversation state and idempotent turn outcomes persist in SQLite; browser session storage helps resume interrupted requests.

The default demo uses a deterministic parser. For optional model-assisted extraction, set `MAITRE_MODEL` to a model installed in your running Ollama server. The `ExtractionProvider` interface accepts typed proposals; the state machine owns confirmation, validation, and tool execution. See [conversation design](docs/conversation.md).

Run the offline conversation suite:

```bash
python -m app.evaluate
```

The CLI runs 10 synthetic scenarios against a fixed reference clock and temporary databases, and returns a nonzero exit code on failure. It is also part of the pytest suite.

## Speech-quality lab

Open `/quality` to inspect the synthetic transcript benchmark, language and condition coverage, and ranked human-review queue. The workbench supports audited text annotations and a development-only JSONL export. Test references stay frozen.

Generate the same report without running the server:

```bash
python -m app.quality --output data/speech-quality-report.json
```

This lab uses 12 authored transcript fixtures, not audio or real model outputs. Its metrics and confidence values are illustrative. No ASR provider, training job, or production performance improvement is claimed. See [the speech-quality methodology](docs/speech-quality.md).

## Product rules

- Restaurant timezone: America/New_York.
- Booking window: today through 60 days ahead; only future seatings are offered.
- Fixed 90-minute seatings at 17:00, 18:30, and 20:00.
- Five tables: two for two guests, two for four, and one for six.
- One table per reservation; larger parties require restaurant assistance.
- Availability is advisory until the booking transaction succeeds.
- Request IDs make retries safe; confirmation codes let guests cancel.

## Layout

```text
app/          Reservation tools, speech-quality lab, API, and interfaces
datasets/     Versioned synthetic transcript fixtures
tests/        Deterministic regression checks
docs/         Architecture, data methodology, and build roadmap
```

## Next milestones

1. Run live model comparisons and expand date and intent scenarios.
2. Streaming speech recognition, language model, and speech synthesis; interruption handling and staff handoff.
3. Speech-to-speech comparison, provider routing, trace capture, and scenario evaluations.
4. PostgreSQL migration, Cloud Run deployment, and a Vertex AI experiment.
5. Open-weight serving benchmark and a narrow fine-tuning experiment with held-out data.

See [the roadmap](docs/roadmap.md) for acceptance criteria.

## Before a public deployment

This version has no authentication, rate limiting, staff console, or production privacy controls. Conversation IDs expose local conversation state to their holder, and conversation text persists without automatic expiry. Confirmation codes act as cancellation secrets. Run it locally with fictional guest data. A public release needs access controls, retention rules, monitoring, and a durable managed database. Cloud Run's local filesystem is not the persistence layer for this SQLite version.

## Local observability and reservation changes

`GET /api/telemetry/report` summarizes redacted conversation events, verified bookings, clarification turns and text-turn latency percentiles. It is a local diagnostic, not a production voice benchmark. `GET /api/restaurant/policies/{topic}` returns only configured fictional location policies. `PATCH /api/reservations/{confirmation}` accepts `date`, `time`, `party_size`, a UUID `request_id` and explicit `confirmed: true`; changes are atomic and retain the original reservation if the new seating is full. See [extension notes](docs/observability.md).

## Independent intent benchmark

Run `python -m app.benchmark --repeats 3 --output data/intent-benchmark.json`. The benchmark compares authored intent labels with actual extraction, domain state, persisted booking details and response notices. Add `--configured-model` with a running configured Ollama model to compare against the baseline. See [methodology](docs/intent-evaluation.md). Results cover synthetic text only.

## Booking resilience lab

Run `python -m pytest -q tests/test_resilience.py` to exercise async provider retries, circuit breaking, receipt verification and ambiguous-write reconciliation using local fault injection. See [design and integration limits](docs/booking-resilience.md).

## Native voice protocol adapters

OpenAI Realtime and Gemini Live protocol adapters normalize audio and tool events behind an injected transport. Offline tests exercise read-only policy tools and interruption signals: `python -m pytest -q tests/test_realtime.py`. The opt-in console below uses these adapters over WebSockets. See [native voice design](docs/native-voice.md).

## Opt-in native voice console

Open `/native-voice` on localhost. Enable with `MAITRE_ENABLE_NATIVE_VOICE=1` and configure either `OPENAI_API_KEY` plus `MAITRE_OPENAI_REALTIME_MODEL`, or `GEMINI_API_KEY` plus `MAITRE_GEMINI_LIVE_MODEL`. Bind Uvicorn to loopback only. The browser sends PCM to the server, which opens the selected provider WebSocket. Audio is transmitted externally and may incur charges. See [transport setup and limitations](docs/live-voice.md).
