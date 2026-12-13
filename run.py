import asyncio
import os
import ssl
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
    hub = Hub(storage, ping_timeout=60.0, allow_guest=True)
    metrics = Metrics()
    
    hub.add_listener(metrics.record_event)

    app = web.Application()
    app['hub'] = hub
    
    # Setup all your backend routes first
    setup_api(app, storage)
    setup_metrics(app, metrics)
    app.router.add_get('/ws', ws_handler)
    app.router.add_get('/events', sse_handler)
    app.router.add_post('/send', post_handler)
    
    # Serve the main HTML file
    async def index_handler(request):
        return web.FileResponse('./client/index.html')
    app.router.add_get('/', index_handler)

    # Serve the other client files (app.js, style.css, crypto.js)
    async def static_handler(request):
        filename = request.match_info['filename']
        # Block paths like ..\server.key from reaching files outside client/
        if filename != os.path.basename(filename):
            raise web.HTTPNotFound()
        filepath = os.path.join('client', filename)
        if os.path.isfile(filepath):
            return web.FileResponse(filepath)
        raise web.HTTPNotFound()
        
    app.router.add_get('/{filename}', static_handler)

    hub.start()
    
    runner = web.AppRunner(app)
    await runner.setup()
    ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ssl_context.load_cert_chain("server.pem", "server.key")
    site = web.TCPSite(runner, '0.0.0.0', 8000, ssl_context=ssl_context)
    await site.start()
    
    print("Server running at https://localhost:8000")
    print("Dashboard at https://localhost:8000/dashboard")
    
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())