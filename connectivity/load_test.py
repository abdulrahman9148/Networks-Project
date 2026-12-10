import argparse
import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
import aiohttp

# Hamza Ayman Shehata, 64-16993, T-20

@dataclass
class LoadStats:
    attempted: int = 0  #counters
    connected: int = 0
    sent: int = 0
    received: int = 0
    errors: list[str] = field(default_factory=list) #errors: list[str] = field(default_factory=list): list[str] is a type hint meaning a list of strings. Because lists are mutable in Python, default_factory=list tells the dataclass to call list() separately for every new LoadStats object so errors from one run do not leak into another.
    elapsed_sec: float = 0.0

    def to_dict(self) -> dict:
        throughput_sent = self.sent / self.elapsed_sec if self.elapsed_sec > 0 else 0.0 #the ifs prevents division by 0
        throughput_recv = self.received / self.elapsed_sec if self.elapsed_sec > 0 else 0.0
        return {
            "attempted_connections": self.attempted, #prints the stats neatly in a dictionary format
            "successful_connections": self.connected,
            "messages_sent": self.sent,
            "messages_received": self.received,
            "error_count": len(self.errors),
            "errors_sample": self.errors[:20],
            "elapsed_sec": round(self.elapsed_sec, 4),
            "sent_per_sec": round(throughput_sent, 2),
            "received_per_sec": round(throughput_recv, 2),
        }


async def run_bot(                  #defining the coroutine for a single bot that connects to the websocket, sends messages, and collects stats
    session: aiohttp.ClientSession,
    ws_url: str,
    bot_id: int,
    messages: int,
    interval: float,
    recv_timeout: float,
    stats: LoadStats,
) -> None:
    stats.attempted += 1            # updates the counter for attempted connections
    try:
        async with session.ws_connect(ws_url, heartbeat=15.0) as ws: # async with ... as ws: An asynchronous context manager. It opens the WebSocket connection (ws) when entering the block and guarantees the connection closes cleanly when exiting (even if an error occurs). session.ws_connect(ws_url, heartbeat=15.0): Connects to ws_url using aiohttp and enables automatic WebSocket ping/pong keepalive checks every 15 seconds.
            stats.connected += 1
            for seq in range(messages):
                payload = {
                    "sender": f"bot-{bot_id}",
                    "seq": seq,
                    "body": f"load message {seq} from bot-{bot_id}",
                }
                await ws.send_json(payload) # Serializes payload to JSON and sends it over the WebSocket. await pauses this bot while network I/O happens, letting other bots run in the meantime.
                stats.sent += 1

                msg = await asyncio.wait_for(ws.receive(), timeout=recv_timeout) # Waits for the next incoming WebSocket frame (ws.receive()), raising asyncio.TimeoutError if no frame arrives within recv_timeout seconds.
                if msg.type in (
                    aiohttp.WSMsgType.TEXT,    # aiohttp.WSMsgType.*: Constants representing WebSocket frame types—normal data (TEXT, BINARY) versus close or error frames (CLOSE, CLOSED, ERROR).
                    aiohttp.WSMsgType.BINARY,
                ):
                    stats.received += 1
                elif msg.type in (
                    aiohttp.WSMsgType.CLOSED,
                    aiohttp.WSMsgType.CLOSE,
                    aiohttp.WSMsgType.ERROR,
                ): # exits loop if can't connect
                    stats.errors.append(f"bot-{bot_id}: ws closed/error ({msg.type})")
                    break

                if interval > 0 and seq < messages - 1:     # ensures the bot does not sleep after sending its final message.
                    await asyncio.sleep(interval)           # a non-blocking pause in asyncio (unlike time.sleep(), which would freeze the entire event loop and all other bots).
    except Exception as exc:                                # Catches connection failures, timeouts, or protocol errors for this bot, records the exception class name (type(exc).__name__) and message (exc), and lets other bots continue.
        stats.errors.append(f"bot-{bot_id}: {type(exc).__name__}: {exc}")


async def run_load_test(
    host: str,
    port: int,
    path: str,
    bots: int,
    messages: int,
    interval: float,
    timeout_sec: float,
    recv_timeout: float,
) -> dict:
    norm_path = path if path.startswith("/") else f"/{path}"
    ws_url = f"ws://{host}:{port}{norm_path}"
    stats = LoadStats()
    client_timeout = aiohttp.ClientTimeout(total=timeout_sec)

    start = time.perf_counter()
    async with aiohttp.ClientSession(timeout=client_timeout) as session:
        tasks = [
            asyncio.create_task(
                run_bot(session, ws_url, i, messages, interval, recv_timeout, stats)
            )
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
    parser.add_argument("--port", type=int, default=8080, help="Target server port")
    parser.add_argument("--path", default="/ws", help="WebSocket endpoint path")
    parser.add_argument("--bots", type=int, default=10, help="Number of concurrent bots")
    parser.add_argument("--messages", type=int, default=10, help="Messages sent per bot")
    parser.add_argument("--interval", type=float, default=0.05, help="Delay between messages (sec)")
    parser.add_argument("--timeout", type=float, default=30.0, help="ClientSession total timeout (sec)")
    parser.add_argument("--recv-timeout", type=float, default=5.0, help="Per-message receive timeout (sec)")
    parser.add_argument("--out", default=None, help="Optional JSON output file path")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = asyncio.run(
        run_load_test(
            host=args.host,
            port=args.port,
            path=args.path,
            bots=args.bots,
            messages=args.messages,
            interval=args.interval,
            timeout_sec=args.timeout,
            recv_timeout=args.recv_timeout,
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