"""The Scrigno menu: application areas and their menu files.

The home page runs the query `rows:gsfr_fget_apparea` (one row per area, with the menu
file in AAMENU). The menu of an area comes from `servlet/SPXMLMenuProvider` as XML.
See docs/API.md.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .client import ScrignoClient

HOME_PAGE = "/jsp/home.jsp"
AREA_QUERY = "rows:gsfr_fget_apparea"
MENU_SERVLET = "/servlet/SPXMLMenuProvider"


@dataclass(frozen=True)
class Area:
    code: str
    title: str
    menu_file: str


@dataclass(frozen=True)
class MenuItem:
    path: tuple[str, ...]  # Captions from the area down to this item.
    link: str
    type: str
    uid: str


async def areas(client: ScrignoClient) -> list[Area]:
    result = await client.query(AREA_QUERY, page=HOME_PAGE, rows=200)
    return [
        Area(
            code=str(row.get("AACODICE") or "").strip(),
            title=str(row.get("AATITLE") or "").strip(),
            menu_file=str(row.get("AAMENU") or "").strip(),
        )
        for row in result.rows
    ]


async def menu_xml(client: ScrignoClient, menu_file: str, depth: int = 10) -> str:
    response = await client.get(
        MENU_SERVLET,
        params={"file": menu_file, "add_login": "no", "depth": str(depth), "start_uid": ""},
    )
    return response.text


def parse_menu(xml_text: str, root: tuple[str, ...] = ()) -> list[MenuItem]:
    """Every menu item with a link, in menu order."""
    tree = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    items: list[MenuItem] = []

    def walk(node: ET.Element, path: tuple[str, ...]) -> None:
        for child in node.findall("MenuItem"):
            caption = (child.findtext("caption") or "").strip()
            here = (*path, caption)
            link = (child.findtext("link") or "").strip()
            if link:
                items.append(
                    MenuItem(
                        path=here,
                        link=link,
                        type=(child.findtext("type") or "").strip(),
                        uid=(child.findtext("uid") or "").strip(),
                    )
                )
            walk(child, here)

    walk(tree, root)
    return items


async def full_menu(client: ScrignoClient) -> list[MenuItem]:
    """The menu items of all areas."""
    items: list[MenuItem] = []
    for area in await areas(client):
        if area.menu_file:
            items += parse_menu(await menu_xml(client, area.menu_file), (area.title,))
    return items
