import argparse
import asyncio
import json
import sys
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import aiohttp


@dataclass
class CheckResult:
    name: str
    passed: bool
    details: dict = field(default_factory=dict)


def _extract_msg_id(raw_text: str) -> str | None:
    try:
        data = json.loads(raw_text)
        if isinstance(data, dict):
            for key in ("msg_id", "id", "message_id", "seq_id"):
                if key in data and data[key] is not None:
                    return str(data[key])
            # Nested payload support if server wraps message inside {"data": {...}}
            if isinstance(data.get("payload"), dict):
                for key in ("msg_id", "id", "message_id"):
                    if key in data["payload"] and data["payload"][key] is not None:
                        return str(data["payload"][key])
    except json.JSONDecodeError:
        pass
    return None


async def _reader_loop(
    ws: aiohttp.ClientWebSocketResponse,
    conn_id: str,
    seen_per_conn: dict[str, Counter],
    seen_global: Counter,
    events: list[str],
    stop_event: asyncio.Event,
) -> None:
    try:
        while not stop_event.is_set():
            msg = await ws.receive(timeout=0.5)
            if msg.type == aiohttp.WSMsgType.TEXT:
                mid = _extract_msg_id(msg.data)
                if mid:
                    seen_per_conn[conn_id][mid] += 1
                    seen_global[mid] += 1
            elif msg.type in (
                aiohttp.WSMsgType.CLOSED,
                aiohttp.WSMsgType.CLOSE,
                aiohttp.WSMsgType.ERROR,
            ):
                events.append(f"{conn_id}: closed/error ({msg.type})")
                break
    except asyncio.TimeoutError:
        # Normal poll timeout while waiting for more messages
        return
    except asyncio.CancelledError:
        return
    except Exception as exc:
        events.append(f"{conn_id}: reader exception {type(exc).__name__}: {exc}")


async def test_delivery_and_duplicates(
    session: aiohttp.ClientSession,
    ws_url: str,
    clients: int,
    messages_per_client: int,
    recv_timeout: float,
    allow_broadcast: bool,
) -> CheckResult:
    sent_ids: set[str] = set()
    seen_per_conn: dict[str, Counter] = defaultdict(Counter)
    seen_global: Counter = Counter()
    events: list[str] = []
    stop_event = asyncio.Event()

    conns: list[tuple[str, aiohttp.ClientWebSocketResponse, asyncio.Task]] = []
    try:
        for i in range(clients):
            conn_id = f"c-{i}"
            ws = await session.ws_connect(ws_url, heartbeat=15.0)
            reader = asyncio.create_task(
                _reader_loop(ws, conn_id, seen_per_conn, seen_global, events, stop_event)
            )
            conns.append((conn_id, ws, reader))

        # Send messages across all connected clients
        for seq in range(messages_per_client):
            for i, (conn_id, ws, _) in enumerate(conns):
                mid = f"deliv-{i}-{seq}-{uuid.uuid4().hex[:8]}"
                sent_ids.add(mid)
                await ws.send_json(
                    {
                        "sender": conn_id,
                        "msg_id": mid,
                        "seq": seq,
                        "body": f"rubric check {seq}",
                    }
                )
            await asyncio.sleep(0.02)

        # Allow in-flight messages to arrive
        deadline = time.perf_counter() + recv_timeout
        while time.perf_counter() < deadline:
            if sent_ids.issubset(seen_global.keys()):
                break
            await asyncio.sleep(0.05)

        stop_event.set()
        for _, ws, reader in conns:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
            await ws.close()
    except Exception as exc:
        stop_event.set()
        for _, ws, reader in conns:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
            if not ws.closed:
                await ws.close()
        return CheckResult(
            name="delivery_and_duplicates",
            passed=False,
            details={"error": f"{type(exc).__name__}: {exc}", "events": events},
        )

    missing = sorted(sent_ids - set(seen_global.keys()))

    per_conn_dups: dict[str, int] = {}
    for conn_id, counter in seen_per_conn.items():
        dups = sum(count - 1 for count in counter.values() if count > 1)
        if dups > 0:
            per_conn_dups[conn_id] = dups

    global_dups = sum(count - 1 for count in seen_global.values() if count > 1)
    dup_violations = per_conn_dups if allow_broadcast else {"global_dups": global_dups}
    has_duplicates = bool(per_conn_dups) if allow_broadcast else (global_dups > 0)

    passed = (len(missing) == 0) and (not has_duplicates) and (len(events) == 0)
    return CheckResult(
        name="delivery_and_duplicates",
        passed=passed,
        details={
            "sent_count": len(sent_ids),
            "unique_received_count": len(seen_global),
            "missing_count": len(missing),
            "missing_sample": missing[:10],
            "duplicates": dup_violations,
            "events": events,
        },
    )


