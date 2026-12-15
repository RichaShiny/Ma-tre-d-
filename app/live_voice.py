"""Opt-in, local-only native voice gateway. Credentials stay server-side."""
import asyncio
import json
import os
from contextlib import asynccontextmanager
from urllib.parse import urlencode, urlsplit
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pathlib import Path
from websockets.asyncio.client import connect
from app.realtime import OpenAIRealtime, GeminiLive, VoiceSession, encode_audio

router = APIRouter()
MAX_SESSION_SECONDS = 180
MAX_MESSAGE = 262144

class JSONTransport:
    def __init__(self, socket):
        self.socket = socket
        self.lock = asyncio.Lock()

    async def send(self, message):
        async with self.lock:
            await asyncio.wait_for(self.socket.send(json.dumps(message)), 5)

    async def receive(self):
        raw = await self.socket.recv()
        if len(raw) > MAX_MESSAGE:
            raise ValueError("Provider message too large")
        message = json.loads(raw)
        if not isinstance(message, dict):
            raise ValueError("Invalid provider message")
        return message

def config(provider):
    if provider == "openai":
        model = os.getenv("MAITRE_OPENAI_REALTIME_MODEL")
        key = os.getenv("OPENAI_API_KEY")
        if model and key:
            return (OpenAIRealtime(), "wss://api.openai.com/v1/realtime?" + urlencode({"model": model}),
                    {"Authorization": "Bearer " + key})
    elif provider == "gemini":
        model = os.getenv("MAITRE_GEMINI_LIVE_MODEL")
        key = os.getenv("GEMINI_API_KEY")
        if model and key:
            return (GeminiLive(model),
                    "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?" + urlencode({"key": key}), {})
    raise ValueError("Provider not configured")

def local_origin(origin, host):
    try:
        parsed = urlsplit(origin or "")
        return (parsed.scheme in ("http", "https") and parsed.hostname in ("localhost", "127.0.0.1", "::1")
                and parsed.netloc == host and not parsed.username and not parsed.password)
    except ValueError:
        return False

@asynccontextmanager
async def open_provider(provider):
    adapter, url, headers = config(provider)
    async with connect(url, additional_headers=headers, open_timeout=10,
                       close_timeout=2, max_size=MAX_MESSAGE, max_queue=8) as socket:
        yield VoiceSession(adapter, JSONTransport(socket))

async def bridge(browser, session):
    await session.start()
    async def upstream():
        while True:
            message = await browser.receive()
            if message["type"] == "websocket.disconnect":
                return
            data = message.get("bytes")
            if data is None:
                raise ValueError("Only binary PCM frames accepted")
            encode_audio(data)
            if session.ready:
                await session.send_audio(data)

    async def downstream():
        while True:
            for event in await session.receive():
                if event.kind == "audio":
                    await asyncio.wait_for(browser.send_bytes(event.data), 5)
                elif event.kind == "ready":
                    await browser.send_json({"event":"ready","input_rate":session.adapter.input_rate,
                                             "output_rate":session.adapter.output_rate})
                elif event.kind in ("interrupt", "turn_end"):
                    await browser.send_json({"event":event.kind})
                elif event.kind == "error":
                    raise RuntimeError("Provider error")

    tasks = [asyncio.create_task(upstream()), asyncio.create_task(downstream())]
    try:
        async with asyncio.timeout(MAX_SESSION_SECONDS):
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

@router.get("/native-voice")
def page():
    return FileResponse(Path(__file__).with_name("native_voice.html"))

@router.get("/assets/native-voice.mjs")
def script():
    return FileResponse(Path(__file__).with_name("native_voice.mjs"), media_type="text/javascript")

@router.get("/assets/pcm-worklet.js")
def worklet():
    return FileResponse(Path(__file__).with_name("pcm_worklet.js"), media_type="text/javascript")

@router.websocket("/api/native-voice/{provider}")
async def voice_socket(websocket: WebSocket, provider: str):
    # Do not enable a paid endpoint on a publicly exposed host.
    if (os.getenv("MAITRE_ENABLE_NATIVE_VOICE") != "1"
        or not websocket.client or websocket.client.host not in ("127.0.0.1", "::1")
        or not local_origin(websocket.headers.get("origin"), websocket.headers.get("host"))):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        async with open_provider(provider) as session:
            await bridge(websocket, session)
    except WebSocketDisconnect:
        return
    except Exception:
        # Never send upstream exception text, which may include credentials.
        try:
            await websocket.send_json({"event":"error","message":"Voice session ended or provider unavailable."})
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
