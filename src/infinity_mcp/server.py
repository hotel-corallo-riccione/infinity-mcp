"""The MCP server: Infinity Scrigno tools for an AI assistant."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal

import httpx2
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import dashboard
from .client import ScrignoClient, ScrignoError
from .config import Settings

log = logging.getLogger(__name__)

INSTRUCTIONS = """\
Infinity Scrigno (Zucchetti, hosted by GP Dati) is the hotel property management
system (PMS): reservations, guests, rooms, bills and statistics.

Guest data is personal data. Tools give totals by default. Ask for guest names,
contacts or documents only when the user asks for them.

Memory: infinity_memory gives the user's notes and procedures (Markdown files with an
index). Read the index before a task. If the task has a procedure file, follow it. When
the user gives a new rule or corrects you, update the file as the index tells, with
infinity_memory_save (it keeps the old text).

New tasks: if a task has no procedure, ask the user to teach it, like a trainee: the menu
path, every screen and setting (screenshots help), the values that change each time,
and how to check the result. Save it as a procedure and add it to the index. If no tool
can do it yet, save it anyway as "needs a new tool" and say so.

Reports: infinity_dashboard_report runs Datawarehouse > Dashboard di analisi and saves
the file (Excel) on this computer. It takes one or two minutes. The file has one row for
each day and segment (a data table for a pivot), not a summary.

The login is automatic. If a tool says that the user is already connected in another
place, tell the user: this server never forces the login, because that disconnects the
other user.

This server is unofficial. It reads the same pages as the web app.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True)
LOCAL_READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
LOCAL_WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
MEMORY_INDEX = "INDEX.md"
MEMORY_FILE = re.compile(r"[\w-][\w.-]*\.md")  # One file in the memory folder, no path.
MEMORY_HISTORY = ".history"  # Old versions of the memory files.
MEMORY_MAX_CHARS = 200_000
_OPTIONS = dashboard.describe_options()


def _memory_name(file: str | None) -> str:
    """The file name in the memory folder, with .md. Refuses paths."""
    name = (file or MEMORY_INDEX).strip()
    if not name.endswith(".md"):
        name += ".md"
    if not MEMORY_FILE.fullmatch(name):
        raise ToolError(f"'{file}' is not a file name of the memory folder.")
    return name


def _memory_files(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.glob("*.md")) if folder.is_dir() else []


def _keys(name: str) -> str:
    return ", ".join(f"{key} ({label})" for key, label in _OPTIONS[name].items())


@dataclass
class AppContext:
    client: ScrignoClient


class ConnectionStatus(BaseModel):
    base_url: str
    username: str | None
    credentials_set: bool
    company: str | None
    logged_in: bool = Field(description="A login worked before. The server can still end it.")
    logged_in_at: float | None
    write_enabled: bool


class LoginResult(BaseModel):
    status: str
    message: str


class Memory(BaseModel):
    folder: str = Field(description="The memory folder. Edit its files with your file tools.")
    file: str
    exists: bool
    text: str | None
    files: list[str] = Field(description="All Markdown files of the memory folder.")


class MemorySaved(BaseModel):
    file: str = Field(description="Full path of the saved file.")
    created: bool = Field(description="True if the file is new.")
    previous_copy: str | None = Field(
        description="Copy of the old text, in the .history folder. None for a new file."
    )
    files: list[str] = Field(description="All Markdown files of the memory folder.")


class ReportFile(BaseModel):
    file: str = Field(description="Full path of the saved file on this computer.")
    size_bytes: int
    rows: int = Field(description="Data rows that Scrigno made for the report.")
    report: str = Field(description="Scrigno report name (print layout).")
    filters: dict[str, object]


@contextmanager
def tool_errors() -> Iterator[None]:
    """Show Scrigno and network errors to the model as tool errors."""
    try:
        yield
    except ScrignoError as error:
        raise ToolError(str(error)) from error
    except httpx2.HTTPError as error:
        raise ToolError(f"Cannot reach Scrigno: {error}") from error


