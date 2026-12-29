# Infinity Scrigno MCP

This tool connects an AI assistant (for example Claude) to your hotel system, Infinity
Scrigno by Zucchetti. The assistant can then read your Scrigno data and answer questions
about it.

This tool is **unofficial**. Zucchetti and GP Dati do not make it and do not support it.
It uses the same pages as the Scrigno website. If Scrigno changes, this tool can stop
working until we update it.

**Status: early work.** The tool can log in and make one report: the "Dashboard di
analisi" (Datawarehouse), saved as an Excel file on this computer.

## What you can ask

- "Make the forecast report from the 15th to the 31st of this month, by day, and save it
  as Excel."

The assistant follows the procedures in your memory folder (see below). The file goes to
the folder `Downloads/infinity-mcp`.

## Before you start

- **Use a separate Scrigno user for this tool.** Scrigno lets one user be connected in
  one place only. If the tool uses your user, it can disconnect you, and you can
  disconnect it. The tool never forces the login.
- Guest data is personal data. The assistant gives totals. It shows guest names or
  contacts only when you ask for them.
- By default the tool only reads. It cannot change data in Scrigno.

## Install

You need [uv](https://docs.astral.sh/uv/). Get the code, then in its folder:

```sh
uv sync
```

## Settings

Copy `.env.example` to `~/.config/infinity-mcp/config.env` and write your Scrigno user
and password in it. Then protect the file:

```sh
mkdir -p ~/.config/infinity-mcp
cp .env.example ~/.config/infinity-mcp/config.env
chmod 600 ~/.config/infinity-mcp/config.env
```

If your login has more than one company, set `INFINITY_COMPANY` to the company code.

## Memory (your procedures)

The assistant reads your procedures from Markdown files in
`~/.local/state/infinity-mcp/memory`. The file `INDEX.md` lists them. Each procedure
tells the assistant which filters to use, as you set them in Scrigno. You can edit the
files, or ask the assistant to change them. The assistant saves them with the tool
`infinity_memory_save`, and keeps the old versions in the folder `memory/.history`.

## Teach the assistant a new procedure

Tell the assistant what you want to do in Scrigno, for example "Vorrei farti fare il
report degli arrivi". It asks you, like a new colleague: the menu path, what you set
on each screen, which values change each time, and how to check the result. Screenshots
help: press Win+Shift+S, select the area, then Ctrl+V in the chat. Cover guest names
first if you can.

The assistant saves the procedure and tries it with you. If the tool cannot do that
page yet, it saves the procedure anyway as "needs a new tool": the file tells the
developer what to build.

The skill `skills/infinity-apprendista` gives the assistant these steps. To add it to
Claude Desktop, make a ZIP of the folder and upload it in the Skills settings:

```powershell
Compress-Archive -Path skills\infinity-apprendista -DestinationPath infinity-apprendista.zip -Force
```

For Claude Code, copy the folder to `~/.claude/skills/`. Without the skill the assistant
still knows the short version, from the server instructions.

## Check the login

```sh
uv run infinity-mcp login
uv run infinity-mcp selftest
```

If Scrigno asks for a captcha, log in one time on the Scrigno website with the same
user, then try again.

## Connect the assistant

Add this to the MCP settings of your assistant (for example Claude Desktop):

```json
{
  "mcpServers": {
    "infinity": {
      "command": "uv",
      "args": ["--directory", "/path/to/infinity-mcp", "run", "infinity-mcp", "serve"]
    }
  }
}
```

### One server for several chats

`serve` starts one process for each chat. On a shared machine, run one HTTP server instead
and point every chat at it. All chats then share one process and one Scrigno session:

```sh
uv run --directory /path/to/infinity-mcp infinity-mcp serve --port 8801
claude mcp add --scope user --transport http infinity http://127.0.0.1:8801/mcp
```

The server listens on 127.0.0.1 only and has no login of its own: anyone who can run
programs on the machine can use it, and with it the Scrigno login.

## Windows

These steps worked on Windows 11 with Claude Desktop (Microsoft Store version). Use
PowerShell.

1. Install uv and Git (Git asks for administrator rights one time):

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   winget install --id Git.Git -e --source winget
   ```

   Close PowerShell and open it again.
2. Get the code and install it. uv also downloads the right Python.

   ```powershell
   git clone https://github.com/hotel-corallo-riccione/infinity-mcp.git
   cd infinity-mcp
   uv sync
   ```

3. Settings: make the folder, copy the example file, and write your Scrigno user and
   password in it with Notepad. On Windows only your Windows user account protects
   this file (there is no `chmod`).

   ```powershell
   New-Item -ItemType Directory -Force "$env:USERPROFILE\.config\infinity-mcp"
   Copy-Item .env.example "$env:USERPROFILE\.config\infinity-mcp\config.env"
   notepad "$env:USERPROFILE\.config\infinity-mcp\config.env"
   ```

4. Memory: put your procedure files in
   `%USERPROFILE%\.local\state\infinity-mcp\memory`.
5. Check the login (one time only: Scrigno lets one user be connected in one place):

   ```powershell
   $env:PYTHONUTF8 = "1"
   uv run infinity-mcp login
   ```

6. In Claude Desktop open Settings > Developer > Edit Config, and add the server. Write
   the full path of `uv.exe` (see `where.exe uv`) and of the code folder:

   ```json
   {
     "mcpServers": {
       "infinity": {
         "command": "C:\\Users\\<you>\\.local\\bin\\uv.exe",
         "args": ["--directory", "C:\\Users\\<you>\\infinity-mcp", "run", "infinity-mcp", "serve"],
         "env": { "PYTHONUTF8": "1" }
       }
     }
   }
   ```

   Edit Config makes the file if it is not there. The Microsoft Store version keeps it in
   `%LOCALAPPDATA%\Claude-Data\claude_<id>\claude_desktop_config.json`, not in
   `%APPDATA%\Claude`. Keep the other settings in the file and add `mcpServers` next to
   them.
7. Quit Claude Desktop fully (also the icon near the clock) and start it again.

If your Downloads folder is in OneDrive, set `INFINITY_EXPORT_DIR` in `config.env` to
the folder where you want the reports.

## License

GNU Affero General Public License 3.0 or later. See `LICENSE`.
