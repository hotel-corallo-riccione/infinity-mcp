"""Helpers for the Zucchetti SitePainter / Portal Studio framework that Scrigno uses.

Pure functions, no network. They do what the framework JavaScript does in the browser:

- read the session key from the `m_cExtra` meta tag of a page,
- make the `m_cCheck` token that the server checks on queries and routines
  (`LibJavascript.tkn` in stdFunctions.js),
- decode a query reply that is not plain JSON (`LibJavascript.xap`),
- read the query definitions ("SQLDataobj") of a page,
- turn a query reply (Fields + Data) into rows.

See docs/API.md for the protocol.
"""

from __future__ import annotations

import json
import random
import re
import string
from dataclasses import dataclass
from datetime import datetime
from html import unescape as html_unescape
from typing import Any
from urllib.parse import urlsplit

EXTRA_META = re.compile(
    r"""<meta\s+content=["']([^"']+)["']\s+name=["']m_cExtra["']""", re.IGNORECASE
)
EXTRA_ID = re.compile(r"id= *([^,]+), *serverdatetime= *([^ ,]+), *servertz=([^ ,]+)")
# A query definition in a page: this.<name>=new ZtVWeb._SQP(this,{...});
DATAOBJ = re.compile(r"this\.(\w+)=new ZtVWeb\._SQP\(this,(\{.*?\})\);\s*$", re.MULTILINE)
# A hidden variable with its start value: new ZtVWeb._VC(this,'name','id','type','value',...)
VARIABLE = re.compile(r"new ZtVWeb\._VC\(this,'(\w+)',(?:'[\w]*'|null),'\w+','((?:[^'\\]|\\.)*)'")
# Pass phrase of LibJavascript.xap in VisualWEB.js (RenderQuery).
REPLY_PASS = "prova"
_ALPHABET = string.ascii_lowercase + string.digits


def extra_id(page: str) -> str | None:
    """Return the session key of the m_cExtra meta tag, or None.

    The tag looks like `id=<number>~<token> <hex key>, serverdatetime=..., servertz=...`.
    """
    meta = EXTRA_META.search(page)
    if not meta:
        return None
    content = meta.group(1)
    parts = EXTRA_ID.search(content)
    return (parts.group(1) if parts else content).strip()


def script_base(base_url: str) -> str:
    """Value of SetNumberSettings.normKey('') without 'stdFunctions.js'.

    The browser makes `<protocol>//<host>:<port><path>/`. The port is empty for the
    default port, but the colon stays.
    """
    parts = urlsplit(base_url.rstrip("/") + "/")
    port = "" if parts.port is None else str(parts.port)
    return f"{parts.scheme}://{parts.hostname}:{port}{parts.path}"


def _nonce(now: datetime | None = None) -> str:
    """AlfaKeyGen(10) followed by the local time as YYYYMMDDhhmmss."""
    rng = random.SystemRandom()
    key = rng.choice(string.ascii_lowercase) + "".join(rng.choice(_ALPHABET) for _ in range(9))
    return key + (now or datetime.now()).strftime("%Y%m%d%H%M%S")


def check_token(extra: str, value: str, base_url: str, *, nonce: str | None = None) -> str:
    """Return the m_cCheck value for `value` (LibJavascript.tkn in stdFunctions.js).

    `extra` is the session key from extra_id(). `value` is the query name (sqlcmd) for
    a query, or the URL path for a routine (for example /scrigno430/servlet/name).
    """
    first, _, second = extra.partition(" ")
    ident = (nonce or _nonce()) + script_base(base_url) + first
    key = second + ident

    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + ord(key[i % len(key)])) % 256
        state[i], state[j] = state[j], state[i]

    data: list[int] = []
    for char in value:
        code = ord(char)
        data += [code & 0xFF, code >> 8]

    result = ["00"] * 8
    i = j = 0
    for position, byte in enumerate(data):
        i = (i + 1) % 256
        j = (j + state[i]) % 256
        state[i], state[j] = state[j], state[i]
        result[position % 8] = f"{byte ^ state[(state[i] + state[j]) % 256]:02x}"

    start = len(data) % 8
    digest = "".join(result[(start + k) % 8] for k in range(8)).lstrip("0")
    return f"{ident} {digest}"


