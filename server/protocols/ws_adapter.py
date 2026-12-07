from aiohttp import web, WSMsgType
import json
import logging

from server import message_format as mf

log = logging.getLogger("ws_adapter")

async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    
    hub = request.app['hub']

    async def send_fn(msg):
        await ws.send_json(msg)

    async def close_fn():
        await ws.close()

    conn = hub.open(send_fn, close_fn, protocol="ws")

    async for frame in ws:
        if frame.type == WSMsgType.TEXT:
            try:
                envelope, error = mf.parse(frame.data)
                if error:
                    conn.send(error)
                    continue
                
                await hub.handle(conn, envelope)
                
            except Exception as e:
                log.error(f"Error handling message: {e}")
                conn.send(mf.make_error(1000, "Internal server error"))
                
        elif frame.type == WSMsgType.ERROR:
            break

    hub.disconnect(conn, "ws_closed")
    return ws

def create_app(hub_instance=None):
    app = web.Application()
    if hub_instance:
        app['hub'] = hub_instance
    app.router.add_get("/ws", ws_handler)
    return app