import argparse
import asyncio
from email import parser
import json
import sys
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import aiohttp
from ssl_helper import build_ssl_context

# Hamza Ayman Shehata, 64-16993, T-20

@dataclass
class CheckResult:
    name: str
    passed: bool
    details: dict = field(default_factory=dict)

async def handshake(ws, user):
    await ws.send_json({"type": "hello", "user": user})
    while True:
        msg = await ws.receive_json(timeout=5.0)
        if msg.get("type") == "sync_done":
            break

def _extract_msg_id(raw_text: str) -> str | None:
    try:
        data = json.loads(raw_text)
        if isinstance(data, dict):
            for key in ("msg_id", "id", "message_id", "seq_id"):
                if key in data and data[key] is not None:
                    return str(data[key])
            if isinstance(data.get("payload"), dict):
                for key in ("msg_id", "id", "message_id"):
                    if key in data["payload"] and data["payload"][key] is not None:
                        return str(data["payload"][key])
    except json.JSONDecodeError:
        pass
    return None

async def _reader_loop(ws, conn_id, seen_per_conn, seen_global, events, stop_event):
    try:
        while not stop_event.is_set():
            msg = await ws.receive(timeout=0.5)
            if msg.type == aiohttp.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    if data.get("type") == "msg":
                        mid = _extract_msg_id(msg.data)
                        if mid:
                            seen_per_conn[conn_id][mid] += 1
                            seen_global[mid] += 1
                except json.JSONDecodeError:
                    pass
            elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                events.append(f"{conn_id}: closed/error ({msg.type})")
                break
    except asyncio.TimeoutError:
        pass
    except asyncio.CancelledError:
        pass
    except Exception as exc:
        events.append(f"{conn_id}: reader exception {type(exc).__name__}: {exc}")

async def test_delivery_and_duplicates(session, ws_url, clients, messages_per_client, recv_timeout, allow_broadcast):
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
            await handshake(ws, conn_id)
            reader = asyncio.create_task(_reader_loop(ws, conn_id, seen_per_conn, seen_global, events, stop_event))
            conns.append((conn_id, ws, reader))

        for seq in range(messages_per_client):
            for i, (conn_id, ws, _) in enumerate(conns):
                target = f"c-{(i + 1) % clients}"
                mid = f"deliv-{i}-{seq}-{uuid.uuid4().hex[:8]}"
                sent_ids.add(mid)
                await ws.send_json({
                    "type": "msg",
                    "id": mid,
                    "to": target,
                    "body": f"rubric check {seq}",
                    "enc": False
                })
            await asyncio.sleep(0.02)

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
        return CheckResult(name="delivery_and_duplicates", passed=False, details={"error": f"{type(exc).__name__}: {exc}", "events": events})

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
    
    return CheckResult(name="delivery_and_duplicates", passed=passed, details={
        "sent_count": len(sent_ids),
        "unique_received_count": len(seen_global),
        "missing_count": len(missing),
        "missing_sample": missing[:10],
        "duplicates": dup_violations,
        "events": events,
    })

async def test_reconnect(session, ws_url, recv_timeout):
    seen_target = Counter()
    events = []
    
    async def target_reader(ws, stop_event):
        try:
            while not stop_event.is_set():
                msg = await ws.receive(timeout=0.5)
                if msg.type == aiohttp.WSMsgType.TEXT:
                    mid = _extract_msg_id(msg.data)
                    if mid: seen_target[mid] += 1
        except (asyncio.TimeoutError, asyncio.CancelledError):
            pass
        except Exception as exc:
            events.append(f"target reader: {exc}")

    try:
        async with session.ws_connect(ws_url, heartbeat=15.0) as target_ws:
            await handshake(target_ws, "reconn-target")
            target_stop = asyncio.Event()
            target_task = asyncio.create_task(target_reader(target_ws, target_stop))

            ws1 = await session.ws_connect(ws_url, heartbeat=15.0)
            await handshake(ws1, "reconn-client")
            m1 = f"reconn-pre-{uuid.uuid4().hex[:8]}"
            await ws1.send_json({"type": "msg", "id": m1, "to": "reconn-target", "body": "before reconnect", "enc": False})
            await asyncio.sleep(0.2)
            await ws1.close()

            ws2 = await session.ws_connect(ws_url, heartbeat=15.0)
            await handshake(ws2, "reconn-client")
            m2 = f"reconn-post-{uuid.uuid4().hex[:8]}"
            await ws2.send_json({"type": "msg", "id": m2, "to": "reconn-target", "body": "after reconnect", "enc": False})

            deadline = time.perf_counter() + recv_timeout
            while time.perf_counter() < deadline:
                if m2 in seen_target:
                    break
                await asyncio.sleep(0.05)

            target_stop.set()
            target_task.cancel()
            await asyncio.gather(target_task, return_exceptions=True)
            await ws2.close()
    except Exception as exc:
        return CheckResult(name="reconnect", passed=False, details={"error": f"{type(exc).__name__}: {exc}", "events": events})

    post_received = m2 in seen_target
    return CheckResult(name="reconnect", passed=post_received, details={
        "post_reconnect_msg_received": post_received,
        "sent_ids": [m1, m2],
        "received_ids": sorted(seen_target.keys()),
        "events": events,
    })

