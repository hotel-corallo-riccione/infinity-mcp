"""Command line: infinity-mcp serve | login | status | logout | selftest | menu | dashboard |
discover | query."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

from .client import ScrignoClient, ScrignoError
from .config import Settings

log = logging.getLogger("infinity_mcp.cli")


def _client() -> ScrignoClient:
    return ScrignoClient(Settings())


async def _login() -> int:
    async with _client() as client:
        await client.ensure_logged_in()
        print(f"Logged in. Company: {client.status()['company']}")
    return 0


async def _status() -> int:
    async with _client() as client:
        print(json.dumps(client.status(), indent=2))
    return 0


async def _logout() -> int:
    async with _client() as client:
        client.forget_session()
    print("The saved Scrigno session is deleted.")
    return 0


async def _selftest() -> int:
    from .selftest import run_selftest

    async with _client() as client:
        results = await run_selftest(client)
    for check in results:
        mark = "OK  " if check.ok else "FAIL"
        print(f"{mark} {check.name:24} {check.seconds:5.1f}s  {check.detail}")
    failed = sum(not check.ok for check in results)
    print(f"{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


async def _menu() -> int:
    from .menu import full_menu

    async with _client() as client:
        for item in await full_menu(client):
            print(f"{' > '.join(item.path)}\t{item.link}")
    return 0


async def _dashboard(
    date_from: str, date_to: str, options: str, output: str, out: Path | None
) -> int:
    from datetime import date

    from . import dashboard

    values = json.loads(options) if options else {}
    for name in ("last_year", "previous_years", "booking_status"):
        if name in values:
            values[name] = set(values[name])
    request = dashboard.DashboardRequest(
        date_from=date.fromisoformat(date_from), date_to=date.fromisoformat(date_to), **values
    )
    async with _client() as client:
        result = await dashboard.run(
            client, request, out or client.settings.export_path, output=output
        )
    print(f"{result.rows} rows, report {result.report}")
    print(f"File: {result.file}")
    return 0


async def _discover(out: Path | None, depth: int, max_pages: int, delay: float) -> int:
    from .discover import discover

    out_dir = out or Path("capture") / time.strftime("discover-%Y%m%d-%H%M%S")
    async with _client() as client:
        result = await discover(client, out_dir, depth=depth, max_pages=max_pages, delay=delay)
    queries = {q["cmd"] for page in result.pages for q in page.queries}
    print(f"Pages: {len(result.pages)}  Queries: {len(queries)}  Skipped: {len(result.skipped)}")
    print(f"Output: {out_dir}/summary.json (real data, do not commit)")
    return 0


async def _query(page: str, cmd: str, params: list[str], rows: int, out: Path) -> int:
    values = dict(item.split("=", 1) for item in params)
    async with _client() as client:
        result = await client.query(cmd, page=page, params=values, rows=rows, count=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "fields": result.fields,
                "types": result.types,
                "count": result.count,
                "more": result.more,
                "rows": result.rows,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    print(f"{len(result.rows)} rows, fields: {', '.join(result.fields)}")
    print(f"Output: {out} (real data, do not commit)")
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="infinity-mcp", description=__doc__)
    parser.add_argument("-v", "--verbose", action="store_true", help="show debug logs")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser(
        "serve", help="run the MCP server: stdio by default, or HTTP on localhost with --port"
    )
    serve.add_argument(
        "--port",
        type=int,
        help="serve streamable HTTP on 127.0.0.1:PORT/mcp, one process for all local chats",
    )
    commands.add_parser("login", help="log in and save the session")
    commands.add_parser("status", help="show the saved login state")
    commands.add_parser("logout", help="delete the saved session")
    commands.add_parser("selftest", help="check that Scrigno still works (read only)")

    commands.add_parser("menu", help="list the menu items of all areas, with their pages")

    dash = commands.add_parser(
        "dashboard", help="Datawarehouse > Dashboard di analisi, saved as a file"
    )
    dash.add_argument("date_from", help="first day, YYYY-MM-DD")
    dash.add_argument("date_to", help="last day, YYYY-MM-DD")
    dash.add_argument(
        "--options",
        default="",
        help='filters as JSON, for example \'{"analysis": "previsione", "data": ["adr"]}\'',
    )
    dash.add_argument("--format", default="XLSX", choices=["XLSX", "XLS", "PDF"])
    dash.add_argument("--out", type=Path, help="output folder (default: INFINITY_EXPORT_DIR)")

    disc = commands.add_parser("discover", help="map the web app, GET only (development tool)")
    disc.add_argument("--out", type=Path, help="output folder (default: capture/discover-<time>)")
    disc.add_argument("--depth", type=int, default=1, help="link depth from the home page")
    disc.add_argument("--max-pages", type=int, default=100)
    disc.add_argument("--delay", type=float, default=1.0, help="seconds between requests")

    query = commands.add_parser("query", help="run one query of a page (development tool)")
    query.add_argument("page", help="page that defines the query, for example jsp/x_portlet.jsp")
    query.add_argument("cmd", help="query name (sqlcmd)")
    query.add_argument("param", nargs="*", help="query parameters as name=value")
    query.add_argument("--rows", type=int, default=20)
    query.add_argument("--out", type=Path, default=Path("capture") / "query.json")

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s",
    )
    if not args.verbose:
        logging.getLogger("httpx2").setLevel(logging.WARNING)

    if args.command == "serve":
        from .server import mcp

        if args.port:
            # Localhost only: the endpoint has no login of its own.
            mcp.run(transport="streamable-http", host="127.0.0.1", port=args.port)
        else:
            mcp.run()
        return

    try:
        if args.command == "login":
            code = asyncio.run(_login())
        elif args.command == "status":
            code = asyncio.run(_status())
        elif args.command == "logout":
            code = asyncio.run(_logout())
        elif args.command == "selftest":
            code = asyncio.run(_selftest())
        elif args.command == "menu":
            code = asyncio.run(_menu())
        elif args.command == "dashboard":
            code = asyncio.run(
                _dashboard(args.date_from, args.date_to, args.options, args.format, args.out)
            )
        elif args.command == "discover":
            code = asyncio.run(_discover(args.out, args.depth, args.max_pages, args.delay))
        else:
            code = asyncio.run(_query(args.page, args.cmd, args.param, args.rows, args.out))
    except ScrignoError as error:
        print(f"Error: {error}", file=sys.stderr)
        code = 1
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)


if __name__ == "__main__":
    main()
