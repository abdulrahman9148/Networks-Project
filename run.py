import asyncio
import os
from aiohttp import web

from server.db import Storage
from server.hub import Hub
from server.api import setup_api
from server.metrics.stats import Metrics
from server.metrics.metrics_adapter import setup_routes as setup_metrics
from server.protocols.ws_adapter import ws_handler
from server.protocols.sse_adapter import sse_handler, post_handler

async def main():
    storage = Storage(os.environ.get("CHAT_DB", "chat.db"))
    hub = Hub(storage, ping_timeout=8.0, allow_guest=True)
    metrics = Metrics()
    
    hub.add_listener(metrics.record_event)

    app = web.Application()
    app['hub'] = hub
    
    setup_api(app, storage)
    setup_metrics(app, metrics)
    
    app.router.add_get('/ws', ws_handler)
    app.router.add_get('/events', sse_handler)
    app.router.add_post('/send', post_handler)
    
    app.router.add_static('/', path='client/', name='client')

    hub.start()
    
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', 8000)
    await site.start()
    
    print("Server running at http://0.0.0.0:8000")
    print("Dashboard at http://0.0.0.0:8000/dashboard")
    
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())