# Specifications

## Goal

A local MCP server (stdio) that gives an AI assistant access to the hotel's Infinity
Scrigno (Zucchetti hotel PMS, hosted by GP Dati). Scrigno has no public API that we know
of. The server acts like the browser and uses the internal requests of the web app.

Phase 1: read-only tools. Phase 2: write tools, behind a guard, if the user wants them.

Later: use it with goprofit-mcp. Scrigno gives revenue and occupancy. GoProfit gives
costs.

## Components

| Module | Job |
| --- | --- |
| `config.py` | Settings from env vars and `.env` files (`INFINITY_` prefix). |
| `state.py` | Session file: cookies, session key, company, home URL. Mode 600, folder 700. Audit log of writes. |
| `sitepainter.py` | Framework helpers, no network: session key, `m_cCheck` token, reply decoder, query and routine definitions of a page, query rows. |
| `loginpage.py` | Login page: form fields, result code and message, captcha, OTP. |
| `client.py` | Login (with the regional settings step), session reuse, new login when the session ends, pages, queries, routines, write guard. |
| `menu.py` | Application areas and their menus. |
| `dashboard.py` | Datawarehouse > Dashboard di analisi: filters, stored procedure, print, file. |
| `html.py` | HTML helpers. |
| `server.py` | MCP tools. |
| `selftest.py` | Read-only check (`infinity-mcp selftest`). |
| `discover.py` | Development tool: maps pages, queries and routines (GET only). |
| `cli.py` | Commands: `serve`, `login`, `status`, `logout`, `selftest`, `menu`, `dashboard`, `discover`, `query`. |

## Settings

| Variable | Default | Job |
| --- | --- | --- |
| `INFINITY_USERNAME`, `INFINITY_PASSWORD` | — | Scrigno login. Use a separate user. |
| `INFINITY_COMPANY` | first company in the list | Company code (`g_codazi`). |
| `INFINITY_BASE_URL` | `https://iscrigno.gpdatiweb.com/scrigno430` | Web root. |
| `INFINITY_ALLOW_WRITE` | `false` | Allow requests that change data. |
| `INFINITY_STATE_DIR` | `~/.local/state/infinity-mcp` | Session file, audit log. |
| `INFINITY_MEMORY_DIR` | `<state dir>/memory` | The user's memory: `INDEX.md` and procedure files. |
| `INFINITY_EXPORT_DIR` | `<download folder>/infinity-mcp` | Files that tools save (reports). |
| `INFINITY_TIMEOUT` | `30` | Seconds per request. |
| `INFINITY_MAX_CONCURRENCY` | `2` | Requests at the same time. |

Files: environment, then `./.env`, then `~/.config/infinity-mcp/config.env`.

## Login and session

- Login: see `docs/API.md`. One try for each call: the client never repeats a failed
  login (failed logins can show a captcha).
- Never force the login. If Scrigno says that the user is already connected, stop and
  tell the user.
- If a captcha is shown, stop and tell the user to log in one time in the browser.
- The session (cookies, session key) is saved and used again by the CLI and the server.
- If a reply shows that the session ended, the client logs in again one time and sends
  the request again.

## Queries

- `client.query(cmd, page=..., params=...)` opens the page that defines the query (GET)
  one time per session, reads the query hash, then posts the query.
- If Scrigno answers `ERROR: invalid data`, the client opens the page again one time
  (new hash and key), then tries again.

## Routines

- `client.call(routine, page=..., params=..., write=True)` opens the page one time per
  session, reads the routine id (`m_cID`), then posts the call.
- `write=True` is the default. Only routines known to only read use `write=False`.

## Tools

| Tool | Job |
| --- | --- |
| `infinity_status` | Login state. Never logs in. |
| `infinity_login` | Log in if there is no session. |
| `infinity_memory` | The user's memory: `INDEX.md` or one Markdown file. Local read only. |
| `infinity_memory_save` | Save one memory file (whole text). Local only, never Scrigno. The old text goes to `memory/.history/`. |
| `infinity_dashboard_report` | Dashboard di analisi (tab Date) with the page filters. Saves the printed report (XLSX, XLS or PDF) in the export folder. Returns the path and the number of rows. |

Planned: arrivals and departures, guests in house (totals by default), more reports.

## Memory

Same model as goprofit-mcp. The memory folder has `INDEX.md` (which file to read for
which task, how to update the notes) and one Markdown file for each procedure. The
assistant reads the index before a task, then the procedure file, and calls the tools
with the values of the procedure. Files can hold real hotel data: they stay out of git.

The assistant saves new and changed procedures with `infinity_memory_save`, so it works
also in a chat with no file tools. The skill `skills/infinity-apprendista` tells it how
to learn a new procedure from the user (see D15).

## Privacy

Guest data is personal data (GDPR). Tools give totals by default and give names,
contacts or documents only when the user asks. Real data stays in `capture/` (ignored by
git). Tests use sample data only.
