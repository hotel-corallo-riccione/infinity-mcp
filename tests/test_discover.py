import json

import pytest

from infinity_mcp.discover import discover, is_safe

from .conftest import FakeScrigno

pytestmark = pytest.mark.anyio

HOST = "scrigno.test"
APP = "/scrigno430"


def test_is_safe():
    base = "https://scrigno.test/scrigno430"
    assert is_safe(f"{base}/jsp/arrivals_portlet.jsp", HOST, APP)
    assert is_safe(f"{base}/jsp/x.jsp?m_cAction=query", HOST, APP)
    assert not is_safe(f"{base}/jsp/x.jsp?m_cAction=delete", HOST, APP)
    assert not is_safe(f"{base}/jsp/logout.jsp", HOST, APP)
    assert not is_safe(f"{base}/servlet/scr_bsample", HOST, APP)
    assert not is_safe(f"{base}/stdFunctions.js", HOST, APP)
    assert not is_safe("https://other.test/scrigno430/jsp/x.jsp", HOST, APP)
    assert not is_safe("https://scrigno.test/other/jsp/x.jsp", HOST, APP)


async def test_discover_gets_pages_only(make_client, tmp_path):
    fake = FakeScrigno()
    fake.pages["/jsp/other_portlet.jsp"] = [("dbRooms", "scr_q_rooms", "")]
    async with make_client(fake) as client:
        result = await discover(client, tmp_path, depth=1, delay=0)
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["queries"] == ["scr_q_rooms"]
    assert summary["routines"] == ["scr_bsample"]
    assert len(result.pages) == 2
    after_login = fake.requests[[r.url.path for r in fake.requests].index(f"{APP}/jsp/home.jsp") :]
    assert all(r.method == "GET" for r in after_login)
