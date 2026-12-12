import asyncio
import os
import socket
from aiohttp import web

from server.db import Storage
from server.hub import Hub
from server.api import setup_api
from server.metrics.stats import Metrics
from server.metrics.metrics_adapter import setup_routes as setup_metrics
from server.protocols.ws_adapter import ws_handler
from server.protocols.sse_adapter import sse_handler, post_handler

async def main():
    def get_local_ip():
        """Detect the LAN IPv4 address used to reach the network."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(2.0)
                sock.connect(("8.8.8.8", 80))
                return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"

    local_ip = get_local_ip()
    local_url = f"http://{local_ip}:8000/"

    # Generate the QR image for this server's LAN address whenever the app starts.
    try:
        import qrcode

        qr_image = qrcode.make(local_url)
        qr_image.save(os.path.join("client", "connect_qr.png"))
    except ImportError:
        print("QR code image was not regenerated: install qrcode with Pillow.")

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

    async def local_address_handler(request):
        return web.json_response({"ip": local_ip, "url": local_url})

    app.router.add_get('/api/local-address', local_address_handler)
    
    # Serve the main HTML file
    async def index_handler(request):
        return web.FileResponse('./client/index.html')
    app.router.add_get('/', index_handler)

    # Serve the other client files (app.js, style.css, crypto.js)
    async def static_handler(request):
        filename = request.match_info['filename']
        filepath = os.path.join('client', filename)
        if os.path.exists(filepath) and os.path.isfile(filepath):
            return web.FileResponse(filepath)
        raise web.HTTPNotFound()
        
    app.router.add_get('/{filename}', static_handler)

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
