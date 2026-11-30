"""Read-only use of one administrator-configured GitHub App installation."""

import os
import time
from pathlib import Path

import httpx
import jwt

API = "https://api.github.com"


def allowlist():
    return {
        name.strip().lower()
        for name in os.getenv("FAULTLINE_GITHUB_REPOSITORIES", "").split(",")
        if name.strip()
    }


def configured():
    return all(
        os.getenv(name)
        for name in (
            "FAULTLINE_GITHUB_APP_ID",
            "FAULTLINE_GITHUB_INSTALLATION_ID",
            "FAULTLINE_GITHUB_KEY_FILE",
        )
    ) and bool(allowlist())


def headers(token):
    return {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}


async def repository_token(client: httpx.AsyncClient, repository: str):
    if not configured() or repository.lower() not in allowlist():
        raise ValueError("Repository is outside the local GitHub App configuration")
    installation = os.environ["FAULTLINE_GITHUB_INSTALLATION_ID"]
    if not installation.isascii() or not installation.isdecimal():
        raise ValueError("Invalid GitHub installation ID")
    now = int(time.time())
    key = Path(os.environ["FAULTLINE_GITHUB_KEY_FILE"]).read_bytes()
    signed = jwt.encode(
        {
            "iat": now - 30,
            "exp": now + 540,
            "iss": os.environ["FAULTLINE_GITHUB_APP_ID"],
        },
        key,
        algorithm="RS256",
    )
    response = await client.post(
        f"{API}/app/installations/{installation}/access_tokens",
        headers=headers(signed),
        json={
            "repositories": [repository.split("/")[1]],
            "permissions": {"contents": "read"},
        },
    )
    response.raise_for_status()
    return response.json()["token"]
