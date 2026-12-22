"""Tests for the shared in-process ASGI request and stream helper."""

import anyio
import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from tests import asgi


def test_asgi_json_round_trip():
    async def app(scope, receive, send):
        assert scope["method"] == "POST"
        assert scope["path"] == "/echo"
        assert scope["query_string"] == b"item=1"
        message = await receive()
        await send({"type": "http.response.start", "status": 201, "headers": [(b"x-test", b"ok")]})
        await send({"type": "http.response.body", "body": message["body"]})

    status, headers, body = asgi.request(app, "POST", "/echo?item=1", json={"text": "castle"})
    assert (status, headers, body) == (201, {"x-test": "ok"}, b'{"text": "castle"}')


@pytest.mark.parametrize("max_events,timeout_s", [(2, 1.0), (10, 0.02)])
def test_asgi_streaming_response_disconnect(max_events, timeout_s):
    app = FastAPI()
    closed = []

    @app.get("/events")
    async def events():
        async def generate():
            try:
                yield b"data: one\n\n"
                yield b"data: two\n\n"
                await anyio.sleep_forever()
            finally:
                closed.append(True)

        return StreamingResponse(generate(), media_type="text/event-stream")

    chunks = asgi.stream(app, "/events", max_events=max_events, timeout_s=timeout_s)
    assert b"".join(chunks) == b"data: one\n\ndata: two\n\n"
    assert closed == [True]


def test_asgi_stream_frames_across_chunks_and_idle_comments():
    disconnected = []

    async def app(scope, receive, send):
        await receive()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        for chunk in (b": keepalive\n\n", b"data: o", b"ne\n\n", b"data: two\n\n"):
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
        assert (await receive())["type"] == "http.disconnect"
        disconnected.append(True)

    chunks = asgi.stream(app, "/events", max_events=2, timeout_s=1.0)
    assert b"".join(chunks) == b": keepalive\n\ndata: one\n\ndata: two\n\n"
    assert disconnected == [True]
