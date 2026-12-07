import asyncio
import json
from aiohttp import web, ClientSession

from server.protocols.ws_adapter import create_app
from server import message_format as mf

class MockHub:
    def open(self, send_fn, close_fn, protocol):
        class MockConn:
            def __init__(self):
                self.user = "test_user"
                self.protocol = protocol
                self.closed = False
                self._send_fn = send_fn
                
            def touch(self):
                pass
                
            def send(self, msg):
                asyncio.create_task(self._send_fn(msg))
                
        return MockConn()

    async def handle(self, conn, m):
        conn.send({"type": "ack", "id": m.get("id"), "seq": 1, "ts": 12345})

    def disconnect(self, conn, reason):
        print(f"Connection closed: {reason}")

async def main():
    app = create_app(MockHub())
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, 'localhost', 8000)
    await site.start()

    print("Server started on http://localhost:8000/ws")

    async with ClientSession() as session:
        async with session.ws_connect("http://localhost:8000/ws") as ws:
            await ws.send_str("not json")
            print("Sent bad JSON. Reply:", await ws.receive_json())

            msg = mf.make_msg(to="ali", body="hi")
            await ws.send_str(json.dumps(msg))
            print("Sent valid msg. Reply:", await ws.receive_json())

    await runner.cleanup()

if __name__ == "__main__":
    asyncio.run(main())