import asyncio
import logging
import time
from collections import defaultdict

from ..storage.db import USERNAME_RE, dm_id
from .connection import Connection

log = logging.getLogger("chat.hub")
MAX_BODY = 64 * 1024
REPLAY_BATCH = 200


class Hub:
    def __init__(self, storage, ping_timeout=8.0, allow_guest=False):
        self.storage = storage
        self.ping_timeout = ping_timeout
        self.allow_guest = allow_guest
        self.connections = set()
        self.online = defaultdict(set)
        self._conv_locks = defaultdict(asyncio.Lock)
        self._listeners = []
        self._reaper = None

    def add_listener(self, fn):
        """fn(event: str, **info). Events: open, auth, close, message, duplicate, error."""
        self._listeners.append(fn)

    def _emit(self, event, **info):
        for fn in self._listeners:
            try:
                fn(event, **info)
            except Exception:
                log.exception("listener failed")

    def stats(self) -> dict:
        return {"connections": len(self.connections),
                "online_users": len(self.online),
                "authenticated": sum(len(s) for s in self.online.values())}

    def start(self):
        self._reaper = asyncio.create_task(self._reap_loop())

    async def stop(self):
        if self._reaper:
            self._reaper.cancel()
        for c in list(self.connections):
            self.disconnect(c, "shutdown")

    def open(self, send_fn, close_fn, protocol="ws") -> Connection:
        """Adapters call this when a socket/stream opens."""
        conn = Connection(send_fn, close_fn, protocol, on_dead=self.disconnect)
        self.connections.add(conn)
        self._emit("open", conn=conn)
        return conn

    def disconnect(self, conn, reason="closed"):
        """Idempotent. Safe to call from anywhere, any number of times."""
        if conn.closed:
            return
        conn.closed = True
        self.connections.discard(conn)
        if conn.user:
            devices = self.online.get(conn.user)
            if devices:
                devices.discard(conn)
                if not devices:
                    del self.online[conn.user]
        conn.shutdown()
        self._emit("close", conn=conn, reason=reason)

    async def _reap_loop(self):
        interval = max(0.05, min(1.0, self.ping_timeout / 4))
        while True:
            await asyncio.sleep(interval)
            now = time.monotonic()
            for c in list(self.connections):
                if now - c.last_seen > self.ping_timeout:
                    self.disconnect(c, "timeout")

    async def handle(self, conn, m: dict):
        conn.touch()
        try:
            t = m.get("type")
            if t == "hello":
                await self._on_hello(conn, m)
            elif t == "ping":
                conn.send({"type": "pong"})
            elif conn.user is None:
                self._err(conn, "not_authenticated", ref=m.get("id"))
            elif t == "msg":
                await self._on_msg(conn, m)
            elif t == "sync":
                await self._replay(conn, m.get("last_seen"))
            else:
                self._err(conn, "unknown_type", t, m.get("id"))
        except Exception:
            log.exception("handler crashed")
            self._err(conn, "internal", ref=m.get("id") if isinstance(m, dict) else None)

    def _err(self, conn, code, detail="", ref=None):
        self._emit("error", conn=conn, code=code)
        conn.send({"type": "error", "code": code, "detail": detail, "id": ref})

    async def _on_hello(self, conn, m):
        if conn.user:
            return self._err(conn, "already_authenticated")
        user = None
        token = m.get("token")
        if isinstance(token, str):
            user = await asyncio.to_thread(self.storage.user_for_token, token)
        elif self.allow_guest and isinstance(m.get("user"), str) \
                and USERNAME_RE.match(m["user"]):
            user = m["user"]
            await asyncio.to_thread(self.storage.ensure_user, user)
        if not user:
            return self._err(conn, "bad_auth")
        conn.user = user
        self.online[user].add(conn)
        self._emit("auth", conn=conn)
        conn.send({"type": "welcome", "user": user})
        await self._replay(conn, m.get("last_seen"))

    async def _replay(self, conn, cursors):
        cursors = cursors if isinstance(cursors, dict) else {}
        convs = await asyncio.to_thread(self.storage.conversations_for, conn.user)
        for conv_id, _peer, _last in convs:
            try:
                after = int(cursors.get(conv_id, 0))
            except (TypeError, ValueError):
                after = 0
            while True:
                batch = await asyncio.to_thread(
                    self.storage.messages_after, conv_id, after, REPLAY_BATCH)
                if not batch:
                    break
                conn.send({"type": "sync", "conv": conv_id, "messages": batch})
                after = batch[-1]["seq"]
        conn.send({"type": "sync_done"})

    async def _on_msg(self, conn, m):
        mid, to, body = m.get("id"), m.get("to"), m.get("body")
        if not (isinstance(mid, str) and 8 <= len(mid) <= 64):
            return self._err(conn, "bad_id", ref=mid)
        if not (isinstance(to, str) and isinstance(body, str)):
            return self._err(conn, "bad_fields", ref=mid)
        if len(body) > MAX_BODY:
            return self._err(conn, "too_large", ref=mid)
        if to == conn.user:
            return self._err(conn, "self_message", ref=mid)
        if not await asyncio.to_thread(self.storage.user_exists, to):
            return self._err(conn, "unknown_user", to, mid)

        enc = bool(m.get("enc", False))
        conv = dm_id(conn.user, to)
        async with self._conv_locks[conv]:
            rec, is_new = await asyncio.to_thread(
                self.storage.add_message, conv, conn.user, to, mid,
                conn.user, body, enc, time.time())
            conn.send({"type": "ack", "id": mid, "conv": conv,
                       "seq": rec["seq"], "ts": rec["ts"]})
            if is_new:
                payload = {"type": "msg", **rec}
                for user in (to, conn.user):          
                    for c in list(self.online.get(user, ())):
                        if c is not conn:
                            c.send(payload)
        self._emit("message" if is_new else "duplicate", conn=conn,
                   size=len(body), protocol=conn.protocol)