async def test_reconnect(
    session: aiohttp.ClientSession,
    ws_url: str,
    recv_timeout: float,
) -> CheckResult:
    sent_ids: set[str] = set()
    seen_global: Counter = Counter()
    seen_per_conn: dict[str, Counter] = defaultdict(Counter)
    events: list[str] = []
    stop_event = asyncio.Event()

    try:
        # Session 1: send, close cleanly, then reconnect
        ws1 = await session.ws_connect(ws_url, heartbeat=15.0)
        r1 = asyncio.create_task(
            _reader_loop(ws1, "reconn-1", seen_per_conn, seen_global, events, stop_event)
        )
        m1 = f"reconn-pre-{uuid.uuid4().hex[:8]}"
        sent_ids.add(m1)
        await ws1.send_json({"sender": "reconn-client", "msg_id": m1, "body": "before reconnect"})
        await asyncio.sleep(0.2)
        await ws1.close()
        stop_event.set()
        r1.cancel()
        await asyncio.gather(r1, return_exceptions=True)

        # Session 2: new connection after reconnect
        stop_event = asyncio.Event()
        ws2 = await session.ws_connect(ws_url, heartbeat=15.0)
        r2 = asyncio.create_task(
            _reader_loop(ws2, "reconn-2", seen_per_conn, seen_global, events, stop_event)
        )
        m2 = f"reconn-post-{uuid.uuid4().hex[:8]}"
        sent_ids.add(m2)
        await ws2.send_json({"sender": "reconn-client", "msg_id": m2, "body": "after reconnect"})

        deadline = time.perf_counter() + recv_timeout
        while time.perf_counter() < deadline:
            if m2 in seen_global:
                break
            await asyncio.sleep(0.05)

        stop_event.set()
        r2.cancel()
        await asyncio.gather(r2, return_exceptions=True)
        await ws2.close()
    except Exception as exc:
        return CheckResult(
            name="reconnect",
            passed=False,
            details={"error": f"{type(exc).__name__}: {exc}", "events": events},
        )

    post_received = m2 in seen_global
    return CheckResult(
        name="reconnect",
        passed=post_received,
        details={
            "post_reconnect_msg_received": post_received,
            "sent_ids": sorted(sent_ids),
            "received_ids": sorted(seen_global.keys()),
            "events": events,
        },
    )


