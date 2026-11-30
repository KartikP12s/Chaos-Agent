"""Fixed-destination TCP proxy. Stalls expire without the orchestrator."""

import asyncio
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI
from pydantic import BaseModel, Field

connections: set[asyncio.Task] = set()
stall_until = 0.0


def reset_connections():
    for task in list(connections):
        task.cancel()


async def connection(reader, writer):
    task = asyncio.current_task()
    connections.add(task)
    upstream = None
    try:
        remote, upstream = await asyncio.open_connection("database", 5432)

        async def pump(source, destination):
            while data := await source.read(65536):
                while time.monotonic() < stall_until:
                    await asyncio.sleep(min(0.1, stall_until - time.monotonic()))
                destination.write(data)
                await destination.drain()

        tasks = [
            asyncio.create_task(pump(reader, upstream)),
            asyncio.create_task(pump(remote, writer)),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for child in tasks:
                child.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except (ConnectionError, OSError):
        pass
    finally:
        writer.close()
        if upstream:
            upstream.close()
        connections.discard(task)


@asynccontextmanager
async def lifespan(app):
    server = await asyncio.start_server(connection, "0.0.0.0", 5433)
    yield
    server.close()
    await server.wait_closed()
    reset_connections()


app = FastAPI(lifespan=lifespan)


class Fault(BaseModel):
    duration_seconds: float = Field(gt=0, le=20)


@app.get("/health")
async def health():
    return {"status": "ok", "fault_active": time.monotonic() < stall_until}


@app.post("/fault")
async def fault(body: Fault):
    global stall_until
    stall_until = time.monotonic() + body.duration_seconds
    reset_connections()
    return {"fault": "database_stall", "expires_in": body.duration_seconds}


@app.post("/reset")
async def reset():
    global stall_until
    stall_until = 0
    reset_connections()
    return {"fault": None}
