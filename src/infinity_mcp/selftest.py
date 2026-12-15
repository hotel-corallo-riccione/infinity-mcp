"""Check that Scrigno still works as this server expects. Read only.

Run it after a Scrigno update, or when a tool gives strange results. It logs in if
there is no saved session (one login only).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from . import sitepainter
from .client import ScrignoClient


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    seconds: float


async def run_selftest(client: ScrignoClient) -> list[Check]:
    results: list[Check] = []

    async def check(name: str, test: Callable[[], Awaitable[str]]) -> bool:
        start = time.monotonic()
        try:
            detail, ok = await test(), True
        except Exception as error:  # Report every failure, then go on.
            detail, ok = f"{type(error).__name__}: {error}", False
        results.append(Check(name, ok, detail, time.monotonic() - start))
        return ok

    async def login() -> str:
        await client.ensure_logged_in()
        return f"company {client.status()['company']}"

    if not await check("login", login):
        return results

    async def home() -> str:
        response = await client.home()
        assert sitepainter.extra_id(response.text), "no m_cExtra session key in the page"
        queries = sitepainter.dataobjs(response.text)
        return f"{response.url.path}: {len(queries)} queries"

    await check("home page", home)
    return results
