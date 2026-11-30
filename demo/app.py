"""Trusted demonstration fixture: deliberately missing a bounded DB deadline."""

import os
import asyncpg
from fastapi import FastAPI, HTTPException

app = FastAPI(title="Orbit Store — reliability fixture")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/products")
async def products():
    connection = None
    try:
        connection = await asyncpg.connect(os.environ["DATABASE_URL"])
        rows = await connection.fetch(
            "SELECT id, name, price FROM products ORDER BY id"
        )
        return {"products": [dict(row) for row in rows]}
    finally:
        if connection:
            await connection.close()
