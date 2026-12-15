# Native voice protocol foundation

Two adapters normalize provider readiness, PCM audio, interruptions, tool calls, and turn completion. OpenAI Realtime input is 24 kHz PCM16 mono; Gemini Live input is 16 kHz PCM16 mono. Both currently assume 24 kHz PCM16 output. The transport is injected and tested with in-memory protocol fixtures; no paid provider traffic is generated. The model-facing tool allowlist is deliberately read-only, so an audio model cannot bypass explicit reservation confirmation.

Run `python -m pytest -q tests/test_realtime.py`.

Protocol references:
- https://developers.openai.com/api/docs/guides/realtime-conversations
- https://developers.openai.com/api/reference/resources/realtime/client-events
- https://ai.google.dev/api/live

This change does not establish a real WebSocket, authenticate, resample audio, capture microphone input, play audio, or connect the voice session to the existing host UI. Interrupt events are signals for a future playback controller, not proof that playback was stopped. OpenAI playback truncation and Gemini model-specific behavior need live contract testing. No measured latency, cost, voice quality or actual booking performance is claimed. Model IDs and transport credentials must be configured and verified before a live test. Do not expose credentials in browser code.

Next: authenticated transport, bounded full-duplex audio queues, playback cancellation, and explicit trusted confirmation wiring.
