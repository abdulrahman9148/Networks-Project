import asyncio

from aiohttp import web


def _json_error(code, status):
    return web.json_response({"error": code}, status=status)


async def _body(request):
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def setup_api(app: web.Application, storage):
    async def authed(request):
        h = request.headers.get("Authorization", "")
        token = h[7:] if h.startswith("Bearer ") else ""
        return await asyncio.to_thread(storage.user_for_token, token) if token else None

    async def register(request):
        d = await _body(request)
        u, p = d.get("username"), d.get("password")
        if not (isinstance(u, str) and isinstance(p, str)):
            return _json_error("bad_fields", 400)
        try:
            created = await asyncio.to_thread(storage.register, u, p)
        except ValueError as e:
            return _json_error(str(e), 400)
        if not created:
            return _json_error("username_taken", 409)
        token = await asyncio.to_thread(storage.login, u, p)
        return web.json_response({"token": token, "username": u}, status=201)

    async def login(request):
        d = await _body(request)
        u, p = d.get("username"), d.get("password")
        if not (isinstance(u, str) and isinstance(p, str)):
            return _json_error("bad_fields", 400)
        token = await asyncio.to_thread(storage.login, u, p)
        if not token:
            return _json_error("wrong_credentials", 401)
        return web.json_response({"token": token, "username": u})

    async def users(request):
        if not await authed(request):
            return _json_error("unauthorized", 401)
        return web.json_response(await asyncio.to_thread(storage.all_users))

    async def conversations(request):
        user = await authed(request)
        if not user:
            return _json_error("unauthorized", 401)
        rows = await asyncio.to_thread(storage.conversations_for, user)
        return web.json_response([{"conv": c, "peer": p, "last_seq": s} for c, p, s in rows])

    async def history(request):
        user = await authed(request)
        if not user:
            return _json_error("unauthorized", 401)
        conv = request.query.get("conv", "")
        if not storage.is_member(conv, user):
            return _json_error("forbidden", 403)
        try:
            after = int(request.query.get("after", 0))
            limit = min(int(request.query.get("limit", 500)), 1000)
        except ValueError:
            return _json_error("bad_params", 400)
        msgs = await asyncio.to_thread(storage.messages_after, conv, after, limit)
        return web.json_response({"messages": msgs})

    app.router.add_post("/api/register", register)
    app.router.add_post("/api/login", login)
    app.router.add_get("/api/users", users)
    app.router.add_get("/api/conversations", conversations)
    app.router.add_get("/api/history", history)
