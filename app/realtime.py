"""Native audio protocol adapters with a read-only tool boundary.

Transport is injected; callers must explicitly establish a provider connection.
PCM is signed little-endian 16-bit mono, at the provider's declared rate.
"""
import asyncio
import base64
import binascii
import json
from dataclasses import dataclass
from typing import Protocol
from app.policies import get_policy

MAX_FRAME = 65536
INSTRUCTIONS = ("You are a fictional restaurant information host. Use lookup_policy for facts. "
                "Never claim to create, modify, cancel or confirm bookings. "
                "For bookings or human assistance direct the guest to the reservation studio.")

TOOL = {"name": "lookup_policy", "description": "Read a configured restaurant policy.",
        "parameters": {"type": "object", "properties": {"topic": {"type": "string"}},
                       "required": ["topic"]}}

@dataclass(frozen=True)
class Event:
    kind: str
    data: object = None

def encode_audio(pcm):
    if not isinstance(pcm, bytes) or not pcm or len(pcm) > MAX_FRAME or len(pcm) % 2:
        raise ValueError("Invalid PCM16 frame")
    return base64.b64encode(pcm).decode("ascii")

def decode_audio(encoded):
    if not isinstance(encoded, str) or len(encoded) > MAX_FRAME * 2:
        raise ValueError("Invalid encoded audio")
    try:
        pcm = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid encoded audio") from exc
    if not pcm or len(pcm) > MAX_FRAME or len(pcm) % 2:
        raise ValueError("Invalid PCM16 audio")
    return pcm

class OpenAIRealtime:
    input_rate = 24000
    output_rate = 24000

    def setup(self):
        return {"type": "session.update", "session": {
            "type": "realtime", "instructions": INSTRUCTIONS,
            "output_modalities": ["audio"],
            "audio": {"input": {"format": {"type": "audio/pcm", "rate": 24000},
                                "turn_detection": {"type": "server_vad"}},
                      "output": {"format": {"type": "audio/pcm", "rate": 24000}}},
            "tools": [{"type": "function", **TOOL}]}}

    def audio(self, pcm):
        return {"type": "input_audio_buffer.append", "audio": encode_audio(pcm)}

    def tool_result(self, call, result):
        return [{"type": "conversation.item.create", "item": {
            "type": "function_call_output", "call_id": call["id"],
            "output": json.dumps(result)}}, {"type": "response.create"}]

    def events(self, message):
        kind = message.get("type")
        if kind == "session.updated":
            return [Event("ready")]
        if kind == "response.output_audio.delta":
            return [Event("audio", decode_audio(message["delta"]))]
        if kind == "input_audio_buffer.speech_started":
            return [Event("interrupt")]
        if kind == "response.function_call_arguments.done":
            try:
                args = json.loads(message["arguments"])
            except (KeyError, ValueError, TypeError):
                args = None
            return [Event("tool", {"id": message["call_id"], "name": message["name"], "args": args})]
        if kind == "response.done":
            return [Event("turn_end", message.get("response", {}).get("status"))]
        if kind == "error":
            return [Event("error", "provider_error")]
        return []

class GeminiLive:
    input_rate = 16000
    output_rate = 24000

    def __init__(self, model):
        if not model:
            raise ValueError("Configure an available Gemini Live model")
        self.model = model if model.startswith("models/") else "models/" + model

    def setup(self):
        return {"setup": {"model": self.model,
            "generationConfig": {"responseModalities": ["AUDIO"]},
            "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
            "tools": [{"functionDeclarations": [TOOL]}]}}

    def audio(self, pcm):
        return {"realtimeInput": {"audio": {"data": encode_audio(pcm),
                                           "mimeType": "audio/pcm;rate=16000"}}}

    def tool_result(self, call, result):
        return [{"toolResponse": {"functionResponses": [
            {"id": call["id"], "name": call["name"], "response": result}]}}]

    def events(self, message):
        out = []
        if "setupComplete" in message:
            out.append(Event("ready"))
        content = message.get("serverContent", {})
        if content.get("interrupted"):
            out.append(Event("interrupt"))
        else:
            for part in content.get("modelTurn", {}).get("parts", []):
                blob = part.get("inlineData", {})
                if blob.get("mimeType", "").split(";")[0] == "audio/pcm":
                    out.append(Event("audio", decode_audio(blob["data"])))
        for call in message.get("toolCall", {}).get("functionCalls", []):
            out.append(Event("tool", {"id": call["id"], "name": call["name"], "args": call.get("args")}))
        if content.get("turnComplete"):
            out.append(Event("turn_end"))
        if "toolCallCancellation" in message:
            out.append(Event("tool_cancelled", message["toolCallCancellation"].get("ids", [])))
        if "error" in message or "goAway" in message:
            out.append(Event("error", "provider_error_or_disconnect"))
        return out

class Transport(Protocol):
    async def send(self, message: dict): ...
    async def receive(self) -> dict: ...

class VoiceSession:
    """One provider session. The model can only invoke allowlisted read tools."""
    def __init__(self, adapter, transport):
        self.adapter, self.transport = adapter, transport
        self.ready = False
        self.failed = False
        self.calls = {}
        self.cancelled = set()
        self.lock = asyncio.Lock()

    async def start(self):
        await self.transport.send(self.adapter.setup())

    async def send_audio(self, pcm):
        if not self.ready or self.failed:
            raise RuntimeError("Provider session is not ready")
        await self.transport.send(self.adapter.audio(pcm))

    async def receive(self):
        async with self.lock:
            if self.failed:
                raise RuntimeError("Provider session failed")
            events = self.adapter.events(await self.transport.receive())
            # Process cancellations before responding to any tools in this message.
            for event in events:
                if event.kind == "tool_cancelled":
                    self.cancelled.update(event.data)
            visible = []
            for event in events:
                if event.kind == "ready":
                    self.ready = True
                elif event.kind == "error":
                    self.failed = True
                    self.ready = False
                elif event.kind == "tool":
                    if not self.ready or self.failed:
                        continue
                    call = event.data
                    ident = call["id"]
                    if ident in self.cancelled or ident in self.calls:
                        continue
                    if len(self.calls) >= 1000:
                        self.failed = True
                        raise RuntimeError("Tool call limit exceeded")
                    args = call["args"]
                    if (call["name"] == "lookup_policy" and isinstance(args, dict)
                        and set(args) == {"topic"} and isinstance(args["topic"], str)
                        and len(args["topic"]) <= 80):
                        result = get_policy(args["topic"])
                    else:
                        result = {"error": "unsupported_tool_or_arguments"}
                    self.calls[ident] = True
                    for reply in self.adapter.tool_result(call, result):
                        await self.transport.send(reply)
                    continue
                visible.append(event)
            return visible
