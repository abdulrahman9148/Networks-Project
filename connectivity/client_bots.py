import asyncio
import aiohttp

#Hamza Ayman Shehata, 64-16993, T-20

async def run_ws_bot(session: aiohttp.ClientSession, ws_url: str, bot_id: int) -> None: # defines an asynchronous function that takes a session, a websocket URL, and a bot ID as parameters. This function represents a single bot client.
  async with session.ws_connect(ws_url, heartbeat=15.0) as ws:                          # opens a WebSocket connection to ws_url using session, enabling automatic WebSocket ping/pong heartbeats every 15.0 seconds to keep idle connections alive. Because it uses async with, the WebSocket (ws) is automatically closed when exiting the block.
    await ws.send_json({"sender": f"bot-{bot_id}", "body": "ping"})                     # builds a dictionary with a formatted sender name (like "bot-0") and "ping" body, serializes it to JSON, sends it over the WebSocket, and awaits completion without blocking other bots.
    msg = await ws.receive(timeout=5.0)                                                 # waits asynchronously up to 5.0 seconds for one incoming message from the server and stores the received message object in msg.
    print(f"bot-{bot_id} received:", msg.data)                                          # confirmatory message including the bot's id and its recieved message


async def main(host: str, port: int, num_bots: int) -> None:                            # defines the asynchronous main function that takes the target host, port, and how many bots (num_bots) to run.
  ws_url = f"ws://{host}:{port}/ws"                                                     ########## builds the WebSocket URL string (ws://...) using host and port. Remember to adjust path to match B's endpoint.
  timeout = aiohttp.ClientTimeout(total=10)                                             # creates an aiohttp timeout configuration capping the total time allowed for operations on the session at 10 seconds.
  async with aiohttp.ClientSession(timeout=timeout) as session:                         # creates an async HTTP/WebSocket client session with that timeout and automatically closes all underlying connections when the block finishes.
    tasks = [run_ws_bot(session, ws_url, i) for i in range(num_bots)]                   # uses a list comprehension to create num_bots coroutine objects (i from 0 to num_bots - 1), each sharing session and ws_url.
    await asyncio.gather(*tasks)                                                        # unpacks tasks into asyncio.gather(...) so all bot coroutines run concurrently on the event loop, and waits until every bot finishes.

if __name__ == "__main__":                                                              # test
  asyncio.run(main("192.168.1.50", 8080, num_bots=5))