def unscramble(text: str, password: str = REPLY_PASS) -> str:
    """Decode a reply made with LibJavascript.xap (4 hex digits for each character)."""
    codes = [int(text[i : i + 4], 16) for i in range(0, len(text) - len(text) % 4, 4)]
    seed = ord(password[0])
    for char in password[1:]:
        seed ^= ord(char)
    length = len(password)
    position = seed % length
    out: list[str] = []
    for code in codes:
        position = (position + 1) % length
        if position == seed % length:
            seed ^= ord(password[position])
        out.append(chr(code ^ (ord(password[position]) ^ seed)))
    return "".join(out)


def decode_reply(text: str) -> dict[str, Any]:
    """Parse the reply of SQLDataProviderServer. Raise ValueError if it is not a query reply."""
    body = text.strip()
    if body and not body.startswith("{"):
        body = unscramble(body)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as error:
        raise ValueError(f"not a query reply: {text[:120]!r}") from error
    if not isinstance(data, dict):
        raise ValueError(f"not a query reply: {text[:120]!r}")
    return data


@dataclass(frozen=True)
class QueryResult:
    fields: list[str]
    rows: list[dict[str, Any]]
    types: str
    count: int | None
    more: bool


def query_rows(reply: dict[str, Any]) -> QueryResult:
    """Turn a query reply into rows.

    Data has one list for each row, then one string with the query state:
    `<bof><eof flag>,<one type letter for each field>,<count>`. The second letter is
    't' when more rows are on the server.
    """
    if reply.get("ERROR"):
        raise ValueError(str(reply["ERROR"]))
    fields = [str(name) for name in reply.get("Fields") or []]
    data = list(reply.get("Data") or [])
    state = str(data.pop()) if data and isinstance(data[-1], str) else ""
    flags, _, rest = state.partition(",")
    types, _, count = rest.partition(",")
    rows = [dict(zip(fields, row, strict=False)) for row in data if isinstance(row, list)]
    try:
        total = int(count)
    except ValueError:
        total = None
    return QueryResult(
        fields=fields,
        rows=rows,
        types=types,
        count=total if total is not None and total >= 0 else None,
        more=len(flags) > 1 and flags[1] == "t",
    )


@dataclass(frozen=True)
class DataObj:
    """A query that a page runs (ZtVWeb._SQP, type SQLDataobj)."""

    name: str
    cmd: str
    cmd_hash: str
    parms: str
    nrows: int
    count: bool
    auto_exec: str
    raw: dict[str, Any]

    @property
    def parameters(self) -> dict[str, str]:
        """Query parameter -> page control (or fixed value) that gives its value."""
        result: dict[str, str] = {}
        for item in self.parms.split(","):
            item = item.strip()
            if not item:
                continue
            name, _, source = item.partition("=")
            result[name.strip()] = (source or name).strip()
        return result


def dataobjs(page: str) -> list[DataObj]:
    """Return the query definitions of a page, in page order."""
    found: list[DataObj] = []
    for match in DATAOBJ.finditer(page):
        try:
            config = json.loads(match.group(2))
        except json.JSONDecodeError:
            continue
        if not isinstance(config, dict) or not config.get("cmd"):
            continue
        try:
            nrows = int(config.get("nrows") or 0)
        except ValueError:
            nrows = 0
        found.append(
            DataObj(
                name=config.get("name") or match.group(1),
                cmd=str(config["cmd"]),
                cmd_hash=str(config.get("cmdHash") or ""),
                parms=str(config.get("parms") or ""),
                nrows=nrows,
                count=str(config.get("count")).lower() == "true",
                auto_exec=str(config.get("auto_exec") or ""),
                raw=config,
            )
        )
    return found


