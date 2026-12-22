"""In-process ASGI requests and SSE streams using the existing anyio dependency."""

import json as jsonlib
from urllib.parse import urlsplit

import anyio


def request(app, method, path, *, json=None, headers=None) -> tuple[int, dict[str, str], bytes]:
    """Return response status, headers and body without opening a socket.

    `headers` adds request headers; a `host` there replaces the default `testserver`.

    Example: `request(app, "POST", "/api/builds", json={"text": "a castle"})`.
    """
    return anyio.run(_exchange, app, method, path, json, None, None, headers)


def stream(app, path, *, max_events, timeout_s) -> list[bytes]:
    """Read SSE body chunks until max_events data frames or timeout_s, then disconnect.

    Comment frames do not count toward max_events. Disconnect lets a streaming app
    close its active iterator; uncooperative apps are cancelled after a short grace.
    Example: `stream(app, "/api/builds/id/events", max_events=2, timeout_s=1.0)`.
    """
    return anyio.run(_exchange, app, "GET", path, None, max_events, timeout_s)


def _scope(method, path, body, extra=None):
    url = urlsplit(path)
    named = {"host": "testserver", **(extra or {})}
    headers = [(key.encode(), value.encode()) for key, value in named.items()]
    if body:
        headers.extend(
            [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        )
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": url.path,
        "raw_path": url.path.encode(),
        "query_string": url.query.encode(),
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }


async def _collect(messages, chunks, max_events):
    status, headers, pending, count = 0, {}, b"", 0
    async for message in messages:
        if message["type"] == "http.response.start":
            status = message["status"]
            headers = {
                key.decode("latin-1"): value.decode("latin-1")
                for key, value in message.get("headers", [])
            }
            continue
        if message["type"] != "http.response.body":
            continue
        chunk = message.get("body", b"")
        if chunk:
            chunks.append(chunk)
            pending += chunk
            while b"\n\n" in pending:
                frame, pending = pending.split(b"\n\n", 1)
                count += any(line.startswith(b"data:") for line in frame.splitlines())
        if not message.get("more_body", False) or (max_events is not None and count >= max_events):
            break
    return status, headers


async def _exchange(app, method, path, payload, max_events, timeout_s, extra=None):
    body = b"" if payload is None else jsonlib.dumps(payload).encode()
    disconnected, finished = anyio.Event(), anyio.Event()
    sent_request = False
    chunks = []
    sender, messages = anyio.create_memory_object_stream(1)

    async def receive():
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": body, "more_body": False}
        await disconnected.wait()
        return {"type": "http.disconnect"}

    async def run_app():
        try:
            async with sender:
                await app(_scope(method, path, body, extra), receive, sender.send)
        finally:
            finished.set()

    status, headers = 0, {}
    async with messages, anyio.create_task_group() as tasks:
        tasks.start_soon(run_app)
        try:
            with anyio.move_on_after(timeout_s):
                if max_events is None or max_events > 0:
                    status, headers = await _collect(messages, chunks, max_events)
        finally:
            disconnected.set()
            with anyio.move_on_after(0.1):
                await finished.wait()
            tasks.cancel_scope.cancel()
    return (status, headers, b"".join(chunks)) if max_events is None else chunks
