from pathlib import Path
import asyncio
import os
import uuid
import aiohttp
from ssl_helper import build_ssl_context

# Hamza Ayman Shehata, 64-16993, T-20

HOST = os.environ.get("SERVER_HOST", "127.0.0.1")
PORT = int(os.environ.get("SERVER_PORT", "8000"))
DEFAULT_CA = Path(__file__).resolve().parent.parent / "server.pem"

async def run_ws_bot(
    session: aiohttp.ClientSession,
    ws_url: str,
    bot_id: int,
    num_bots: int,
) -> None:
    async with session.ws_connect(ws_url, heartbeat=15.0) as ws:
        user = f"bot-{bot_id}"

        # 1. MUST send hello first to authenticate
        await ws.send_json({"type": "hello", "user": user})

        # 2. Drain the welcome/sync messages
        while True:
            msg = await ws.receive_json(timeout=5.0)
            if msg.get("type") == "sync_done":
                break

        # 3. Send a valid message (avoid bot-0 messaging itself)
        recipient = f"bot-{(bot_id + 1) % num_bots}" if num_bots > 1 else "bot-target"
        payload = {
            "type": "msg",
            "id": str(uuid.uuid4()),
            "to": recipient,
            "body": "ping",
            "enc": False,
        }
        await ws.send_json(payload)

        # 4. Wait for ACK (or error)
        while True:
            reply = await ws.receive_json(timeout=5.0)
            rtype = reply.get("type")
            if rtype in ("ack", "error"):
                print(f"bot-{bot_id} -> {recipient}: received {rtype}")
                break


async def main(
    host: str,
    port: int,
    num_bots: int,
    ca_file: str | None = None,
    insecure: bool = False,
) -> None:
    ws_url = f"wss://{host}:{port}/ws"
    timeout = aiohttp.ClientTimeout(total=10)
    ssl_ctx = build_ssl_context(ca_file=ca_file, insecure=insecure)
    connector = aiohttp.TCPConnector(ssl=ssl_ctx)

    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        tasks = [
            run_ws_bot(session, ws_url, i, num_bots)
            for i in range(num_bots)
        ]
        await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(
        main(
            HOST,
            PORT,
            num_bots=5,
            ca_file=str(DEFAULT_CA),
        )
    )