async def test_killed_client_resilience(
    session: aiohttp.ClientSession,
    ws_url: str,
    survivors: int,
    messages_per_survivor: int,
    recv_timeout: float,
) -> CheckResult:
    sent_ids: set[str] = set()
    seen_per_conn: dict[str, Counter] = defaultdict(Counter)
    seen_global: Counter = Counter()
    events: list[str] = []
    stop_event = asyncio.Event()

    survivor_conns: list[tuple[str, aiohttp.ClientWebSocketResponse, asyncio.Task]] = []
    victim_ws: aiohttp.ClientWebSocketResponse | None = None

    try:
        # Connect a victim client that will be abruptly killed (no close handshake)
        victim_ws = await session.ws_connect(ws_url, heartbeat=15.0)
        await victim_ws.send_json(
            {"sender": "victim-0", "msg_id": f"vic-{uuid.uuid4().hex[:8]}", "body": "about to drop"}
        )

        # Connect healthy survivor clients
        for i in range(survivors):
            conn_id = f"surv-{i}"
            ws = await session.ws_connect(ws_url, heartbeat=15.0)
            reader = asyncio.create_task(
                _reader_loop(ws, conn_id, seen_per_conn, seen_global, events, stop_event)
            )
            survivor_conns.append((conn_id, ws, reader))

        # Abruptly kill underlying transport without sending WebSocket close frame
        if victim_ws._writer is not None:
            victim_ws._writer.transport.abort()
        victim_ws._closed = True

        # Survivors continue sending after the abrupt kill
        for seq in range(messages_per_survivor):
            for conn_id, ws, _ in survivor_conns:
                mid = f"surv-{conn_id}-{seq}-{uuid.uuid4().hex[:8]}"
                sent_ids.add(mid)
                await ws.send_json(
                    {
                        "sender": conn_id,
                        "msg_id": mid,
                        "seq": seq,
                        "body": "post-kill message",
                    }
                )
            await asyncio.sleep(0.02)

        deadline = time.perf_counter() + recv_timeout
        while time.perf_counter() < deadline:
            if sent_ids.issubset(seen_global.keys()):
                break
            await asyncio.sleep(0.05)

        stop_event.set()
        for _, ws, reader in survivor_conns:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
            await ws.close()
    except Exception as exc:
        stop_event.set()
        for _, ws, reader in survivor_conns:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
            if not ws.closed:
                await ws.close()
        return CheckResult(
            name="killed_client_resilience",
            passed=False,
            details={"error": f"{type(exc).__name__}: {exc}", "events": events},
        )

    missing = sorted(sent_ids - set(seen_global.keys()))
    passed = (len(missing) == 0) and (len(events) == 0)
    return CheckResult(
        name="killed_client_resilience",
        passed=passed,
        details={
            "survivor_sent_count": len(sent_ids),
            "survivor_received_count": len(set(seen_global.keys()) & sent_ids),
            "missing_after_kill": missing,
            "events": events,
        },
    )


async def run_rubric_suite(
    host: str,
    port: int,
    path: str,
    clients: int,
    messages: int,
    recv_timeout: float,
    session_timeout: float,
    allow_broadcast: bool,
) -> dict:
    norm_path = path if path.startswith("/") else f"/{path}"
    ws_url = f"ws://{host}:{port}{norm_path}"
    timeout = aiohttp.ClientTimeout(total=session_timeout)

    start = time.perf_counter()
    results: list[CheckResult] = []
    async with aiohttp.ClientSession(timeout=timeout) as session:
        results.append(
            await test_delivery_and_duplicates(
                session, ws_url, clients, messages, recv_timeout, allow_broadcast
            )
        )
        results.append(await test_reconnect(session, ws_url, recv_timeout))
        results.append(
            await test_killed_client_resilience(
                session, ws_url, max(2, clients), messages, recv_timeout
            )
        )

    elapsed = round(time.perf_counter() - start, 4)
    all_passed = all(r.passed for r in results)

    return {
        "target": ws_url,
        "all_passed": all_passed,
        "elapsed_sec": elapsed,
        "checks": [
            {"name": r.name, "passed": r.passed, "details": r.details} for r in results
        ],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Automated rubric test runner for messaging server")
    parser.add_argument("--host", required=True, help="Target server IP or hostname")
    parser.add_argument("--port", type=int, default=8080, help="Target server port")
    parser.add_argument("--path", default="/ws", help="WebSocket endpoint path")
    parser.add_argument("--clients", type=int, default=4, help="Number of concurrent test clients")
    parser.add_argument("--messages", type=int, default=10, help="Messages sent per client")
    parser.add_argument("--recv-timeout", type=float, default=5.0, help="Drain/receive timeout (sec)")
    parser.add_argument("--timeout", type=float, default=30.0, help="Session total timeout (sec)")
    parser.add_argument(
        "--allow-broadcast",
        action="store_true",
        help="Allow same msg_id across different connections (e.g., room broadcast), while still flagging duplicates on the same connection",
    )
    parser.add_argument("--out", default=None, help="Optional JSON report path")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = asyncio.run(
        run_rubric_suite(
            host=args.host,
            port=args.port,
            path=args.path,
            clients=args.clients,
            messages=args.messages,
            recv_timeout=args.recv_timeout,
            session_timeout=args.timeout,
            allow_broadcast=args.allow_broadcast,
        )
    )
    print(json.dumps(report, indent=2))

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Saved rubric report -> {out_path}")

    sys.exit(0 if report["all_passed"] else 1)


if __name__ == "__main__":
    main()