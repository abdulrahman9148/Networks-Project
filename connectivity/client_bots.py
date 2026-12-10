import asyncio
import aiohttp
import uuid

async def run_ws_bot(session: aiohttp.ClientSession, ws_url: str, bot_id: int) -> None:
    async with session.ws_connect(ws_url, heartbeat=15.0) as ws:
        user = f"bot-{bot_id}"
        
        # 1. MUST send hello first to authenticate
        await ws.send_json({"type": "hello", "user": user})
        
        # 2. Drain the welcome/sync messages
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "sync_done":
                break
                
        # 3. Send a valid message
        payload = {
            "type": "msg",
            "id": str(uuid.uuid4()),
            "to": "bot-0", # Sending to themselves or a dummy user. Note that bot 0 would not be able to message itself since that is forbidden by the server.
            "body": "ping",
            "enc": False
        }
        await ws.send_json(payload)
        
        # 4. Wait for ACK
        reply = await ws.receive_json()
        print(f"bot-{bot_id} received ACK: {reply.get('type')}")

async def main(host: str, port: int, num_bots: int) -> None:
    ws_url = f"ws://{host}:{port}/ws"
    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        tasks = [run_ws_bot(session, ws_url, i) for i in range(num_bots)]
        await asyncio.gather(*tasks)

if __name__ == "__main__":
    asyncio.run(main("127.0.0.1", 8000, num_bots=5)) # Changed to localhost/8000