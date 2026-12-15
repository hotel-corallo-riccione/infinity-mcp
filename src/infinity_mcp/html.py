"""Small HTML helpers for the Scrigno web pages."""

from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

SKIP_INPUT_TYPES = {"submit", "button", "image", "reset", "file"}
_LINKS = re.compile(r"""(?:href|src|action)\s*=\s*["']([^"'#]+)["']""", re.IGNORECASE)


@dataclass(frozen=True)
class FormInput:
    form_id: str | None
    element_id: str | None
    name: str | None
    type: str
    value: str


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def form_inputs(html: str) -> list[FormInput]:
    """Return every <input> in the page, with the id of its form."""
    result: list[FormInput] = []
    for tag in soup(html).find_all("input"):
        form = tag.find_parent("form")
        result.append(
            FormInput(
                form_id=form.get("id") if form else None,
                element_id=tag.get("id"),
                name=tag.get("name"),
                type=(tag.get("type") or "text").lower(),
                value=tag.get("value") or "",
            )
        )
    return result


def select_names(html: str, form_id: str) -> list[str]:
    """Names of the <select> fields of one form."""
    form = soup(html).find("form", id=form_id)
    if form is None:
        return []
    return [tag["name"] for tag in form.find_all("select") if tag.get("name")]


def title(html: str) -> str:
    tag = soup(html).find("title")
    return " ".join(tag.get_text().split()) if tag else ""


def links(html: str) -> set[str]:
    """Values of href, src and action attributes."""
    return {match.group(1).strip() for match in _LINKS.finditer(html)}


def text(html_fragment: str) -> str:
    """Convert an HTML message to plain text."""
    return " ".join(soup(html_fragment).get_text(" ").split())
