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
files, or ask the assistant to change them.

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

## License

GNU Affero General Public License 3.0 or later. See `LICENSE`.
