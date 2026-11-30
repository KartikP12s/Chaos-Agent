"""Trusted ingress bridge; demo containers remain on the internal-only network."""

import asyncio
from functools import partial


async def forward(reader, writer, host, port):
    upstream = None
    tasks = []
    try:
        remote, upstream = await asyncio.open_connection(host, port)

        async def pump(source, destination):
            while data := await source.read(65536):
                destination.write(data)
                await destination.drain()

        tasks = [
            asyncio.create_task(pump(reader, upstream)),
            asyncio.create_task(pump(remote, writer)),
        ]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except (OSError, ConnectionError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.close()
        if upstream:
            upstream.close()


async def main():
    servers = [
        await asyncio.start_server(
            partial(forward, host=host, port=port), "0.0.0.0", local
        )
        for local, host, port in [
            (8000, "app", 8000),
            (8001, "proxy", 8001),
            (8002, "patched", 8000),
        ]
    ]
    await asyncio.gather(*(server.serve_forever() for server in servers))


asyncio.run(main())
