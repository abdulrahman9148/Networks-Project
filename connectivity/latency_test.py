import argparse
import asyncio
import json
import math
import time
from pathlib import Path
import aiohttp
import aiohttp
from ssl_helper import build_ssl_context

# Hamza Ayman Shehata, 64-16993, T-20

def percentile(sorted_values: list[float], pct: float) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    idx = (pct / 100.0) * (len(sorted_values) - 1)
    lower = math.floor(idx)
    upper = math.ceil(idx)
    if lower == upper:
        return sorted_values[lower]
    weight = idx - lower
    return sorted_values[lower] * (1.0 - weight) + sorted_values[upper] * weight


async def measure_client_rtt(
    session: aiohttp.ClientSession,
    ws_url: str,
    client_id: int,
    samples: int,
    interval: float,
    recv_timeout: float,
    rtts_ms: list[float],
    errors: list[str],
) -> None:
    try:
        async with session.ws_connect(ws_url, heartbeat=15.0) as ws:
            for seq in range(samples):
                msg_id = f"c{client_id}-{seq}-{time.perf_counter_ns()}"
                payload = {
                    "sender": f"probe-{client_id}",
                    "msg_id": msg_id,
                    "body": "ping",
                }
                start = time.perf_counter()
                await ws.send_json(payload)
                msg = await asyncio.wait_for(ws.receive(), timeout=recv_timeout)
                rtt_ms = (time.perf_counter() - start) * 1000.0

                if msg.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                    rtts_ms.append(rtt_ms)
                else:
                    errors.append(f"probe-{client_id} seq={seq}: unexpected ws frame {msg.type}")

                if interval > 0 and seq < samples - 1:
                    await asyncio.sleep(interval)
    except Exception as exc:
        errors.append(f"probe-{client_id}: {type(exc).__name__}: {exc}")


async def run_latency_test(
    host: str,
    port: int,
    path: str,
    clients: int,
    samples: int,
    interval: float,
    timeout_sec: float,
    recv_timeout: float,
    ca_file: str | None = None,
    insecure: bool = False,
) -> dict:
    norm_path = path if path.startswith("/") else f"/{path}"
    ws_url = f"wss://{host}:{port}{norm_path}"
    rtts_ms: list[float] = []
    errors: list[str] = []
    client_timeout = aiohttp.ClientTimeout(total=timeout_sec)
    ssl_ctx = build_ssl_context(ca_file=ca_file, insecure=insecure)
    connector = aiohttp.TCPConnector(ssl=ssl_ctx)

    async with aiohttp.ClientSession(connector=connector, timeout=client_timeout) as session:
        tasks = [
            asyncio.create_task(
                measure_client_rtt(
                    session, ws_url, i, samples, interval, recv_timeout, rtts_ms, errors
                )
            )
            for i in range(clients)
        ]
        await asyncio.gather(*tasks)

    sorted_rtts = sorted(rtts_ms)
    summary = {
        "samples_recorded": len(sorted_rtts),
        "error_count": len(errors),
        "min_ms": round(sorted_rtts[0], 3) if sorted_rtts else None,
        "avg_ms": round(sum(sorted_rtts) / len(sorted_rtts), 3) if sorted_rtts else None,
        "p50_ms": round(percentile(sorted_rtts, 50), 3) if sorted_rtts else None,
        "p95_ms": round(percentile(sorted_rtts, 95), 3) if sorted_rtts else None,
        "p99_ms": round(percentile(sorted_rtts, 99), 3) if sorted_rtts else None,
        "max_ms": round(sorted_rtts[-1], 3) if sorted_rtts else None,
        "errors_sample": errors[:20],
    }

    return {
        "target": ws_url,
        "config": {
            "clients": clients,
            "samples_per_client": samples,
            "interval_sec": interval,
            "connect_total_timeout_sec": timeout_sec,
            "recv_timeout_sec": recv_timeout,
        },
        "latency_ms": summary,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="WebSocket round-trip latency tester")
    parser.add_argument("--host", required=True, help="Target server IP or hostname")
    parser.add_argument("--port", type=int, default=8080, help="Target server port")
    parser.add_argument("--path", default="/ws", help="WebSocket endpoint path")
    parser.add_argument("--clients", type=int, default=4, help="Concurrent probe clients")
    parser.add_argument("--samples", type=int, default=25, help="Messages per client")
    parser.add_argument("--interval", type=float, default=0.1, help="Pause between samples (sec)")
    parser.add_argument("--timeout", type=float, default=30.0, help="ClientSession total timeout (sec)")
    parser.add_argument("--recv-timeout", type=float, default=5.0, help="Per-message receive timeout (sec)")
    parser.add_argument("--out", default=None, help="Optional JSON output file path")
    parser.add_argument("--ca", default=None, help="Path to server.pem certificate to trust")
    parser.add_argument("--insecure", action="store_true", help="Disable TLS certificate verification")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = asyncio.run(
        run_latency_test(
            host=args.host,
            port=args.port,
            path=args.path,
            clients=args.clients,
            samples=args.samples,
            interval=args.interval,
            timeout_sec=args.timeout,
            recv_timeout=args.recv_timeout,
            ca_file=args.ca,
            insecure=args.insecure,
        )
    )
    print(json.dumps(report, indent=2))

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Saved report -> {out_path}")


if __name__ == "__main__":
    main()