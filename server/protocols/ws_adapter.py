from aiohttp import web, WSMsgType

from server import message_format as mf


async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    async for frame in ws:
        if frame.type == WSMsgType.TEXT:
            envelope, error = mf.parse(frame.data)
            if error:
                await ws.send_json(error)
                continue
            if envelope["type"] == mf.PING:
                await ws.send_json({"type": mf.PONG})
            elif envelope["type"] == mf.MSG:
                await ws.send_json({"type": mf.ACK, "id": envelope["id"]})
            else:
                await ws.send_json(envelope)
        elif frame.type == WSMsgType.ERROR:
            break
    return ws


def create_app():
    app = web.Application()
    app.router.add_get("/ws", ws_handler)
    return app


if __name__ == "__main__":
    web.run_app(create_app(), host="0.0.0.0", port=8000)