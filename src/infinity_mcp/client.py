"""HTTP client for the Infinity Scrigno web app (Zucchetti SitePainter).

Scrigno has no public API that we know of. This client acts like the browser: it logs
in with the login form, keeps the Tomcat session cookie, opens the pages and runs the
same queries as the pages. See docs/API.md.

Rules (see AGENTS.md):
- Never use the "force login" option. It disconnects other users with the same login.
- Do not log in again and again: too many logins can show a captcha.
- Every request that can change data uses write=True.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx2

from . import loginpage, sitepainter
from .config import Settings
from .sitepainter import DataObj, QueryResult
from .state import SessionState, StateStore, StoredCookie

log = logging.getLogger(__name__)

LOGIN_PAGE = "/jsp/login.jsp"
LOGIN_SERVLET = "/servlet/cp_login"
HOME_PAGE = "/jsp/home.jsp"
ASYNC_SERVLET = "SPAsyncServlet"
REGIONAL_SERVLET = "/servlet/SPRegionalSettingsGatherer/"
REGIONAL_COOKIE = "sprsc"
LOGIN_REDIRECT = re.compile(r"location\s*=.*(?:cp_login|login\.jsp)", re.IGNORECASE)
QUERY_SERVLET = "/servlet/SQLDataProviderServer"
# Reply header of the framework. It starts with "cp_login" when the session has ended.
MESSAGE_HEADER = "JSURL-Message"
# Retry reads on these: the server or its proxy is busy or restarting.
RETRY_STATUS = {502, 503, 504}


class ScrignoError(Exception):
    """Base error. The message is safe to show to the user and the model."""


class AuthError(ScrignoError):
    """The login failed: wrong data, missing settings, user already connected."""


class CaptchaRequired(AuthError):
    """Scrigno asks for a captcha. A person must log in one time in the browser."""


class SessionExpired(ScrignoError):
    """Scrigno still shows the login page after a new login."""


class QueryError(ScrignoError):
    """Scrigno refused a query or sent a reply that is not a query reply."""


class WriteNotAllowed(ScrignoError):
    """A write was attempted while INFINITY_ALLOW_WRITE is false."""


class ScrignoClient:
    # Seconds to wait before each retry of a read request.
    retry_delays: tuple[float, ...] = (1.0, 3.0)

    def __init__(
        self,
        settings: Settings,
        store: StateStore | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._store = store or StateStore(settings.state_dir / "session.json")
        self._state = self._store.load()
        self._lock = asyncio.Lock()
        self._limit = asyncio.Semaphore(max(settings.max_concurrency, 1))
        parts = urlsplit(settings.base_url)
        self._host = parts.hostname
        self._app_path = parts.path.rstrip("/")  # For example /scrigno430
        self._http = httpx2.AsyncClient(
            base_url=settings.base_url,
            timeout=settings.timeout,
            follow_redirects=True,
            transport=transport,
            headers={
                "User-Agent": settings.user_agent,
                "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
            },
        )
        # cmd -> query definition, read from the pages of this session. The cmdHash of a
        # query changes with each session, so this cache is cleared at each login.
        self._queries: dict[str, DataObj] = {}
        self._query_pages: dict[str, str] = {}
        # routine -> linker (with its m_cID), read from the pages of this session.
        self._routines: dict[str, sitepainter.Linker] = {}
        if self._state.username and self._state.username != settings.username:
            # Another account was used before. Do not mix sessions.
            self._state = SessionState()
        self._restore_cookies()

    async def __aenter__(self) -> ScrignoClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ state

    @property
    def logged_in(self) -> bool:
        """True if a login worked before. The server can still end the session."""
        return self._state.logged_in_at is not None

    def status(self) -> dict[str, Any]:
        return {
            "base_url": self.settings.base_url,
            "username": self.settings.username,
            "credentials_set": bool(self.settings.username and self.settings.password),
            "company": self._state.company or self.settings.company,
            "logged_in": self.logged_in,
            "logged_in_at": self._state.logged_in_at,
            "write_enabled": self.settings.allow_write,
        }

    def forget_session(self) -> None:
        """Delete the saved session. The next request logs in again."""
        self._http.cookies.clear()
        self._queries.clear()
        self._state = SessionState(username=self.settings.username)
        self._store.clear()

    def _sync_from_disk(self) -> None:
        """Use the state file if another process (CLI, server) changed it."""
        disk = self._store.load()
        if disk.username != self.settings.username or disk.updated_at <= self._state.updated_at:
            return
        self._state = disk
        self._queries.clear()
        self._http.cookies.clear()
        self._restore_cookies()

    def _mark_logged_out(self) -> None:
        self._state.logged_in_at = None
        self._queries.clear()
        self._routines.clear()
        self._save()

    def _restore_cookies(self) -> None:
        now = time.time()
        for cookie in self._state.cookies:
            if cookie.expires is not None and cookie.expires < now:
                continue
            self._http.cookies.set(
                cookie.name, cookie.value, domain=cookie.domain, path=cookie.path
            )

    def _cookie_list(self) -> list[StoredCookie]:
        return [
            StoredCookie(
                name=c.name,
                value=c.value or "",
                domain=c.domain,
                path=c.path,
                expires=c.expires,
                secure=bool(c.secure),
            )
            for c in self._http.cookies.jar
        ]

    def _save(self) -> None:
        self._state.username = self.settings.username
        self._state.cookies = self._cookie_list()
        self._state.updated_at = time.time()
        self._store.save(self._state)

    def _save_if_changed(self, extra: str | None = None) -> None:
        changed = self._cookie_list() != self._state.cookies
        if extra and extra != self._state.extra:
            self._state.extra = extra
            changed = True
        if changed:
            self._save()

    # ------------------------------------------------------------------ login

    def _credentials(self) -> tuple[str, str]:
        username = self.settings.username
        password = self.settings.password.get_secret_value() if self.settings.password else ""
        if not username or not password:
            raise AuthError(
                "Scrigno username or password is not set. "
                "Set INFINITY_USERNAME and INFINITY_PASSWORD."
            )
        return username, password

    async def login(self) -> None:
        """Log in with the login form. One try only: failed logins can show a captcha."""
        username, password = self._credentials()
        self._http.cookies.clear()
        self._queries.clear()
        self._routines.clear()
        self._state = SessionState(username=username)

        response = await self._http.get(LOGIN_PAGE)
        response.raise_for_status()
        await self._send_regional_settings_if_asked()
        page = loginpage.parse(response.text)
        self._state.extra = page.extra
        self._check_login_page(page, before=True)

        company = self.settings.company or await self._first_company(response.text)
        fields = {
            **page.fields,
            loginpage.USERNAME_FIELD: username,
            loginpage.PASSWORD_FIELD: password,
            loginpage.COMPANY_FIELD: company,
        }
        for name in loginpage.FORCE_FIELDS:
            fields.pop(name, None)
        fields["m_cForceLogin"] = ""  # Never force: it logs out the other user.

        response = await self._http.post(
            LOGIN_SERVLET,
            data=fields,
            headers={
                "Origin": f"{urlsplit(self.settings.base_url).scheme}://{self._host}",
                "Referer": f"{self.settings.base_url}{LOGIN_PAGE}",
            },
        )
        response.raise_for_status()
        # Scrigno can ask for the regional settings first. Then it keeps the login fields
        # on the server and the page reloads cp_login?m_cParameterCache=... (no password).
        for _ in range(2):
            again = sitepainter.refresh_url(response.text, self.settings.base_url)
            if not again or "m_cParameterCache" not in again:
                break
            await self._send_regional_settings()
            response = await self._http.get(again)
            response.raise_for_status()
        if loginpage.is_login_page(response.text):
            result = loginpage.parse(response.text)
            self._check_login_page(result, before=False)
            raise AuthError(
                "Scrigno shows the login page again"
                + (f": {result.warning}" if result.warning else ".")
            )
        log.debug(
            "Login reply: %s %s, message %r",
            response.status_code,
            response.url,
            response.headers.get(MESSAGE_HEADER),
        )

        # Check the session with the home page.
        await self._send_regional_settings_if_asked()
        home = response
        if not response.url.path.endswith(HOME_PAGE):
            home = await self._http.get(HOME_PAGE)
            home.raise_for_status()
        if self._is_login_reply(home):
            message = response.headers.get(MESSAGE_HEADER) or ""
            raise AuthError(
                "The Scrigno login did not open a session" + (f": {message}" if message else ".")
            )
        self._state.company = company
        self._state.home_url = str(home.url)
        self._state.extra = sitepainter.extra_id(home.text) or self._state.extra
        self._state.logged_in_at = time.time()
        self._save()
        log.info("Logged in to Scrigno")

    def _regional_settings_asked(self) -> bool:
        """The browser sends its regional settings when the sprsc cookie starts with C."""
        return any(
            cookie.name == REGIONAL_COOKIE and (cookie.value or "").startswith("C")
            for cookie in self._http.cookies.jar
        )

    def _asks_regional_settings(self, response: httpx2.Response) -> bool:
        message = response.headers.get(MESSAGE_HEADER) or ""
        return message.startswith("cp_login") and "regional settings" in message

    async def _send_regional_settings_if_asked(self) -> None:
        if self._regional_settings_asked():
            await self._send_regional_settings()

    async def _send_regional_settings(self) -> None:
        """Send number and date formats like an Italian browser (GetSPRegionalSettingsGatherer)."""
        now = datetime.now().astimezone()
        offset = now.utcoffset()
        minutes = -int(offset.total_seconds() // 60) if offset else 0
        response = await self._http.get(
            REGIONAL_SERVLET,
            params={
                "decsep": ",",
                "milsep": ".",
                "datePattern": "DD-MM-YYYY",
                "dateTimePattern": "DD-MM-YYYY hh:mm:ss",
                "tzo": str(minutes),
                "clientDateTime": now.strftime("%Y%m%d%H%M%S"),
            },
        )
        response.raise_for_status()

    def _check_login_page(self, page: loginpage.LoginPage, *, before: bool) -> None:
        if page.captcha:
            raise CaptchaRequired(
                "Scrigno asks for a captcha (too many failed logins). Log in one time in "
                "the browser with the same user, then try again."
            )
        if page.already_logged_in:
            raise AuthError(
                "Scrigno says that this user is already connected in another place. "
                "This server never forces the login, because that disconnects the other "
                "user. Log out the other session, or use a separate Scrigno user."
            )
        if page.error == loginpage.ERROR_MAINTENANCE:
            raise AuthError("Scrigno is in maintenance. Try again later.")
        if page.otp_enabled and before:
            log.warning("Scrigno has one-time passwords (OTP) on. Logins can fail.")
        if not before and (page.error or page.warning):
            raise AuthError(
                f"Scrigno refused the login: {page.warning or 'error ' + str(page.error)}"
            )

    async def _first_company(self, login_html: str) -> str:
        """Code of the first company in the login list (what the browser selects)."""
        definition = next(
            (q for q in sitepainter.dataobjs(login_html) if q.cmd == loginpage.COMPANY_QUERY),
            None,
        )
        error = "Set INFINITY_COMPANY to the company code."
        if definition is None:
            raise AuthError(f"The login page has no company list. {error}")
        try:
            result = await self._post_query(definition, {}, rows=definition.nrows or 100)
        except (QueryError, httpx2.HTTPError) as failure:
            raise AuthError(f"Could not read the company list ({failure}). {error}") from None
        for row in result.rows:
            code = row.get(loginpage.COMPANY_CODE_FIELD) or row.get(
                loginpage.COMPANY_CODE_FIELD.lower()
            )
            if code not in (None, ""):
                return str(code).strip()
        raise AuthError(f"The company list is empty. {error}")

    async def ensure_logged_in(self) -> None:
        self._sync_from_disk()
        if self.logged_in:
            return
        async with self._lock:
            self._sync_from_disk()
            if not self.logged_in:
                await self.login()

    # --------------------------------------------------------------- requests

    def _is_login_reply(self, response: httpx2.Response) -> bool:
        if (response.headers.get(MESSAGE_HEADER) or "").startswith("cp_login"):
            return True
        url = response.url
        if url.host and self._host and url.host != self._host:
            return True
        if url.path.endswith(LOGIN_PAGE):
            return True
        content_type = response.headers.get("content-type", "")
        if "html" not in content_type:
            return False
        text = response.text
        # Without a session, pages are a short script that opens cp_login or login.jsp.
        if len(text) < 2000 and LOGIN_REDIRECT.search(text):
            return True
        return loginpage.is_login_page(text)

    async def request(
        self, method: str, url: str, *, write: bool = False, **kwargs: Any
    ) -> httpx2.Response:
        """Send a request with the session. Log in again one time if the session ended.

        Set write=True for every request that can change data in Scrigno.
        """
        if write and not self.settings.allow_write:
            raise WriteNotAllowed(
                "This action changes data in Scrigno. Writes are off. "
                "Set INFINITY_ALLOW_WRITE=true to allow them."
            )
        await self.ensure_logged_in()
        response = await self._send(method, url, write=write, **kwargs)
        if self._is_login_reply(response):
            log.info("Scrigno session ended, logging in again")
            self._mark_logged_out()
            await self.ensure_logged_in()
            response = await self._send(method, url, write=write, **kwargs)
            if self._is_login_reply(response):
                raise SessionExpired("Scrigno shows the login page after a new login.")
        response.raise_for_status()
        extra = None
        if "html" in response.headers.get("content-type", ""):
            extra = sitepainter.extra_id(response.text)
        self._save_if_changed(extra)
        return response

    async def _send(self, method: str, url: str, *, write: bool, **kwargs: Any) -> httpx2.Response:
        """Send with the concurrency limit. Retry reads on network errors and 502-504.

        Writes are never retried: Scrigno may have saved them before the error.
        """
        attempt = 0
        settings_sent = False
        while True:
            retries_left = not write and attempt < len(self.retry_delays)
            await self._send_regional_settings_if_asked()
            try:
                async with self._limit:
                    response = await self._http.request(method, url, **kwargs)
            except httpx2.TransportError as error:
                if not retries_left:
                    raise
                log.warning("Scrigno request failed (%s), trying again", error)
            else:
                if not write and not settings_sent and self._asks_regional_settings(response):
                    # Scrigno did not run the request: send the settings, then again.
                    settings_sent = True
                    await self._send_regional_settings()
                    continue
                if response.status_code not in RETRY_STATUS or not retries_left:
                    return response
                log.warning("Scrigno answered %s, trying again", response.status_code)
            await asyncio.sleep(self.retry_delays[attempt])
            attempt += 1

    async def get(self, url: str, **kwargs: Any) -> httpx2.Response:
        return await self.request("GET", url, **kwargs)

    async def home(self) -> httpx2.Response:
        """Get the page that Scrigno opens after login."""
        await self.ensure_logged_in()
        return await self.get(self._state.home_url or "/jsp/home.jsp")

    # ---------------------------------------------------------------- queries

    async def page(self, url: str) -> str:
        """Open a page (GET) and remember its query definitions for this session."""
        response = await self.get(url)
        for definition in sitepainter.dataobjs(response.text):
            self._queries[definition.cmd] = definition
            self._query_pages[definition.cmd] = url
        for linker in sitepainter.linkers(response.text):
            if linker.m_cid and linker.routine:
                self._routines[linker.routine] = linker
        return response.text

    async def call(
        self,
        routine: str,
        *,
        page: str,
        params: Mapping[str, Any] | None = None,
        write: bool = True,
    ) -> str:
        """Run a routine of a page (SPLinker action "function" or "async routine").

        Routines can change data, so write=True is the default. Use write=False only
        for routines that are known to only read (see docs/API.md).
        Returns the function return value. Raises QueryError if the routine failed.
        """
        if write and not self.settings.allow_write:
            raise WriteNotAllowed(
                f"The routine {routine} can change data in Scrigno. Writes are off. "
                "Set INFINITY_ALLOW_WRITE=true to allow them."
            )
        for attempt in range(2):
            await self.ensure_logged_in()
            if routine not in self._routines:
                await self.page(page)
            linker = self._routines.get(routine)
            if linker is None:
                raise QueryError(f"The page {page} has no routine {routine!r}.")
            fields = {k: _param(v) for k, v in params.items()} if params else {}
            if linker.allowed:
                fields["m_cAllowedCmds"] = linker.allowed
            fields["m_cID"] = linker.m_cid
            if linker.action == "async routine":
                fields["m_cAction"] = "executeAsync"
            session = self._state.logged_in_at
            response = await self.request("POST", f"/servlet/{routine}", write=write, data=fields)
            if self._state.logged_in_at == session or write or attempt:
                break
            # A new login happened inside request(): the m_cID was from the old session.
            self._routines.pop(routine, None)
        value, error = sitepainter.function_result(response.text)
        if error:
            raise QueryError(f"Scrigno routine {routine} failed: {error[:300]}")
        return value.strip()

    async def start(
        self, routine: str, *, page: str, params: Mapping[str, Any] | None = None
    ) -> str:
        """Open a routine with the SPLinker action "start" (GET), like a link of the page.

        Used for windows that only show data, for example the print window. Returns the
        HTML of the window.
        """
        await self.ensure_logged_in()
        if routine not in self._routines:
            await self.page(page)
        linker = self._routines.get(routine)
        if linker is None:
            raise QueryError(f"The page {page} has no routine {routine!r}.")
        values = {k: _param(v) for k, v in params.items()} if params else {}
        query = dict(values)
        if linker.allowed:
            query["m_cAllowedCmds"] = linker.allowed
        query.update(
            {
                "m_cAction": "start",
                "m_cParameterSequence": ",".join(values),
                "m_cMode": "hyperlink",
                "m_cID": linker.m_cid,
                "m_cAtExit": "close",
            }
        )
        if self._state.extra:
            query["m_cCheck"] = sitepainter.check_token(
                self._state.extra, f"{self._app_path}/servlet/{routine}", self.settings.base_url
            )
        response = await self.get(f"/servlet/{routine}", params=query)
        return response.text

    async def wait_async(
        self, message_id: str, *, page: str, timeout: float = 600.0, interval: float = 1.0
    ) -> None:
        """Wait for an async routine (SPAsyncServlet, m_cOp=0) until it is not running.

        The servlet answers IN while the routine runs and OUT when it has ended.
        """
        deadline = time.monotonic() + timeout
        while True:
            state = await self.call(
                ASYNC_SERVLET,
                page=page,
                params={"m_cOp": "0", "m_cAsyncMessageId": message_id},
                write=False,
            )
            if state != "IN":
                if state != "OUT":
                    log.warning("Async routine %s ended with state %r", message_id, state)
                return
            if time.monotonic() > deadline:
                raise QueryError(f"The Scrigno routine is still running after {timeout:.0f} s.")
            await asyncio.sleep(interval)

    async def query(
        self,
        cmd: str,
        *,
        page: str,
        params: Mapping[str, Any] | None = None,
        rows: int = 100,
        start: int = 0,
        count: bool = False,
    ) -> QueryResult:
        """Run a query of a page, like the page does (SQLDataProviderServer).

        `page` is the page that defines the query: Scrigno gives the query hash only in
        that page, and the hash changes with each session.
        """
        for attempt in range(2):
            await self.ensure_logged_in()
            if cmd not in self._queries:
                await self.page(page)
            definition = self._queries.get(cmd)
            if definition is None:
                raise QueryError(f"The page {page} has no query {cmd!r}.")
            try:
                return await self._post_query(
                    definition, params or {}, rows=rows, start=start, count=count
                )
            except _SessionLost:
                self._mark_logged_out()
            except _StaleQuery:
                # Old hash or key: open the page again one time.
                self._queries.pop(cmd, None)
            if attempt:
                break
        raise QueryError(f"Scrigno refused the query {cmd!r} two times.")

    async def _post_query(
        self,
        definition: DataObj,
        params: Mapping[str, Any],
        *,
        rows: int,
        start: int = 0,
        count: bool = False,
    ) -> QueryResult:
        fields: dict[str, str] = {
            "rows": str(rows),
            "startrow": str(start),
            "count": "true" if count else "false",
            "cmdhash": definition.cmd_hash,
            "sqlcmd": definition.cmd,
            "isclientdb": "false",
        }
        fields.update({name: _param(value) for name, value in params.items()})
        if self._state.extra:
            fields["m_cCheck"] = sitepainter.check_token(
                self._state.extra, definition.cmd, self.settings.base_url
            )
        response = await self._send(
            "POST",
            QUERY_SERVLET,
            write=False,
            data=fields,
            headers={"Referer": self._state.home_url or f"{self.settings.base_url}{LOGIN_PAGE}"},
        )
        if self._is_login_reply(response) and self.logged_in:
            raise _SessionLost
        response.raise_for_status()
        text = response.text.strip()
        if text.startswith("ERROR"):
            if "invalid data" in text and self.logged_in:
                raise _StaleQuery
            raise QueryError(f"Scrigno refused the query {definition.cmd!r}: {text[:200]}")
        try:
            result = sitepainter.query_rows(sitepainter.decode_reply(text))
        except ValueError as error:
            raise QueryError(f"Query {definition.cmd!r}: {error}") from None
        self._save_if_changed()
        return result


class _SessionLost(Exception):
    pass


class _StaleQuery(Exception):
    pass


def _param(value: Any) -> str:
    """Format a query parameter like ZtVWeb.valueToStr.

    Dates: YYYY-MM-DD. Date and time: YYYY-MM-DD hh:mm:ss.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)
