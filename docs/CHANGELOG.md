# Changelog

## Unreleased

- Project setup: Python package, `uv`, MCP SDK v2. License: GNU AGPL 3.0 or later.
- Login to Scrigno with the login form, with the regional settings step. The session is saved and used again. The
  server never forces the login and stops if a captcha is shown.
- New login when the Scrigno session ends.
- Queries of the web app (`SQLDataProviderServer`) with the `m_cCheck` token.
- Write guard: changes to Scrigno data are blocked unless `INFINITY_ALLOW_WRITE=true`.
- Tools: `infinity_status`, `infinity_login`.
- Routine calls of the web app, behind the write guard by default.
- Menu of all areas (`menu` command).
- Dashboard di analisi (Datawarehouse): new tool `infinity_dashboard_report` and command
  `dashboard`. The report is saved as an Excel file (XLSX) on this computer.
- Memory: new tool `infinity_memory`. Procedures are Markdown files with an index, as in
  goprofit-mcp. New settings `INFINITY_MEMORY_DIR` and `INFINITY_EXPORT_DIR`.
- Commands: `serve`, `login`, `status`, `logout`, `selftest`, `menu`, `dashboard`, `discover`, `query`.
- Windows: the session-file permission test checks the file mode only on Linux and macOS
  (Windows has no Unix file modes). All 49 tests pass on Windows 11.
- README: new "Windows" part with the install steps.
- Memory: new tool `infinity_memory_save`. It saves a procedure or the index and keeps
  the old text in `memory/.history/`.
- Docs: the XLS format of the Dashboard di analisi has Scrigno's Excel macros. They make
  the summary sheets when the user opens the file in Excel.
- Skill `infinity-apprendista`: the user teaches a new procedure, the assistant asks for
  the pages, screenshots and variables, saves the procedure, and tests it.