LINKER = re.compile(
    r"this\.(\w+)=new ZtVWeb\.SPLinkerCtrl\(this,(\{.*?\})\);[ \t]*\r?\n"
    r"(?:this\.\1\.m_cID='([0-9a-fA-F]+)';)?",
    re.MULTILINE,
)
FUNCTION_RESULT = "Function return value:"
FUNCTION_ERROR = "\nError message:"


@dataclass(frozen=True)
class Linker:
    """A call from a page to a routine or another page (ZtVWeb.SPLinkerCtrl)."""

    name: str
    servlet: str
    action: str
    entity_type: str
    parms: str
    m_cid: str = ""
    # Sent as m_cAllowedCmds. It changes with each page render.
    allowed: str = ""

    @property
    def routine(self) -> str:
        """Servlet name without a path, for example scr_f_scrigno_idrandomsession."""
        return self.servlet.rsplit("/", 1)[-1]


def linkers(page: str) -> list[Linker]:
    found: list[Linker] = []
    for match in LINKER.finditer(page):
        try:
            config = json.loads(match.group(2))
        except json.JSONDecodeError:
            continue
        if not isinstance(config, dict):
            continue
        found.append(
            Linker(
                name=str(config.get("name") or match.group(1)),
                servlet=str(config.get("servlet") or ""),
                action=str(config.get("action") or ""),
                entity_type=str(config.get("entity_type") or ""),
                parms=str(config.get("parms") or ""),
                m_cid=match.group(3) or "",
                allowed=str(config.get("allowedEntities") or ""),
            )
        )
    return found


def function_result(text: str) -> tuple[str, str | None]:
    """Return value and error message of a routine reply (ZtVWeb.JSURL.unwrap).

    The reply has `Function return value:<value> -->`, and `Error message:<text>` before
    it when the routine failed. A reply without these markers is returned as it is.
    """
    text = text.replace("&euro;", "\u20ac")
    error = None
    error_at = text.find(FUNCTION_ERROR)
    if error_at > -1:
        end = text.rfind("\n" + FUNCTION_RESULT)
        error = text[error_at + len(FUNCTION_ERROR) : end if end > error_at else None].strip()
    start = text.find(FUNCTION_RESULT)
    end = text.rfind(" -->")
    if start == -1 or end == -1 or start > end:
        return text, error
    value = text[start + len(FUNCTION_RESULT) : end]
    if value.endswith("\r\n"):
        value = value[:-2]
    if value.endswith(("\r", "\n")):
        value = value[:-1]
    return value.replace("--&gt;", "-->"), error


def variables(page: str) -> dict[str, str]:
    """Start values of the hidden variables of a page (ZtVWeb._VC)."""
    result: dict[str, str] = {}
    for name, value in VARIABLE.findall(page):
        result.setdefault(name, js_unescape(value))
    return result


def js_unescape(value: str) -> str:
    return re.sub(
        r"\\x([0-9a-fA-F]{2})|\\u([0-9a-fA-F]{4})|\\(.)",
        lambda m: (
            chr(int(m.group(1) or m.group(2), 16)) if (m.group(1) or m.group(2)) else m.group(3)
        ),
        value,
    )


REFRESH = re.compile(
    r"""<meta\s+http-equiv=["']refresh["']\s+content=["']\d+;\s*url=([^"']+)["']""", re.IGNORECASE
)


def refresh_url(page: str, base_url: str) -> str | None:
    """Target of a <meta http-equiv="refresh"> tag, as a full URL, or None."""
    match = REFRESH.search(page)
    if not match:
        return None
    url = html_unescape(match.group(1).strip())
    if url.startswith("//"):
        url = f"{urlsplit(base_url).scheme}:{url}"
    return url
