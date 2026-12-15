# ruff: noqa: E501
"""A fake Scrigno server for the tests. All data here is sample data.

The pages copy the structure of the real SitePainter pages (form, script lines, meta
tag), not their content.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Callable
from urllib.parse import parse_qs

import httpx2
import pytest

from infinity_mcp import sitepainter
from infinity_mcp.client import ScrignoClient
from infinity_mcp.config import Settings
from infinity_mcp.state import StateStore

BASE_URL = "https://scrigno.test/scrigno430"
APP = "/scrigno430"
COMPANY_HASH_CMD = "gsfr_qcompany_login"


def sqp(name: str, cmd: str, cmd_hash: str, parms: str = "", nrows: int = 10) -> str:
    config = {
        "async": False,
        "auto_exec": "false",
        "cmd": cmd,
        "cmdHash": cmd_hash,
        "count": "false",
        "name": name,
        "nrows": str(nrows),
        "parms": parms,
        "type": "SQLDataobj",
    }
    return f"this.{name}=new ZtVWeb._SQP(this,{json.dumps(config, separators=(',', ':'))});"


def login_html(
    extra: str, hashes: dict[str, str], *, error: int = 0, warning: str = "", captcha: bool = False
) -> str:
    hide = "" if captcha else "\n  this.m_cCaptcha.Hide();\n  this.image_captcha.Hide();\n"
    return f"""<!DOCTYPE html><html><head><title>Infinity</title>
<meta content="id={extra}, serverdatetime=20250101110000, servertz=3600000" name="m_cExtra" />
</head><body>
<div id='m0ect_container'>
<form id='m0ect_form' name='m0ect_form' METHOD='POST'>
<input id='m0ect_g_codute' name='g_codute' type='hidden'/>
<input id='m0ect_m_cAction' name='m_cAction' type='hidden'/>
<input id='m0ect_m_cURLOnError' name='m_cURLOnError' type='hidden'/>
<span><input id='m0ect_error' name='error' type='hidden' class='textbox'/></span>
<input id='m0ect_m_cForceLogin' name='m_cForceLogin' type='hidden'/>
<span><input id='m0ect_m_cUserName' name='m_cUserName' type='text' class='textLogin'/></span>
<span><input id='m0ect_m_cPassword' name='m_cPassword' type='password'/></span>
<select id='m0ect_g_codazi' name='g_codazi' class='comboLogin'></select>
<input id='m0ect_chkForceLogin' name='chkForceLogin' class='checkbox' type='checkbox'/>
<span><input id='m0ect_m_cCaptcha' name='m_cCaptcha' type='text'/></span>
<input id='m0ect_Accedi' type='submit' class='buttonAccedi'/>
<input id='m0ect_w_OTPSettings' name='w_OTPSettings' type='hidden'/>
</form>
</div>
<script>
ZtVWeb.addPortlet('m0ect','gsfr_login_standard');
window.m0ect=new function(){{
{sqp("doCompanyLogin", COMPANY_HASH_CMD, hashes[COMPANY_HASH_CMD], nrows=1000)}
this.g_codute=new ZtVWeb._VC(this,'g_codute','m0ect_g_codute','character','0.0',false,false);
this.m_cAction=new ZtVWeb._VC(this,'m_cAction','m0ect_m_cAction','character','login',false,false);
this.m_cURLOnError=new ZtVWeb._VC(this,'m_cURLOnError','m0ect_m_cURLOnError','character','jsp\\x2flogin.jsp',false,false);
this.m_cForceLogin=new ZtVWeb._VC(this,'m_cForceLogin','m0ect_m_cForceLogin','character','',false,false);
this.w_OTPSettings=new ZtVWeb._VC(this,'w_OTPSettings','m0ect_w_OTPSettings','character','NA',false,false);
}}
window.gsfr_login_standard_Static=function(){{
// Captcha
{hide}
// Logo
this.error.Value({error});
this.Warning.Value('{warning}');
function login() {{
  if (Empty(this.m_cUserName.Value())){{
      this.Warning.Value('Utente non selezionato!');
  }}
}}
}}
</script></body></html>"""


def portlet_html(
    extra: str, queries: list[tuple[str, str, str, str]], routine_id: str = "00ff"
) -> str:
    lines = "\n".join(sqp(name, cmd, cmd_hash, parms) for name, cmd, cmd_hash, parms in queries)
    return f"""<!DOCTYPE html><html><head><title>Arrivi</title>
