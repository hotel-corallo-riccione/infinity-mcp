# Project rules

- Start with `docs/private/HANDOFF.md`.
- Infinity Scrigno has no public API that we know of. Every endpoint we use goes in
  `docs/API.md`, with its fields.
- Real Scrigno data stays in `capture/` (git ignores it). Never put real data in tests,
  fixtures, docs or commits. Make fixtures from captures with fake names and numbers.
- Guest data is personal data (GDPR). Tools return totals by default. Tools return guest
  names, contacts or documents only when the user asks for them.
- Every request that can change Scrigno data uses `write=True`. Write tools also need
  `confirm=True`.
- Do not send many login requests. Too many can show a captcha. Reuse the session.
- Never use "force login" (`chkForceLogin`). It disconnects other users with the same login.
- `discover` and manual tests on the real app: GET only, unless the user asks.
- Private notes (handoffs, notes with real data) go in `docs/private/`. Git ignores it.
- Use `../goprofit-mcp` as the reference for structure, style and patterns.
