from aiohttp import web
import asyncio
import json
import logging
from server import message_format as mf

log = logging.getLogger("sse_adapter")

class PostConnection:
    def __init__(self, user, protocol="http"):
        self.user = user
        self.protocol = protocol
        self.closed = False
        self.reply = None
        
    def touch(self): 
        pass
        
    def send(self, msg):
        self.reply = msg
        
    def shutdown(self): 
        pass

async def sse_handler(request):
    hub = request.app['hub']
    queue = asyncio.Queue()

    response = web.StreamResponse(
        status=200,
        headers={
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'Access-Control-Allow-Origin': '*'
        }
    )
    await response.prepare(request)

    async def send_fn(msg):
        await queue.put(msg)

    async def close_fn():
        await queue.put(None)

    conn = hub.open(send_fn, close_fn, protocol="sse")

    user = request.query.get('user')
    if user:
        await hub.handle(conn, {"type": "hello", "user": user, "last_seen": {}})

    async def keep_alive():
        while True:
            await asyncio.sleep(15)
            await queue.put("KEEP_ALIVE")

    keep_alive_task = asyncio.create_task(keep_alive())

    try:
        while True:
            msg = await queue.get()
            if msg is None:
                break
            try:
                if msg == "KEEP_ALIVE":
                    await response.write(b": keep-alive\n\n")
                else:
                    data = f"data: {json.dumps(msg)}\n\n"
                    await response.write(data.encode('utf-8'))
            except (ConnectionResetError, RuntimeError):
                break
    except asyncio.CancelledError:
        pass
    finally:
        keep_alive_task.cancel()
        hub.disconnect(conn, "sse_closed")

    return response

async def post_handler(request):
    user = request.query.get('user')
    if not user:
        return web.json_response({"error": "Missing user"}, status=400)

    body = await request.text()
    envelope, error = mf.parse(body)
    if error:
        return web.json_response(error, status=400)

    hub = request.app['hub']
    conn = PostConnection(user=user, protocol="http")

    await hub.handle(conn, envelope)

    if conn.reply:
        return web.json_response(conn.reply)
    return web.json_response({"status": "ok"})