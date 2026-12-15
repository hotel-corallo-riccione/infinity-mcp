"""Session state that stays between runs: cookies and the page session key.

The file holds session cookies, so it is written with mode 600.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError


class StoredCookie(BaseModel):
    name: str
    value: str
    domain: str
    path: str = "/"
    expires: int | None = None
    secure: bool = False


class SessionState(BaseModel):
    # Time of the last save. Other processes (CLI, server) use it to see changes.
    updated_at: float = 0.0
    username: str | None = None
    company: str | None = None
    cookies: list[StoredCookie] = Field(default_factory=list)
    # Session key of the m_cExtra meta tag (see sitepainter.extra_id). It signs queries.
    extra: str | None = None
    home_url: str | None = None
    logged_in_at: float | None = None


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> SessionState:
        try:
            return SessionState.model_validate_json(self.path.read_text("utf-8"))
        except FileNotFoundError:
            return SessionState()
        except (ValidationError, json.JSONDecodeError, OSError):
            # A broken file is not worth a crash: start from a clean state.
            return SessionState()

    def save(self, state: SessionState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".session-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(state.model_dump_json(indent=2))
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


def append_audit(path: Path, entry: dict[str, Any]) -> None:
    """Add one line to the audit log of writes. Never write passwords or cookies here."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **entry}, ensure_ascii=False)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
