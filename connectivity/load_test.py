import argparse
import asyncio
from email import parser
from html import parser
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
import aiohttp
import uuid
from ssl_helper import build_ssl_context

# Hamza Ayman Shehata, 64-16993, T-20

@dataclass
class LoadStats:
    attempted: int = 0
    connected: int = 0
    sent: int = 0
    received: int = 0
    errors: list[str] = field(default_factory=list)
    elapsed_sec: float = 0.0

    def to_dict(self) -> dict:
        throughput_sent = self.sent / self.elapsed_sec if self.elapsed_sec > 0 else 0.0
        throughput_recv = self.received / self.elapsed_sec if self.elapsed_sec > 0 else 0.0
        return {
            "attempted_connections": self.attempted,
            "successful_connections": self.connected,
            "messages_sent": self.sent,
            "messages_received": self.received,
            "error_count": len(self.errors),
            "errors_sample": self.errors[:20],
            "elapsed_sec": round(self.elapsed_sec, 4),
            "sent_per_sec": round(throughput_sent, 2),
            "received_per_sec": round(throughput_recv, 2),
        }

async def handshake(ws, user):
    await ws.send_json({"type": "hello", "user": user})
    while True:
        msg = await ws.receive_json(timeout=5.0)
        if msg.get("type") == "sync_done":
            break

async def run_bot(session, ws_url, bot_id, messages, interval, recv_timeout, stats):
    stats.attempted += 1
    try:
        async with session.ws_connect(ws_url, heartbeat=15.0) as ws:
            await handshake(ws, f"bot-{bot_id}")
            stats.connected += 1
            
            for seq in range(messages):
                payload = {
                    "type": "msg",
                    "id": str(uuid.uuid4()),
                    "to": "bot-target",
                    "body": f"load message {seq} from bot-{bot_id}",
                    "enc": False
                }
                await ws.send_json(payload)
                stats.sent += 1
                
                # Wait for ACK or Error
                while True:
                    msg = await asyncio.wait_for(ws.receive(), timeout=recv_timeout)
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        reply = json.loads(msg.data)
                        if reply.get("type") == "ack":
                            stats.received += 1
                            break
                        elif reply.get("type") == "error":
                            stats.errors.append(f"bot-{bot_id}: error {reply.get('code')}")
                            break
                    elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                        stats.errors.append(f"bot-{bot_id}: ws closed/error ({msg.type})")
                        return
                
                if interval > 0 and seq < messages - 1:
                    await asyncio.sleep(interval)
    except Exception as exc:
        stats.errors.append(f"bot-{bot_id}: {type(exc).__name__}: {exc}")

async def run_load_test(
    host, port, path, bots, messages, interval, timeout_sec, recv_timeout,
    ca_file=None, insecure=False,
):
    norm_path = path if path.startswith("/") else f"/{path}"
    ws_url = f"wss://{host}:{port}{norm_path}"
    stats = LoadStats()
    client_timeout = aiohttp.ClientTimeout(total=timeout_sec)
    ssl_ctx = build_ssl_context(ca_file=ca_file, insecure=insecure)
    connector = aiohttp.TCPConnector(ssl=ssl_ctx)

    start = time.perf_counter()
    async with aiohttp.ClientSession(connector=connector, timeout=client_timeout) as session:
        # Register target user so server doesn't reject messages
        async with session.ws_connect(ws_url, heartbeat=15.0) as target_ws:
            await handshake(target_ws, "bot-target")
            
            tasks = [
                asyncio.create_task(run_bot(session, ws_url, i, messages, interval, recv_timeout, stats))
                for i in range(bots)
            ]
            await asyncio.gather(*tasks)
            
    stats.elapsed_sec = time.perf_counter() - start

    return {
        "target": ws_url,
        "config": {
            "bots": bots,
            "messages_per_bot": messages,
            "interval_sec": interval,
            "connect_total_timeout_sec": timeout_sec,
            "recv_timeout_sec": recv_timeout,
        },
        "results": stats.to_dict(),
    }

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Concurrent WebSocket load tester")
    parser.add_argument("--host", required=True, help="Target server IP or hostname")
    parser.add_argument("--port", type=int, default=8000, help="Target server port")
    parser.add_argument("--path", default="/ws", help="WebSocket endpoint path")
    parser.add_argument("--bots", type=int, default=10, help="Number of concurrent bots")
    parser.add_argument("--messages", type=int, default=10, help="Messages sent per bot")
    parser.add_argument("--interval", type=float, default=0.05, help="Delay between messages (sec)")
    parser.add_argument("--timeout", type=float, default=30.0, help="ClientSession total timeout (sec)")
    parser.add_argument("--recv-timeout", type=float, default=5.0, help="Per-message receive timeout (sec)")
    parser.add_argument("--out", default=None, help="Optional JSON output file path")
    parser.add_argument("--ca", default=None, help="Path to server.pem certificate to trust")
    parser.add_argument("--insecure", action="store_true", help="Disable TLS certificate verification")
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    report = asyncio.run(
        run_load_test(
            host=args.host, port=args.port, path=args.path,
            bots=args.bots, messages=args.messages, interval=args.interval,
            timeout_sec=args.timeout, recv_timeout=args.recv_timeout,
            ca_file=args.ca, insecure=args.insecure,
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