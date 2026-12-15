"""Map the Scrigno web app, to find the pages and the queries that tools can use.

This is a development tool. It logs in, opens the home page and the pages that it
links (GET only), and saves the HTML. For each page it lists the queries (SQLDataobj:
name, parameters, rows) and the routines that the page can call (SPLinker). It never
runs a query or a routine. The output holds real data: keep it out of git.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urldefrag, urljoin, urlsplit

from . import html, sitepainter
from .client import ScrignoClient

log = logging.getLogger(__name__)

# Pages and links with these words can change data, end the session or start a download.
UNSAFE = re.compile(
    r"logout|logoff|disconnect|delete|elimina|cancella|remove|rimuovi|save|salva|"
    r"write|scrivi|update|aggiorna|insert|nuovo|nuova|new|import|export|download|"
    r"stampa|print|report|invia|send|esegui|execute|force",
    re.IGNORECASE,
)
# m_cAction values that only show data.
READ_ACTIONS = {"", "query", "view", "start", "show"}
# Page URLs inside JavaScript, for example '../jsp/name_portlet.jsp?x=1'.
JSP_IN_SCRIPT = re.compile(r"""["']((?:\.\./|/)?[\w./-]*\.jsp(?:\?[^"'\s]*)?)["']""")
SKIP_EXTENSIONS = (".js", ".css", ".png", ".gif", ".jpg", ".svg", ".ico", ".woff", ".pdf")


@dataclass
class PageInfo:
    url: str
    title: str
    file: str
    queries: list[dict[str, object]] = field(default_factory=list)
    linkers: list[dict[str, str]] = field(default_factory=list)
    links: list[str] = field(default_factory=list)


@dataclass
class DiscoverResult:
    pages: list[PageInfo] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)


def is_safe(url: str, host: str | None, app_path: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname != host:
        return False
    if not parts.path.startswith(app_path + "/"):
        return False
    if parts.path.lower().endswith(SKIP_EXTENSIONS):
        return False
    if "/servlet/" in parts.path:
        return False  # Servlets run routines and queries.
    if UNSAFE.search(parts.path) or UNSAFE.search(parts.query):
        return False
    actions = parse_qs(parts.query).get("m_cAction", [""])
    return all(action.lower() in READ_ACTIONS for action in actions)


def page_links(page: str, url: str) -> set[str]:
    found = set(html.links(page)) | {m.group(1) for m in JSP_IN_SCRIPT.finditer(page)}
    result: set[str] = set()
    for link in found:
        if link.startswith(("javascript:", "mailto:", "data:", "function:")):
            continue
        result.add(urldefrag(urljoin(url, link)).url)
    return result


async def discover(
    client: ScrignoClient,
    out_dir: Path,
    *,
    depth: int = 1,
    max_pages: int = 100,
    delay: float = 1.0,
) -> DiscoverResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "pages").mkdir(exist_ok=True)
    result = DiscoverResult()
    host = urlsplit(client.settings.base_url).hostname
    app_path = urlsplit(client.settings.base_url).path.rstrip("/")

    home = await client.home()
    queue: list[tuple[str, int]] = [(str(home.url), 0)]
    seen: set[str] = set()
    first = True
    while queue and len(result.pages) < max_pages:
        url, level = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        if not first:
            await asyncio.sleep(delay)
        try:
            text = home.text if first else (await client.get(url)).text
        except Exception as error:  # Note it and go on.
            result.errors[url] = f"{type(error).__name__}: {error}"
            continue
        first = False
        name = f"{len(result.pages):03d}_" + re.sub(r"[^\w.-]+", "_", urlsplit(url).path)[-80:]
        (out_dir / "pages" / f"{name}.html").write_text(text, "utf-8")
        links = sorted(page_links(text, url))
        info = PageInfo(
            url=url,
            title=html.title(text),
            file=f"pages/{name}.html",
            queries=[
                {
                    "name": q.name,
                    "cmd": q.cmd,
                    "parms": q.parameters,
                    "nrows": q.nrows,
                    "count": q.count,
                    "auto_exec": q.auto_exec,
                }
                for q in sitepainter.dataobjs(text)
            ],
            linkers=[asdict(item) for item in sitepainter.linkers(text)],
            links=links,
        )
        result.pages.append(info)
        log.info("%s: %d queries, %d linkers", url, len(info.queries), len(info.linkers))
        if level >= depth:
            continue
        for link in links:
            if link in seen:
                continue
            if is_safe(link, host, app_path):
                queue.append((link, level + 1))
            elif urlsplit(link).hostname == host and link not in result.skipped:
                result.skipped.append(link)

    summary = {
        "pages": [asdict(page) for page in result.pages],
        "queries": sorted({q["cmd"] for page in result.pages for q in page.queries}),
        "routines": sorted(
            {item["servlet"] for page in result.pages for item in page.linkers if item["servlet"]}
        ),
        "skipped": sorted(result.skipped),
        "errors": result.errors,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    return result
