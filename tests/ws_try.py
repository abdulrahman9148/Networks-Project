import asyncio
import json

import aiohttp

from server import message_format as mf


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://localhost:8000/ws") as ws:
            await ws.send_str("not json")
            print(await ws.receive_json())
            await ws.send_str(json.dumps(mf.make_msg("ali", "ali-sara", "hi")))
            print(await ws.receive_json())


asyncio.run(main())