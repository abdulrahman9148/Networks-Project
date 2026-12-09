import asyncio
import json
from aiohttp import ClientSession

async def main():
    async with ClientSession() as session:
        # 1. Create "sara" in the database so she exists
        async with session.ws_connect("http://localhost:8000/ws") as ws_sara:
            await ws_sara.send_json({"type": "hello", "user": "sara"})
            await ws_sara.receive_json() # welcome
            await ws_sara.receive_json() # sync_done
            
            # 2. Connect as "tester"
            async with session.ws_connect("http://localhost:8000/ws") as ws_tester:
                print("Connected! Sending login (hello)...")
                await ws_tester.send_json({"type": "hello", "user": "tester"})
                
                # Drain the initial welcome/sync messages
                while True:
                    msg = await ws_tester.receive_json()
                    if msg.get("type") == "sync_done":
                        break

                print("Sending a message to 'sara'...")
                await ws_tester.send_json({
                    "type": "msg", 
                    "id": "test12345678", 
                    "to": "sara", 
                    "body": "Hello from the live test!",
                    "enc": False  # <--- Added this line
                })
                
                # Wait for the ACK
                while True:
                    msg = await ws_tester.receive_json()
                    if msg.get("type") == "ack":
                        print("Got ACK:", msg)
                        break
                    elif msg.get("type") == "error":
                        print("Got ERROR:", msg)
                        break

if __name__ == "__main__":
    asyncio.run(main())