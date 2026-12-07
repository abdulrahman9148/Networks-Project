import asyncio
from aiohttp import web
from server.hub import Hub
from server.storage import Storage
from server.metrics.stats import Metrics
from server.metrics.metrics_adapter import setup_routes
from server.protocols.ws_adapter import create_app as ws_app
from server.protocols.sse_adapter import create_app as sse_app

async def main():
    print("Starting server...")
    
    storage = Storage()
    await storage.init_db()
    
    hub = Hub(storage)
    metrics = Metrics()
    hub.add_listener(metrics.record_event)
    
    app = web.Application()
    
    app['hub'] = hub
    app['metrics'] = metrics
    
    setup_routes(app, metrics)
    
    ws = ws_app(hub)
    app.router.add_get('/ws', ws.router['/ws']._routes[0].handler)
    
    sse = sse_app(hub)
    app.router.add_get('/events', sse.router['/events']._routes[0].handler)
    app.router.add_post('/send', sse.router['/send']._routes[0].handler)
    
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