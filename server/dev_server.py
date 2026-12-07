"""
server/dev_server.py  (Person A - TEMPORARY stand-in for B's adapters)

Lets you run and test the core before B's protocol adapters land.
It exposes ONE WebSocket endpoint (/ws, JSON text frames) plus A's /api routes.
Once B's adapters exist, they do exactly what ws_handler does here:
    conn = hub.open(send_fn, close_fn, "ws")  ->  hub.handle(conn, dict) per message
    ->  hub.disconnect(conn) when the socket ends.

Run from the repo root:   python -m server.dev_server
Env: CHAT_DB=chat.db  PORT=8080  ALLOW_GUEST=1 (login with just a name)  PING_TIMEOUT=8
"""
import json
import logging
import os
import socket

from aiohttp import WSMsgType, web

from .core.api import setup_api
from .core.hub import Hub
from .storage.db import Storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")


async def ws_handler(request):
    hub = request.app["hub"]
    ws = web.WebSocketResponse(max_msg_size=1 << 20)
    await ws.prepare(request)
    conn = hub.open(ws.send_json, ws.close, "ws")
    try:
        async for frame in ws:
            if frame.type == WSMsgType.TEXT:
                try:
                    msg = json.loads(frame.data)
                    if not isinstance(msg, dict):
                        raise ValueError
                except ValueError:
                    conn.send({"type": "error", "code": "bad_json"})
                    continue
                await hub.handle(conn, msg)
            elif frame.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                break
    finally:
        hub.disconnect(conn, "closed")   # closed tab / dropped socket: only this client
    return ws


async def stats_handler(request):
    return web.json_response(request.app["hub"].stats())


def make_app():
    storage = Storage(os.environ.get("CHAT_DB", "chat.db"))
    hub = Hub(storage,
              ping_timeout=float(os.environ.get("PING_TIMEOUT", 8)),
              allow_guest=os.environ.get("ALLOW_GUEST") == "1")
    app = web.Application()
    app["hub"] = hub
    setup_api(app, storage)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/stats", stats_handler)

    async def on_start(app):
        hub.start()

    async def on_stop(app):
        await hub.stop()
        storage.close()

    app.on_startup.append(on_start)
    app.on_cleanup.append(on_stop)
    return app


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print(f"Server on http://{lan_ip()}:{port}  (ws path: /ws)")
    web.run_app(make_app(), host="0.0.0.0", port=port, print=None)
