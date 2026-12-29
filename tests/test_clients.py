import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest

from app.paths import config
from services.clients import ServiceError, online


@pytest.mark.parametrize("stream", [False, True])
def test_loopback(stream):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert self.path == "/v1/chat/completions" and req["stream"] == stream
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
            self.end_headers()
            data = json.dumps(
                {
                    "choices": [
                        {
                            "index": 0,
                            ("delta" if stream else "message"): {
                                "content": "你好",
                                "role": "assistant",
                            },
                        }
                    ]
                }
            )
            self.wfile.write(
                (("data: " + data + "\n\ndata: [DONE]\n\n") if stream else data).encode()
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        cfg = config("default") | dict(
            url=f"http://127.0.0.1:{server.server_port}/v1", stream=stream
        )
        try:
            assert (
                "".join(online(cfg, [dict(role="user", content="你好")], "mock", Event())) == "你好"
            )
        finally:
            server.shutdown()


def test_missing():
    with pytest.raises(ServiceError):
        list(online(config("default"), [], "", Event()))


def test_failure_without_leaking_content():
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        port = server.server_port
    cfg = config("default") | dict(url=f"http://127.0.0.1:{port}/v1", timeout=0.2)
    with pytest.raises(ServiceError) as e:
        list(online(cfg, [dict(role="user", content="dummy")], "mock", Event()))
    assert "mock" not in str(e.value) and "dummy" not in str(e.value)


def test_keyring_roundtrip():
    import uuid

    from services.credentials import read, write

    name = uuid.uuid4().hex
    url = "https://example.invalid"
    value = uuid.uuid4().hex
    try:
        write(name, url, value)
        assert read(name, url) == value
    finally:
        write(name, url, "")
    assert not read(name, url)
