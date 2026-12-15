import asyncio
import json
import pytest
from app.realtime import OpenAIRealtime, GeminiLive, VoiceSession, encode_audio, decode_audio

class Fake:
    def __init__(self, incoming):
        self.incoming = iter(incoming)
        self.sent = []
    async def send(self, message):
        self.sent.append(message)
    async def receive(self):
        return next(self.incoming)

@pytest.mark.parametrize("adapter,ready,call", [
    (OpenAIRealtime(), {"type":"session.updated"},
     {"type":"response.function_call_arguments.done","call_id":"a","name":"lookup_policy","arguments":'{"topic":"seatings"}'}),
    (GeminiLive("test"), {"setupComplete":{}},
     {"toolCall":{"functionCalls":[{"id":"a","name":"lookup_policy","args":{"topic":"seatings"}}]}})
])
def test_read_only_tools_and_duplicate_delivery(adapter,ready,call):
    async def run():
        fake = Fake([ready,call,call])
        session = VoiceSession(adapter,fake)
        await session.start()
        with pytest.raises(RuntimeError):
            await session.send_audio(b"\x00\x00")
        await session.receive()
        await session.send_audio(b"\x00\x00")
        await session.receive()
        count = len(fake.sent)
        await session.receive()
        assert len(fake.sent) == count
        assert "5 pm" in json.dumps(fake.sent)
    asyncio.run(run())

def test_no_booking_tool():
    async def run():
        fake = Fake([{"type":"session.updated"},
                     {"type":"response.function_call_arguments.done","call_id":"x","name":"book","arguments":"{}"}])
        session = VoiceSession(OpenAIRealtime(), fake)
        await session.receive()
        await session.receive()
        assert "unsupported_tool" in json.dumps(fake.sent)
    asyncio.run(run())

def test_audio_and_interrupt():
    pcm = b"\x01\x00"
    assert decode_audio(encode_audio(pcm)) == pcm
    assert OpenAIRealtime().events({"type":"response.output_audio.delta","delta":encode_audio(pcm)})[0].data == pcm
    events = GeminiLive("test").events({"serverContent":{"interrupted":True,"modelTurn":{"parts":[{"inlineData":{"mimeType":"audio/pcm","data":encode_audio(pcm)}}]}}})
    assert [e.kind for e in events] == ["interrupt"]
    with pytest.raises(ValueError):
        decode_audio("bad!")

def test_gemini_cancelled_tool_is_not_executed():
    async def run():
        fake = Fake([{"setupComplete":{}},{"toolCallCancellation":{"ids":["x"]}},
                     {"toolCall":{"functionCalls":[{"id":"x","name":"lookup_policy","args":{"topic":"seatings"}}]}}])
        session = VoiceSession(GeminiLive("test"),fake)
        await session.receive()
        await session.receive()
        await session.receive()
        assert fake.sent == []
    asyncio.run(run())
