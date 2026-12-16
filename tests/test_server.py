import pytest
from mcp import Client

from infinity_mcp.server import create_server

from .conftest import FakeScrigno

pytestmark = pytest.mark.anyio


@pytest.fixture
def fake() -> FakeScrigno:
    return FakeScrigno()


@pytest.fixture
async def mcp_client(make_client, fake):
    server = create_server(lambda: make_client(fake))
    async with Client(server, raise_exceptions=True) as client:
        yield client


async def test_tools_are_listed(mcp_client):
    result = await mcp_client.list_tools()
    tools = {tool.name: tool for tool in result.tools}
    assert set(tools) == {
        "infinity_status",
        "infinity_login",
        "infinity_memory",
        "infinity_memory_save",
        "infinity_dashboard_report",
    }
    for name in ("infinity_status", "infinity_memory", "infinity_dashboard_report"):
        assert tools[name].annotations.read_only_hint is True, name
    save = tools["infinity_memory_save"].annotations
    assert (save.read_only_hint, save.open_world_hint) == (False, False)


async def test_memory(mcp_client, settings):
    folder = settings.memory_path
    folder.mkdir(parents=True)
    (folder / "INDEX.md").write_text("# Index\n")
    (folder / "sample.md").write_text("steps\n")
    index = (await mcp_client.call_tool("infinity_memory", {})).structured_content
    assert (index["file"], index["text"], index["files"]) == (
        "INDEX.md",
        "# Index\n",
        ["INDEX.md", "sample.md"],
    )
    one = (await mcp_client.call_tool("infinity_memory", {"file": "sample"})).structured_content
    assert one["text"] == "steps\n"
    missing = (
        await mcp_client.call_tool("infinity_memory", {"file": "other.md"})
    ).structured_content
    assert missing["exists"] is False


async def test_memory_refuses_paths(make_client, fake):
    server = create_server(lambda: make_client(fake))
    async with Client(server) as client:
        result = await client.call_tool("infinity_memory", {"file": "../secret.md"})
    assert result.is_error


async def test_memory_save_new_then_change(mcp_client, settings, fake):
    folder = settings.memory_path
    new = (
        await mcp_client.call_tool(
            "infinity_memory_save", {"file": "arrivi", "text": "# Arrivi\nstep 1"}
        )
    ).structured_content
    assert new["created"] is True
    assert new["previous_copy"] is None
    assert new["files"] == ["arrivi.md"]
    assert (folder / "arrivi.md").read_text("utf-8") == "# Arrivi\nstep 1\n"

    changed = (
        await mcp_client.call_tool(
            "infinity_memory_save", {"file": "arrivi.md", "text": "# Arrivi\nstep 2\n"}
        )
    ).structured_content
    assert changed["created"] is False
    assert (folder / "arrivi.md").read_text("utf-8") == "# Arrivi\nstep 2\n"
    history = list((folder / ".history").glob("arrivi.*.md"))
    assert [path.read_text("utf-8") for path in history] == ["# Arrivi\nstep 1\n"]
    assert changed["previous_copy"] == str(history[0])
    assert changed["files"] == ["arrivi.md"]  # The history is not a memory file.

    same = (
        await mcp_client.call_tool(
            "infinity_memory_save", {"file": "arrivi.md", "text": "# Arrivi\nstep 2\n"}
        )
    ).structured_content
    assert same["previous_copy"] is None
    assert len(list((folder / ".history").iterdir())) == 1
    assert fake.requests == []  # Scrigno is not touched.


@pytest.mark.parametrize(
    ("file", "text"),
    [
        ("../secret.md", "x"),
        ("sub/file.md", "x"),
        (".history.md", "x"),
        ("empty.md", "  \n"),
    ],
)
async def test_memory_save_refuses(make_client, fake, settings, file, text):
    server = create_server(lambda: make_client(fake))
    async with Client(server) as client:
        result = await client.call_tool("infinity_memory_save", {"file": file, "text": text})
    assert result.is_error
    assert not settings.memory_path.exists()


async def test_status_then_login(mcp_client, fake):
    status = await mcp_client.call_tool("infinity_status", {})
    assert status.structured_content["logged_in"] is False
    assert fake.requests == []  # Status never logs in.

    login = await mcp_client.call_tool("infinity_login", {})
    assert login.structured_content["status"] == "logged_in"
    status = await mcp_client.call_tool("infinity_status", {})
    assert status.structured_content["logged_in"] is True
    assert status.structured_content["company"] == "001"


async def test_login_error_is_a_tool_error(make_client):
    fake = FakeScrigno(already_logged_in=True)
    server = create_server(lambda: make_client(fake))
    async with Client(server) as client:
        result = await client.call_tool("infinity_login", {})
    assert result.is_error
    assert "never forces" in result.content[0].text