<meta content="id={extra}, serverdatetime=20250101110000, servertz=3600000" name="m_cExtra" />
</head><body><a href="../jsp/other_portlet.jsp">x</a><script>
window.p1=new function(){{
{lines}
this.lnk=new ZtVWeb.SPLinkerCtrl(this,{{"action":"function","entity_type":"routine","name":"lnk","parms":"a","servlet":"scr_bsample"}});
this.lnk.m_cID='{routine_id}';
}}
</script></body></html>"""


REGIONAL_MESSAGE = (
    "cp_login 'L\\'accesso alla funzionalità richiede la rilevazione preventiva dei "
    "regional settings dal browser.'"
)
REGIONAL_PAGE = """<!DOCTYPE html>
<html><head><meta http-equiv="refresh" content='3;url=//scrigno.test:443/scrigno430/servlet/cp_login?m_cParameterCache=abc123&amp;m_cDontLoop=x1' />
<meta content="id=1~a b, serverdatetime=20250101110000, servertz=3600000" name="m_cExtra" />
</head></html>"""
HOME_NO_SESSION = """<script>
window.location='\\x2f\\x2fscrigno.test\\x2fscrigno430'+'/servlet/cp_login?m_cURL='+'jsp\\x2fhome.jsp'+'&'+''
</script>"""


def _latin1(items: list[tuple[str, str]]) -> list[tuple[bytes, bytes]]:
    """Header values with accents, as the real server sends them."""
    return [(name.encode(), value.encode("latin-1")) for name, value in items]


def reply(fields: list[str], rows: list[list[object]], more: bool = False) -> str:
    state = "t" + ("t" if more else "f") + "," + "C" * len(fields) + ",-1"
    return json.dumps({"Fields": fields, "Data": [*rows, state]})


class FakeScrigno:
    """Sessions, login, company query, pages and queries like the real servlets."""

    def __init__(
        self,
        *,
        password: str = "secret",
        companies: tuple[str, ...] = ("001",),
        already_logged_in: bool = False,
        captcha: bool = False,
        ask_regional: bool = True,
    ) -> None:
        self.ask_regional = ask_regional
        self.regional_calls = 0
        self.password = password
        self.companies = companies
        self.already_logged_in = already_logged_in
        self.captcha = captcha
        self.requests: list[httpx2.Request] = []
        self.login_posts: list[dict[str, str]] = []
        self.query_posts: list[dict[str, str]] = []
        self.routine_posts: list[dict[str, str]] = []
        # session id -> {"extra": str, "hashes": {cmd: hash}, "user": str | None}
        self.sessions: dict[str, dict[str, object]] = {}
        self.pages: dict[str, list[tuple[str, str, str]]] = {
            "/jsp/arrivals_portlet.jsp": [("dbArrivals", "scr_q_arrivals", "p_date=w_date")],
        }
        self.data: dict[str, tuple[list[str], list[list[object]]]] = {
            "scr_q_arrivals": (["ROOM", "GUESTS"], [["101", 2], ["102", 1]]),
        }
        self.transport = httpx2.MockTransport(self.handle)

    # ----------------------------------------------------------- helpers

    def _new_session(self) -> tuple[str, dict[str, object]]:
        sid = secrets.token_hex(8)
        session: dict[str, object] = {
            "extra": f"17000000{secrets.randbelow(99999):05d}~{secrets.token_hex(7)} "
            f"{secrets.token_hex(8)}",
            "hashes": {},
            "user": None,
        }
        self.sessions[sid] = session
        return sid, session

    def _hash(self, session: dict[str, object], cmd: str) -> str:
        hashes = session["hashes"]
        assert isinstance(hashes, dict)
        return hashes.setdefault(cmd, secrets.token_hex(16))

    def _session(self, request: httpx2.Request) -> tuple[str | None, dict[str, object] | None]:
        for part in request.headers.get("cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "JSESSIONID" and value in self.sessions:
                return value, self.sessions[value]
        return None, None

    def end_sessions(self) -> None:
        self.sessions.clear()

    def _html(
        self,
        body: str,
        sid: str | None = None,
        *,
        cookies: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx2.Response:
        items = [("content-type", "text/html;charset=UTF-8"), *(headers or {}).items()]
        if sid:
            items.append(("set-cookie", f"JSESSIONID={sid}; Path={APP}; Secure; HttpOnly"))
        for name, value in (cookies or {}).items():
            items.append(("set-cookie", f"{name}={value};Path={APP}"))
        return httpx2.Response(200, text=body, headers=_latin1(items))

    def _login_page(self, sid: str, session: dict[str, object], **kw: object) -> httpx2.Response:
        hashes = {COMPANY_HASH_CMD: self._hash(session, COMPANY_HASH_CMD)}
        return self._html(
            login_html(str(session["extra"]), hashes, captcha=self.captcha, **kw),  # type: ignore[arg-type]
            sid,
        )

    def _valid_check(self, session: dict[str, object], form: dict[str, str]) -> bool:
        token = form.get("m_cCheck", "")
        nonce = token[:24]
        expected = sitepainter.check_token(
            str(session["extra"]), form.get("sqlcmd", ""), BASE_URL, nonce=nonce
        )
        return token == expected

    # ----------------------------------------------------------- handler

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix(APP)
        sid, session = self._session(request)

        if path == "/jsp/login.jsp" and "m_cParameterCache" not in request.url.params:
            if session is None:
                sid, session = self._new_session()
            return self._login_page(sid, session)  # type: ignore[arg-type]

        if path == "/servlet/SPRegionalSettingsGatherer/":
            self.regional_calls += 1
            assert request.url.params["decsep"] == ","
            return self._html("<html></html>", cookies={"sprsc": "Aok"})

        if path == "/servlet/cp_login":
            assert session is not None and sid is not None
            if request.method == "POST":
                form = {
                    k: v[0]
                    for k, v in parse_qs(request.content.decode(), keep_blank_values=True).items()
                }
                self.login_posts.append(form)
                if self.ask_regional and not session.get("regional"):
                    # Real reply: keep the fields, ask for the regional settings.
                    session["cache"] = form
                    session["regional"] = True
                    return self._html(
                        REGIONAL_PAGE,
                        cookies={"sprsc": "Cneed"},
                        headers={"JSURL-Message": REGIONAL_MESSAGE},
                    )
            else:
                form = session.pop("cache", None)  # type: ignore[assignment]
                assert form is not None, "replay without cached fields"
                assert request.url.params["m_cParameterCache"] == "abc123"
            if self.already_logged_in:
                return httpx2.Response(
                    302,
                    headers=_latin1(
                        [
                            ("location", "../jsp/login.jsp?m_cParameterCache=x"),
                            (
                                "JSURL-Message",
                                "cp_login 'Utente già loggato su altra sessione|-100.0'",
                            ),
                        ]
                    ),
                )
            if form.get("m_cPassword") != self.password or form.get("g_codazi") not in (
                self.companies
            ):
                return self._login_page(sid, session, error=-1, warning="Password errata")
            # Like Tomcat: a new session id after login.
            self.sessions.pop(sid)
            new_sid, new_session = self._new_session()
            new_session["user"] = form["m_cUserName"]
            return httpx2.Response(
                302,
                headers={
                    "location": f"{BASE_URL}/jsp/home.jsp",
                    "set-cookie": f"JSESSIONID={new_sid}; Path={APP}; Secure; HttpOnly",
                },
            )

        if path == "/jsp/login.jsp" and session is not None and self.already_logged_in:
            return self._login_page(sid, session, error=-100, warning="Utente già loggato")  # type: ignore[arg-type]

        if path == "/servlet/SQLDataProviderServer" and request.method == "POST":
            form = {
                k: v[0]
                for k, v in parse_qs(request.content.decode(), keep_blank_values=True).items()
            }
            self.query_posts.append(form)
            if session is None:
                return httpx2.Response(
                    200, text="", headers={"JSURL-Message": "cp_login:'session ended'"}
                )
            cmd = form.get("sqlcmd", "")
            if form.get("cmdhash") != self._hash(session, cmd) or not self._valid_check(
                session, form
            ):
                return httpx2.Response(200, text="ERROR: invalid data")
            if cmd == COMPANY_HASH_CMD:
                rows = [[code, f"Hotel {code}"] for code in self.companies]
                return httpx2.Response(200, text=reply(["COCODAZI", "CODESAZI"], rows))
            if session["user"] is None:
                return httpx2.Response(
                    200, text="", headers={"JSURL-Message": "cp_login:'session ended'"}
                )
            fields, rows = self.data[cmd]
            return httpx2.Response(200, text=reply(fields, rows))

        if session is None or session["user"] is None:
            # Real home.jsp without a session: a short script that opens cp_login.
            return self._html(HOME_NO_SESSION)
        routine_id = self._hash(session, "scr_bsample")
        if path == "/jsp/home.jsp":
            page = portlet_html(str(session["extra"]), [], routine_id)
            return self._html(page.replace("Arrivi", "Home"))
        if path in self.pages:
            queries = [
                (name, cmd, self._hash(session, cmd), parms)
                for name, cmd, parms in self.pages[path]
            ]
            return self._html(portlet_html(str(session["extra"]), queries, routine_id))
        if path == "/servlet/scr_bsample" and request.method == "POST":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.routine_posts.append(form)
            if form.get("m_cID") != routine_id:
                return httpx2.Response(
                    200, text="<!--\nError message:bad id\nFunction return value: -->"
                )
            return httpx2.Response(200, text=f"<!--\nFunction return value:{form['a']}x -->")
        return httpx2.Response(404, text="not found")


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        username="mcp-user",
        password="secret",
        base_url=BASE_URL,
        state_dir=tmp_path / "state",
    )


@pytest.fixture
def make_client(settings) -> Callable[..., ScrignoClient]:
    def factory(fake: FakeScrigno, **overrides: object) -> ScrignoClient:
        own = settings.model_copy(update=overrides) if overrides else settings
        return ScrignoClient(
            own, store=StateStore(own.state_dir / "session.json"), transport=fake.transport
        )

    return factory


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
