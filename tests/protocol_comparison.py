import asyncio
import json
import time
from aiohttp import web, ClientSession
from server import message_format as mf

class MockHub:
    def __init__(self):
        self.conns = []
    def open(self, send_fn, close_fn, protocol):
        class MockConn:
            def __init__(self):
                self.user = None
                self.protocol = protocol
                self.closed = False
                self._send_fn = send_fn
            def touch(self): pass
            def send(self, msg): asyncio.create_task(self._send_fn(msg))
            def shutdown(self): pass
        c = MockConn()
        self.conns.append(c)
        return c
    async def handle(self, conn, m):
        conn.send({"type": "ack", "id": m.get("id")})
        for c in self.conns:
            if c is not conn and not c.closed and c.user:
                c.send({"type": "msg", **m})
    def disconnect(self, conn, reason): 
        conn.closed = True

async def test_websocket(num_msgs):
    from server.protocols.ws_adapter import create_app
    app = create_app(MockHub())
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, 'localhost', 8001)
    await site.start()

    latencies = []
    total_bytes = 0

    async with ClientSession() as session:
        async with session.ws_connect("http://localhost:8001/ws") as ws:
            for i in range(num_msgs):
                msg = mf.make_msg(to="ali", body=f"hello {i}")
                raw = json.dumps(msg)
                total_bytes += len(raw.encode('utf-8'))
                
                start = time.perf_counter()
                await ws.send_str(raw)
                await ws.receive_json()
                latencies.append((time.perf_counter() - start) * 1000)

    await runner.cleanup()
    return sum(latencies) / len(latencies), total_bytes / num_msgs

async def test_sse(num_msgs):
    from server.protocols.sse_adapter import create_app
    app = create_app(MockHub())
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, 'localhost', 8002)
    await site.start()

    latencies = []
    total_bytes = 0

    async with ClientSession() as session:
        queue = asyncio.Queue()
        async def listen():
            try:
                async with session.get("http://localhost:8002/events?user=ali") as resp:
                    async for line in resp.content:
                        text = line.decode('utf-8').strip()
                        if text.startswith("data: "):
                            await queue.put(text[6:])
            except Exception as e:
                print("Listen error:", e)

        listen_task = asyncio.create_task(listen())
        await asyncio.sleep(1.0)

        for i in range(num_msgs):
            msg = mf.make_msg(to="ali", body=f"hello {i}")
            raw = json.dumps(msg)
            total_bytes += len(raw.encode('utf-8'))

            start = time.perf_counter()
            async with session.post("http://localhost:8002/send?user=ali", data=raw) as resp:
                await resp.json()
                try:
                    await asyncio.wait_for(queue.get(), timeout=2.0)
                except asyncio.TimeoutError:
                    print(f"Timeout waiting for message {i}")
                    break
            latencies.append((time.perf_counter() - start) * 1000)
            await asyncio.sleep(0.01)

        listen_task.cancel()

    await runner.cleanup()
    if not latencies:
        return 0, 0
    return sum(latencies) / len(latencies), total_bytes / num_msgs

async def main():
    num_msgs = 100
    print(f"Running comparison with {num_msgs} messages...\n")

    ws_lat, ws_bytes = await test_websocket(num_msgs)
    print(f"WebSocket  -> Avg Latency: {ws_lat:.2f} ms | Avg Bytes: {ws_bytes:.2f} B/msg")

    sse_lat, sse_bytes = await test_sse(num_msgs)
    print(f"HTTP / SSE -> Avg Latency: {sse_lat:.2f} ms | Avg Bytes: {sse_bytes:.2f} B/msg")

if __name__ == "__main__":
    asyncio.run(main())