async def test_killed_client_resilience(session, ws_url, survivors, messages_per_survivor, recv_timeout):
    sent_ids: set[str] = set()
    seen_per_conn: dict[str, Counter] = defaultdict(Counter)
    seen_global: Counter = Counter()
    events: list[str] = []
    stop_event = asyncio.Event()

    survivor_conns: list[tuple[str, aiohttp.ClientWebSocketResponse, asyncio.Task]] = []
    victim_ws: aiohttp.ClientWebSocketResponse | None = None

    try:
        victim_ws = await session.ws_connect(ws_url, heartbeat=15.0)
        await handshake(victim_ws, "victim-0")
        
        for i in range(survivors):
            conn_id = f"surv-{i}"
            ws = await session.ws_connect(ws_url, heartbeat=15.0)
            await handshake(ws, conn_id)
            reader = asyncio.create_task(_reader_loop(ws, conn_id, seen_per_conn, seen_global, events, stop_event))
            survivor_conns.append((conn_id, ws, reader))

        if victim_ws._writer is not None:
            victim_ws._writer.transport.abort()
        victim_ws._closed = True

        for seq in range(messages_per_survivor):
            for i, (conn_id, ws, _) in enumerate(survivor_conns):
                target = survivor_conns[(i + 1) % len(survivor_conns)][0]
                mid = f"surv-{conn_id}-{seq}-{uuid.uuid4().hex[:8]}"
                sent_ids.add(mid)
                await ws.send_json({"type": "msg", "id": mid, "to": target, "body": "post-kill message", "enc": False})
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
        return CheckResult(name="killed_client_resilience", passed=False, details={"error": f"{type(exc).__name__}: {exc}", "events": events})

    missing = sorted(sent_ids - set(seen_global.keys()))
    passed = (len(missing) == 0) and (len(events) == 0)
    return CheckResult(name="killed_client_resilience", passed=passed, details={
        "survivor_sent_count": len(sent_ids),
        "survivor_received_count": len(set(seen_global.keys()) & sent_ids),
        "missing_after_kill": missing,
        "events": events,
    })

async def run_rubric_suite(
    host,
    port,
    path,
    clients,
    messages,
    recv_timeout,
    session_timeout,
    allow_broadcast,
    ca_file=None,
    insecure=False,
):
    norm_path = path if path.startswith("/") else f"/{path}"
    ws_url = f"wss://{host}:{port}{norm_path}"
    timeout = aiohttp.ClientTimeout(total=session_timeout)
    ssl_ctx = build_ssl_context(ca_file=ca_file, insecure=insecure)
    connector = aiohttp.TCPConnector(ssl=ssl_ctx)
    start = time.perf_counter()
    results: list[CheckResult] = []

    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        results.append(await test_delivery_and_duplicates(session, ws_url, clients, messages, recv_timeout, allow_broadcast))
        results.append(await test_reconnect(session, ws_url, recv_timeout))
        results.append(await test_killed_client_resilience(session, ws_url, max(2, clients), messages, recv_timeout))
    elapsed = round(time.perf_counter() - start, 4)
    all_passed = all(r.passed for r in results)

    return {
        "target": ws_url,
        "all_passed": all_passed,
        "elapsed_sec": elapsed,
        "checks": [{"name": r.name, "passed": r.passed, "details": r.details} for r in results],
    }

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Automated rubric test runner for messaging server")
    parser.add_argument("--host", required=True, help="Target server IP or hostname")
    parser.add_argument("--port", type=int, default=8000, help="Target server port")
    parser.add_argument("--path", default="/ws", help="WebSocket endpoint path")
    parser.add_argument("--clients", type=int, default=4, help="Number of concurrent test clients")
    parser.add_argument("--messages", type=int, default=10, help="Messages sent per client")
    parser.add_argument("--recv-timeout", type=float, default=5.0, help="Drain/receive timeout (sec)")
    parser.add_argument("--timeout", type=float, default=30.0, help="Session total timeout (sec)")
    parser.add_argument("--allow-broadcast", action="store_true", help="Allow same msg_id across different connections")
    parser.add_argument("--out", default=None, help="Optional JSON report path")
    parser.add_argument("--ca", default=None, help="Path to server.pem certificate to trust")
    parser.add_argument("--insecure", action="store_true", help="Disable TLS certificate verification")
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    report = asyncio.run(
        run_rubric_suite(
            host=args.host, port=args.port, path=args.path,
            clients=args.clients, messages=args.messages,
            recv_timeout=args.recv_timeout, session_timeout=args.timeout,
            allow_broadcast=args.allow_broadcast,
            ca_file=args.ca, insecure=args.insecure,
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