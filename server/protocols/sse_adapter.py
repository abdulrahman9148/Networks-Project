from aiohttp import web
import asyncio
import json
import logging
from server import message_format as mf

log = logging.getLogger("sse_adapter")

class PostConnection:
    def __init__(self, protocol="http"):
        self.user = None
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

    try:
        while True:
            msg = await queue.get()
            if msg is None:
                break
            data = f"data: {json.dumps(msg)}\n\n"
            await response.write(data.encode('utf-8'))
    except asyncio.CancelledError:
        pass
    finally:
        hub.disconnect(conn, "sse_closed")

    return response

async def post_handler(request):
    body = await request.text()
    envelope, error = mf.parse(body)
    if error:
        return web.json_response(error, status=400)

    hub = request.app['hub']
    conn = PostConnection(protocol="http")
    
    await hub.handle(conn, envelope)

    if conn.reply:
        return web.json_response(conn.reply)
    return web.json_response({"status": "ok"})