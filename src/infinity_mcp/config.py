"""Settings, read from environment variables and .env files."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _xdg_dir(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable)
    return Path(value) if value else Path.home() / fallback


def _download_dir() -> Path:
    """The user's download folder (XDG_DOWNLOAD_DIR in user-dirs.dirs), else ~/Downloads."""
    config = _xdg_dir("XDG_CONFIG_HOME", ".config") / "user-dirs.dirs"
    try:
        for line in config.read_text("utf-8").splitlines():
            if line.startswith("XDG_DOWNLOAD_DIR="):
                value = line.split("=", 1)[1].strip().strip('"')
                return Path(value.replace("$HOME", str(Path.home())))
    except OSError:
        pass
    return Path.home() / "Downloads"


CONFIG_DIR = _xdg_dir("XDG_CONFIG_HOME", ".config") / "infinity-mcp"
STATE_DIR = _xdg_dir("XDG_STATE_HOME", ".local/state") / "infinity-mcp"

# A common desktop browser. The web app is made for browsers.
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


class Settings(BaseSettings):
    """All settings use the INFINITY_ prefix, for example INFINITY_USERNAME.

    Priority (high to low): environment, ./.env, ~/.config/infinity-mcp/config.env.
    """

    model_config = SettingsConfigDict(
        env_prefix="INFINITY_",
        env_file=(CONFIG_DIR / "config.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    username: str | None = None
    password: SecretStr | None = None
    # Up to the application folder (scrigno430 is probably the version).
    base_url: str = "https://iscrigno.gpdatiweb.com/scrigno430"
    # Company code (azienda, g_codazi). Empty: the first company of the login list.
    company: str | None = None
    state_dir: Path = STATE_DIR
    allow_write: bool = False
    # The user's memory: Markdown notes and procedures (INDEX.md first).
    # Default: <state_dir>/memory. It can hold real hotel data: keep it out of git.
    memory_dir: Path | None = None
    # Folder for the reports that tools save (Excel files). Default: the download folder.
    export_dir: Path | None = None
    timeout: float = 30.0
    user_agent: str = DEFAULT_USER_AGENT
    # Requests sent to Scrigno at the same time.
    max_concurrency: int = 2

    @field_validator("base_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("state_dir", "memory_dir", "export_dir")
    @classmethod
    def _expand_user(cls, value: Path | None) -> Path | None:
        return value.expanduser() if value else None

    @property
    def memory_path(self) -> Path:
        return self.memory_dir or self.state_dir / "memory"

    @property
    def export_path(self) -> Path:
        return self.export_dir or _download_dir() / "infinity-mcp"

    @field_validator("company", "username")
    @classmethod
    def _empty_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None

    @property
    def audit_path(self) -> Path:
        """JSON lines: one entry for each write sent to Scrigno."""
        return self.state_dir / "audit.jsonl"
