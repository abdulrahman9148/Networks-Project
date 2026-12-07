from aiohttp import web
import os

async def get_metrics(request):
    metrics = request.app['metrics']
    return web.json_response(metrics.get_stats())

async def get_dashboard(request):
    path = os.path.join(os.path.dirname(__file__), 'dashboard.html')
    return web.FileResponse(path)

def setup_routes(app, metrics_instance):
    app['metrics'] = metrics_instance
    app.router.add_get('/metrics', get_metrics)
    app.router.add_get('/dashboard', get_dashboard)