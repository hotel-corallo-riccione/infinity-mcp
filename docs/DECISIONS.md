# Decisions

## D1. Python, uv and the official MCP SDK v2

Same as goprofit-mcp: Python with `uv`, `mcp` 2.x (`MCPServer`), stdio.

## D2. httpx2 for HTTP

`mcp` 2.x already depends on `httpx2`. Tests use `httpx2.MockTransport` with a fake
Scrigno server (`tests/conftest.py`).

## D3. Act like the browser

No public API is known. The client sends the same requests as the framework JavaScript:
the login form post, page GETs, and query posts to `SQLDataProviderServer` with the
`m_cCheck` token.

## D4. Port the framework code, test it against the JavaScript

The `m_cCheck` token (`LibJavascript.tkn`) and the reply decoder (`LibJavascript.xap`)
are ported to Python. The tests have values made by the original JavaScript in Node, with
a fake key. If Zucchetti changes these functions, the tests do not show it: `selftest`
and the first query after an update do.

## D5. Query hashes come from the pages

The `cmdHash` of a query changes with each session (seen on the login page). So the
client cannot keep a list of hashes. It opens the page that defines the query one time
per session and reads the hash. Each data tool must know its page.

## D6. Never force the login, one login try

Scrigno allows one session per user. "Force login" disconnects the other user. The
client never sends it. A failed login is not repeated, because repeated failures can
show a captcha. The user should make a separate Scrigno user for this server.

## D7. Read only first, writes behind a guard

Every request that can change data uses `write=True`. It fails unless
`INFINITY_ALLOW_WRITE=true`. Write tools will also need `confirm=True`. Writes are never
retried.

## D8. Names

Package `infinity_mcp`, command `infinity-mcp`, env prefix `INFINITY_`, tool prefix
`infinity_`. Same pattern as goprofit-mcp. Open: the user can choose `SCRIGNO_`
before the first release.

## D9. License

GNU AGPL 3.0 or later, same as goprofit-mcp. Open: to be confirmed by the user.

## D10. Development tools

- `discover`: opens the home page and the linked pages (GET only, unsafe links and all
  servlets skipped), saves the HTML in `capture/`, and lists the queries and routines of
  each page. It never runs a query.
- `query`: runs one query of one page and writes the rows to `capture/query.json`. For
  mapping only, because it can return guest data.

## D11. Report routines are reads

The Dashboard di analisi runs stored procedures. They fill work tables for a random
report id and do not change hotel data. The client calls them with `write=False`, so
they work when writes are off. Other routines keep `write=True` by default.

## D12. Record a browser to map complex pages

Some pages compute many values in JavaScript (the Dashboard di analisi sends 203
parameters). Reading the code is slow and can be wrong. A Playwright script (not in the
package, in `capture/`) opens the page with the saved session, sets the filters like the
user, and records all requests. The Python code then sends the same requests. A test
compares the two output files (same cells).

## D13. Memory as Markdown files

Same as goprofit-mcp: procedures are Markdown files in the memory folder, with an index.
The tool `infinity_memory` reads them. The assistant edits them with its file tools. A
procedure maps the user's steps in Scrigno to tool values.

## D14. Report files go to a local folder

Reports are saved in `INFINITY_EXPORT_DIR` (default: `<download folder>/infinity-mcp`).
The tool returns the path, not the content: the files are big and are data tables.

## D15. The assistant learns procedures from the user

Users teach new tasks to the assistant like to a trainee. The skill
`skills/infinity-apprendista` gives the interview (menu path, screens, screenshots, the
values that change each time, a check for the result), the procedure template and the
test run. The server instructions say the same in short, for assistants without the
skill.

Claude Desktop chat has no file tools, so the server has `infinity_memory_save`. It
writes only Markdown files in the memory folder (no paths), never deletes, and keeps
each old text in `memory/.history/`. It never calls Scrigno, so it is not behind the
write guard (D7). A task that no tool can do is saved with "Status: needs a new tool"
and a section for the developer: the file is the specification of the next tool.
