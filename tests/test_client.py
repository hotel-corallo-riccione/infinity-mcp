import os
import stat

import pytest

from infinity_mcp.client import (
    AuthError,
    CaptchaRequired,
    QueryError,
    WriteNotAllowed,
)

from .conftest import FakeScrigno

pytestmark = pytest.mark.anyio

PAGE = "/jsp/arrivals_portlet.jsp"


async def test_login_with_first_company(make_client, settings):
    fake = FakeScrigno(companies=("007", "008"))
    async with make_client(fake) as client:
        await client.ensure_logged_in()
        assert client.logged_in
        assert client.status()["company"] == "007"
    (form,) = fake.login_posts
    assert form["m_cUserName"] == "mcp-user"
    assert form["g_codazi"] == "007"
    assert form["m_cAction"] == "login"
    assert form["m_cForceLogin"] == ""
    assert "chkForceLogin" not in form
    # The company list came from the query of the login page, signed with m_cCheck.
    assert fake.query_posts[0]["sqlcmd"] == "gsfr_qcompany_login"
    assert fake.query_posts[0]["m_cCheck"]
    path = settings.state_dir / "session.json"
    assert path.exists()
    if os.name == "posix":
        # Windows has no Unix file modes: chmod changes only the read-only flag.
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


async def test_login_sends_regional_settings_then_replays(make_client):
    fake = FakeScrigno(ask_regional=True)
    async with make_client(fake) as client:
        await client.ensure_logged_in()
        assert client.logged_in
    assert fake.regional_calls == 1
    assert len(fake.login_posts) == 1  # The password is sent one time only.
    replays = [r for r in fake.requests if "m_cParameterCache" in str(r.url)]
    assert len(replays) == 1 and replays[0].method == "GET"


async def test_login_without_regional_step(make_client):
    fake = FakeScrigno(ask_regional=False)
    async with make_client(fake) as client:
        await client.ensure_logged_in()
    assert fake.regional_calls == 0


async def test_query_sends_regional_settings_when_the_cookie_asks(make_client):
    fake = FakeScrigno()
    async with make_client(fake) as client:
        await client.ensure_logged_in()
        client._http.cookies.set("sprsc", "Cagain", domain="scrigno.test", path="/scrigno430")
        await client.query("scr_q_arrivals", page=PAGE)
    assert fake.regional_calls == 2


async def test_login_with_configured_company(make_client):
    fake = FakeScrigno(companies=("001", "002"))
    async with make_client(fake, company="002") as client:
        await client.ensure_logged_in()
    assert fake.login_posts[0]["g_codazi"] == "002"
    assert fake.query_posts == []


async def test_saved_session_is_used_again(make_client):
    fake = FakeScrigno()
    async with make_client(fake) as client:
        await client.ensure_logged_in()
    async with make_client(fake) as client:
        await client.query("scr_q_arrivals", page=PAGE)
    assert len(fake.login_posts) == 1


async def test_already_logged_in_never_forces(make_client):
    fake = FakeScrigno(already_logged_in=True)
    async with make_client(fake) as client:
        with pytest.raises(AuthError, match="never forces"):
            await client.ensure_logged_in()
        assert not client.logged_in
    assert len(fake.login_posts) == 1
    assert fake.login_posts[0]["m_cForceLogin"] == ""


async def test_wrong_password(make_client):
    fake = FakeScrigno(password="other")
    async with make_client(fake) as client:
        with pytest.raises(AuthError, match="Password errata"):
            await client.ensure_logged_in()
    assert len(fake.login_posts) == 1


async def test_captcha_stops_before_login(make_client):
    fake = FakeScrigno(captcha=True)
    async with make_client(fake) as client:
        with pytest.raises(CaptchaRequired):
            await client.ensure_logged_in()
    assert fake.login_posts == []


async def test_missing_credentials(make_client):
    async with make_client(FakeScrigno(), password=None) as client:
        with pytest.raises(AuthError, match="INFINITY_PASSWORD"):
            await client.ensure_logged_in()


async def test_query_reads_the_hash_from_the_page(make_client):
    fake = FakeScrigno()
    async with make_client(fake) as client:
        result = await client.query("scr_q_arrivals", page=PAGE, params={"p_date": "2025-01-01"})
        assert result.rows == [{"ROOM": "101", "GUESTS": 2}, {"ROOM": "102", "GUESTS": 1}]
        await client.query("scr_q_arrivals", page=PAGE)
    pages = [r for r in fake.requests if r.url.path.endswith(PAGE)]
    assert len(pages) == 1  # The hash is kept for the session.
    assert fake.query_posts[-1]["sqlcmd"] == "scr_q_arrivals"
    assert fake.query_posts[-2]["p_date"] == "2025-01-01"


async def test_query_logs_in_again_when_the_session_ends(make_client):
    fake = FakeScrigno()
    async with make_client(fake) as client:
        await client.query("scr_q_arrivals", page=PAGE)
        fake.end_sessions()
        result = await client.query("scr_q_arrivals", page=PAGE)
    assert len(result.rows) == 2
    assert len(fake.login_posts) == 2


async def test_query_unknown_on_page(make_client):
    async with make_client(FakeScrigno()) as client:
        with pytest.raises(QueryError, match="no query"):
            await client.query("scr_q_missing", page=PAGE)


async def test_write_guard(make_client):
    fake = FakeScrigno()
    async with make_client(fake) as client:
        with pytest.raises(WriteNotAllowed):
            await client.request("POST", "/servlet/scr_bsave", write=True)
    assert fake.requests == []


async def test_routine_needs_write_by_default(make_client):
    fake = FakeScrigno()
    async with make_client(fake) as client:
        with pytest.raises(WriteNotAllowed):
            await client.call("scr_bsample", page="/jsp/home.jsp", params={"a": "1"})
    assert fake.routine_posts == []


async def test_read_routine_uses_the_id_of_the_page(make_client):
    fake = FakeScrigno()
    async with make_client(fake) as client:
        value = await client.call(
            "scr_bsample", page="/jsp/home.jsp", params={"a": "1"}, write=False
        )
        assert value == "1x"
        fake.end_sessions()
        value = await client.call(
            "scr_bsample", page="/jsp/home.jsp", params={"a": "2"}, write=False
        )
        assert value == "2x"
    assert len(fake.login_posts) == 2
