import asyncio
import json
from aiohttp import web, ClientSession
from server.protocols.sse_adapter import create_app
from server import message_format as mf

class MockHub:
    def __init__(self):
        self.conns = []
        self.online = {}

    def open(self, send_fn, close_fn, protocol):
        class MockConn:
            def __init__(self):
                self.user = None
                self.protocol = protocol
                self.closed = False
                self._send_fn = send_fn
            def touch(self): 
                pass
            def send(self, msg):
                asyncio.create_task(self._send_fn(msg))
            def shutdown(self): 
                pass
        c = MockConn()
        self.conns.append(c)
        return c

    async def handle(self, conn, m):
        conn.send({"type": "ack", "id": m.get("id"), "seq": 1, "ts": 12345})
        for c in self.conns:
            if c is not conn and not c.closed and c.user:
                c.send({"type": "msg", **m})

    def disconnect(self, conn, reason):
        conn.closed = True
        print(f"Connection closed: {reason}")

async def main():
    hub = MockHub()
    app = create_app(hub)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, 'localhost', 8000)
    await site.start()

    print("Server started on http://localhost:8000")

    async with ClientSession() as session:
        async def listen():
            async with session.get("http://localhost:8000/events?user=ali") as resp:
                async for line in resp.content:
                    text = line.decode('utf-8').strip()
                    if text.startswith("data: "):
                        print("SSE Received:", text[6:])

        listen_task = asyncio.create_task(listen())
        await asyncio.sleep(0.5)

        msg = mf.make_msg(to="sara", body="hello sse")
        async with session.post("http://localhost:8000/send?user=ali", json=msg) as resp:
            print("POST Reply:", await resp.json())

        await asyncio.sleep(1)
        listen_task.cancel()

    await runner.cleanup()

if __name__ == "__main__":
    asyncio.run(main())