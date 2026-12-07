import asyncio
import itertools
import logging
import time

log = logging.getLogger("chat.conn")
_ids = itertools.count(1)
_bg_tasks = set()


class Connection:
    def __init__(self, send_fn, close_fn, protocol, on_dead, queue_size=1000, send_timeout=5.0):
        self.id = next(_ids)
        self.protocol = protocol
        self.user = None
        self.closed = False
        self.last_seen = time.monotonic()
        self._send_fn = send_fn
        self._close_fn = close_fn
        self._on_dead = on_dead
        self._send_timeout = send_timeout
        self._queue = asyncio.Queue(queue_size)
        self._writer = asyncio.create_task(self._write_loop())

    def touch(self):
        self.last_seen = time.monotonic()

    def send(self, msg: dict):
        if self.closed:
            return
        try:
            self._queue.put_nowait(msg)
        except asyncio.QueueFull:
            self._on_dead(self, "slow_consumer")

    async def _write_loop(self):
        try:
            while True:
                msg = await self._queue.get()
                await asyncio.wait_for(self._send_fn(msg), self._send_timeout)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.info("conn %s write failed: %r", self.id, exc)
            self._on_dead(self, "write_failed")

    def shutdown(self):
        if self._writer is not asyncio.current_task():
            self._writer.cancel()
        task = asyncio.create_task(self._close_quietly())
        _bg_tasks.add(task)
        task.add_done_callback(_bg_tasks.discard)

    async def _close_quietly(self):
        try:
            await self._close_fn()
        except Exception:
            pass
