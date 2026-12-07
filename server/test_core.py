import asyncio
import os
import tempfile

from server.core.hub import Hub
from server.storage.db import Storage, dm_id


class FakeClient:

    def __init__(self, hub, name, last_seen=None):
        self.hub, self.name, self.inbox, self.fail, self.closed = hub, name, [], False, False
        self.conn = hub.open(self._send, self._close, "fake")
        self._last_seen = last_seen or {}

    async def _send(self, m):
        if self.fail:
            raise ConnectionResetError("simulated dead socket")
        self.inbox.append(m)

    async def _close(self):
        self.closed = True

    async def hello(self):
        await self.hub.handle(self.conn, {"type": "hello", "user": self.name,
                                          "last_seen": self._last_seen})

    async def send(self, to, body, mid):
        await self.hub.handle(self.conn, {"type": "msg", "id": mid, "to": to, "body": body})

    def received(self):
        """All chat messages received (live + replayed), as the client would see them."""
        out = []
        for m in self.inbox:
            if m["type"] == "msg":
                out.append(m)
            elif m["type"] == "sync":
                out.extend(m["messages"])
        return out

    def acks(self):
        return [m for m in self.inbox if m["type"] == "ack"]


async def settle():
    await asyncio.sleep(0.1)


async def main():
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "t.db")
    storage = Storage(path)
    hub = Hub(storage, ping_timeout=0.4, allow_guest=True)
    hub.start()
    conv = dm_id("alice", "bob")

    a, b = FakeClient(hub, "alice"), FakeClient(hub, "bob")
    await a.hello(); await b.hello()
    await a.send("bob", "hi", "a-0000001")
    await b.send("alice", "hello back", "b-0000001")
    await settle()
    assert [m["body"] for m in b.received()] == ["hi"]
    assert [m["body"] for m in a.received()] == ["hello back"]
    assert a.acks()[0]["seq"] == 1 and b.acks()[0]["seq"] == 2
    print("PASS two-way exchange + ack")

    await a.send("bob", "retry me", "a-0000002")
    await a.send("bob", "retry me", "a-0000002")
    await settle()
    assert [m["body"] for m in b.received()].count("retry me") == 1
    assert len(a.acks()) == 3 and a.acks()[1]["seq"] == a.acks()[2]["seq"]
    print("PASS no duplication on retry")

    last = max(m["seq"] for m in b.received())
    hub.disconnect(b.conn, "airplane_mode")
    for i in range(100):
        await a.send("bob", f"offline-{i}", f"a-off-{i:05d}")
    await settle()
    b2 = FakeClient(hub, "bob", last_seen={conv: last})
    await b2.hello()
    await settle()
    got = b2.received()
    assert [m["seq"] for m in got] == list(range(last + 1, last + 101)), "gap or duplicate"
    assert [m["body"] for m in got] == [f"offline-{i}" for i in range(100)], "wrong order"
    print("PASS 100 offline messages replayed once each, in order")

    c = FakeClient(hub, "carol")
    await c.hello()
    c.fail = True
    await a.send("carol", "are you there?", "a-carol-01")
    await settle()
    assert c.conn.closed and hub.stats()["connections"] == 2
    await a.send("bob", "still fine", "a-after-01")
    await settle()
    assert b2.received()[-1]["body"] == "still fine"
    print("PASS dead socket removed, others unaffected")

    silent = FakeClient(hub, "dave")
    await silent.hello()
    for _ in range(6):
        await asyncio.sleep(0.15)
        await hub.handle(a.conn, {"type": "ping"})
    assert silent.conn.closed and not a.conn.closed
    print("PASS silent client reaped by heartbeat timeout")

    await hub.handle(a.conn, {"type": "msg", "id": "x", "to": 5, "body": None})
    await hub.handle(a.conn, {"type": "nope"})
    await settle()
    assert {m["code"] for m in a.inbox if m["type"] == "error"} >= {"bad_id", "unknown_type"}
    print("PASS malformed input answered with errors")

    total = len(storage.messages_after(conv, 0, 1000))
    await hub.stop(); storage.close()
    again = Storage(path)
    assert len(again.messages_after(conv, 0, 1000)) == total == 104
    again.close()
    print("PASS messages survive a server restart")

    s = Storage(os.path.join(tmp, "acc.db"))
    assert s.register("omar", "secret1") and not s.register("omar", "other")
    assert s.login("omar", "wrong") is None and s.login("omar", "secret1")
    raw = s._db.execute("SELECT pw_hash FROM users").fetchone()[0]
    assert b"secret1" not in raw
    print("PASS register/login, wrong password rejected, no plaintext")
    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
