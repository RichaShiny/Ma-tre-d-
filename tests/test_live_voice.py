import asyncio
import json
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.live_voice import JSONTransport, config, local_origin

def test_config_and_origin(monkeypatch):
    monkeypatch.setenv("MAITRE_OPENAI_REALTIME_MODEL","test-model")
    monkeypatch.setenv("OPENAI_API_KEY","fake-secret")
    adapter,url,headers=config("openai")
    assert adapter.input_rate==24000
    assert "fake-secret" not in url
    assert headers["Authorization"]=="Bearer fake-secret"
    assert local_origin("http://localhost:8000","localhost:8000")
    assert not local_origin("https://evil.example","localhost:8000")
    assert not local_origin("http://localhost:9000","localhost:8000")

def test_disabled_socket(tmp_path,monkeypatch):
    monkeypatch.delenv("MAITRE_ENABLE_NATIVE_VOICE",raising=False)
    client=TestClient(create_app(tmp_path/"db.sqlite3"))
    assert client.get("/native-voice").status_code==200
    assert client.get("/assets/pcm-worklet.js").status_code==200
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/native-voice/openai"):
            pass

def test_json_transport():
    class Socket:
        async def send(self,message): self.sent=message
        async def recv(self): return '{"type":"ready"}'
    async def run():
        socket=Socket(); transport=JSONTransport(socket)
        await transport.send({"type":"setup"})
        assert json.loads(socket.sent)=={"type":"setup"}
        assert await transport.receive()=={"type":"ready"}
    asyncio.run(run())
