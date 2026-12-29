"""The serve command picks stdio or HTTP on localhost."""

from __future__ import annotations

import pytest

from infinity_mcp import cli, server

HTTP = {"transport": "streamable-http", "host": "127.0.0.1", "port": 8801}


@pytest.mark.parametrize(
    ("argv", "expected"), [(["serve"], {}), (["serve", "--port", "8801"], HTTP)]
)
def test_serve_transport(monkeypatch, argv, expected):
    calls = []
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: calls.append(kwargs))
    cli.main(argv)
    assert calls == [expected]