def create_server(client_factory: Callable[[], ScrignoClient] | None = None) -> MCPServer:
    """Make the server. Tests give a client_factory with a fake Scrigno."""

    @asynccontextmanager
    async def lifespan(server: MCPServer) -> AsyncIterator[AppContext]:
        client = client_factory() if client_factory else ScrignoClient(Settings())
        try:
            yield AppContext(client=client)
        finally:
            await client.aclose()

    mcp = MCPServer("Infinity Scrigno", instructions=INSTRUCTIONS, lifespan=lifespan)

    def app(ctx: Context[AppContext]) -> AppContext:
        return ctx.request_context.lifespan_context

    @mcp.tool(title="Scrigno connection status", annotations=READ_ONLY)
    async def infinity_status(ctx: Context[AppContext]) -> ConnectionStatus:
        """Show the login state of the Scrigno connection. Never starts a login."""
        return ConnectionStatus(**app(ctx).client.status())

    @mcp.tool(
        title="Log in to Scrigno",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )
    async def infinity_login(ctx: Context[AppContext]) -> LoginResult:
        """Log in to Scrigno with the configured user, if there is no session.

        Other tools log in automatically. Use this tool only to check the login.
        """
        with tool_errors():
            await app(ctx).client.ensure_logged_in()
        return LoginResult(status="logged_in", message="Logged in to Scrigno.")

    @mcp.tool(title="Scrigno memory (the user's notes and procedures)", annotations=LOCAL_READ)
    async def infinity_memory(
        ctx: Context[AppContext],
        file: Annotated[
            str | None,
            Field(
                description="A file of the index, for example 'dashboard_analisi.md'. "
                "Empty: INDEX.md."
            ),
        ] = None,
    ) -> Memory:
        """The user's memory: Markdown notes and procedures for Scrigno tasks.

        Read INDEX.md (no file) before a task. It tells which file to read for the task and
        how to update the notes. If there is no procedure for a task, ask the user.
        """
        folder = app(ctx).client.settings.memory_path
        name = _memory_name(file)
        try:
            text: str | None = (folder / name).read_text("utf-8")
        except FileNotFoundError:
            text = None
        except OSError as error:
            raise ToolError(f"Cannot read the memory file {folder / name}: {error}") from error
        return Memory(
            folder=str(folder),
            file=name,
            exists=text is not None,
            text=text,
            files=_memory_files(folder),
        )

    @mcp.tool(title="Save a Scrigno memory file", annotations=LOCAL_WRITE)
    async def infinity_memory_save(
        ctx: Context[AppContext],
        file: Annotated[
            str,
            Field(description="File name in the memory folder, for example 'arrivi_giorno.md'."),
        ],
        text: Annotated[str, Field(description="The whole new text of the file (Markdown).")],
    ) -> MemorySaved:
        """Save one file of the user's memory (a procedure, or INDEX.md). Local only.

        The text replaces the whole file: read the file first, change it, send all of it.
        The old text is kept in the .history folder. Use it when the user teaches a new
        procedure or corrects one, and to add the procedure to INDEX.md. Never write guest
        names, contacts or documents in the memory. Scrigno is not touched.
        """
        folder = app(ctx).client.settings.memory_path
        name = _memory_name(file)
        if not text.strip():
            raise ToolError("The text is empty. This tool never deletes a memory file.")
        if len(text) > MEMORY_MAX_CHARS:
            raise ToolError(f"The text is too long (more than {MEMORY_MAX_CHARS} characters).")
        if not text.endswith("\n"):
            text += "\n"
        path = folder / name
        previous: Path | None = None
        try:
            old = path.read_text("utf-8") if path.exists() else None
            if old != text:
                folder.mkdir(parents=True, exist_ok=True)
                if old is not None:
                    history = folder / MEMORY_HISTORY
                    history.mkdir(exist_ok=True)
                    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                    previous = history / f"{path.stem}.{stamp}.md"
                    previous.write_text(old, "utf-8")
                path.write_text(text, "utf-8")
                log.info("Memory file saved: %s", path)
        except OSError as error:
            raise ToolError(f"Cannot save the memory file {path}: {error}") from error
        return MemorySaved(
            file=str(path),
            created=old is None,
            previous_copy=str(previous) if previous else None,
            files=_memory_files(folder),
        )

    @mcp.tool(
        title="Scrigno Dashboard di analisi (save as Excel)",
        annotations=ToolAnnotations(
            read_only_hint=True, open_world_hint=True, idempotent_hint=False
        ),
    )
    async def infinity_dashboard_report(
        ctx: Context[AppContext],
        date_from: Annotated[date, Field(description="First day (Dal).")],
        date_to: Annotated[date, Field(description="Last day (al).")],
        analysis: Annotated[
            Literal["previsione", "consolidato"],
            Field(description="Stato: previsione (forecast, on the books) or consolidato."),
        ] = "previsione",
        period: Annotated[
            Literal["total", "day", "week", "week_weekday", "weekday"],
            Field(
                description="Periodo: "
                + ", ".join(f"{k} ({v})" for k, v in _OPTIONS["period"].items())
            ),
        ] = "day",
        weeks: Annotated[int, Field(ge=1, le=52, description="Settimane.")] = 4,
        last_year: Annotated[
            list[Literal["actual", "budget", "otb", "forecast"]],
            Field(description="Includi ultimo anno: actual, budget, otb (On the Books), forecast."),
        ] = ["actual"],  # noqa: B006
        previous_years: Annotated[
            list[Literal["actual", "budget", "otb"]],
            Field(
                description="Includi anni precedenti: actual, budget, otb (OTB alla stessa data)."
            ),
        ] = [],  # noqa: B006
        data: Annotated[list[str], Field(description="Tab DATI, keys: " + _keys("data"))] = [],  # noqa: B006
        segments: Annotated[
            list[str], Field(description="Tab SEGMENTI (Semplici), keys: " + _keys("segments"))
        ] = ["summary"],  # noqa: B006
        client_analysis: Annotated[
            bool, Field(description="Tab CLIENTI: Analisi Clienti.")
        ] = False,
        booking_status: Annotated[
            list[str],
            Field(
                description="Tab STATO PRENO, the checked states, keys: " + _keys("booking_status")
            ),
        ] = ["guaranteed", "optional", "optional_deposit"],  # noqa: B006
        revenue_distinct: Annotated[
            bool, Field(description="Tab ALTRI, Calcolo Ricavi: Distinct.")
        ] = False,
        output: Annotated[
            Literal["XLSX", "XLS", "PDF"], Field(description="File format.")
        ] = "XLSX",
    ) -> ReportFile:
        """Run Datawarehouse > Dashboard di analisi and save the printed report locally.

        Same filters as the Scrigno page (tab Date). Read the procedure in infinity_memory
        first: it gives the user's usual filters. Scrigno only fills its report work
        tables: no hotel data changes.
        """
        request = dashboard.DashboardRequest(
            date_from=date_from,
            date_to=date_to,
            analysis=analysis,
            period=period,
            weeks=weeks,
            last_year=set(last_year),
            previous_years=set(previous_years),
            data=list(data),
            segments=list(segments),
            client_analysis=client_analysis,
            booking_status=set(booking_status),
            revenue_distinct=revenue_distinct,
        )
        client = app(ctx).client
        with tool_errors():
            result = await dashboard.run(
                client, request, client.settings.export_path, output=output
            )
        return ReportFile(
            file=str(result.file),
            size_bytes=result.file.stat().st_size,
            rows=result.rows,
            report=result.report,
            filters={
                "analysis": analysis,
                "date_from": date_from.isoformat(),
                "date_to": date_to.isoformat(),
                "period": period,
                "last_year": sorted(last_year),
                "previous_years": sorted(previous_years),
                "data": list(data),
                "segments": list(segments),
                "client_analysis": client_analysis,
                "booking_status": sorted(booking_status),
                "revenue_distinct": revenue_distinct,
            },
        )

    return mcp


mcp = create_server()
