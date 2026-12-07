import asyncio
import time
from aiohttp import web, ClientSession
from server.metrics.stats import Metrics
from server.metrics.metrics_adapter import setup_routes

async def main():
    app = web.Application()
    metrics = Metrics()
    setup_routes(app, metrics)

    metrics.record_event("open", conn=type("Conn", (), {"protocol": "ws"})())
    metrics.record_event("message", size=50)
    metrics.record_event("message", size=100)
    metrics.record_event("message", size=150)
    metrics.record_event("message", size=200)
    metrics.record_event("message", size=250)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, 'localhost', 8000)
    await site.start()

    print("Dashboard running at http://localhost:8000/dashboard")
    print("Waiting 1.1 seconds for metrics window to update...")
    await asyncio.sleep(1.1)

    async with ClientSession() as session:
        async with session.get("http://localhost:8000/metrics") as resp:
            print("Metrics JSON:", await resp.json())
        async with session.get("http://localhost:8000/dashboard") as resp:
            print("Dashboard status:", resp.status)

    await runner.cleanup()

if __name__ == "__main__":
    asyncio.run(main())