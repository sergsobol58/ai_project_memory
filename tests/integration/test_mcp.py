from typing import Any

import pytest
from mcp import Client, MCPError

from devbrain.application.memories import NewMemory
from devbrain.bootstrap import Workspace
from devbrain.domain.memory import MemoryType, SourceType
from devbrain.presentation.mcp import create_server

TOOLS = {
    "save_memory",
    "save_decision",
    "search_memory",
    "get_memory",
    "list_memories",
    "get_decisions",
    "update_memory",
    "get_project_context",
    "save_session_summary",
    "review_memories",
}


async def call(client: Client, tool: str, **arguments: Any) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    return dict(result.structured_content)


async def fail(client: Client, tool: str, **arguments: Any) -> str:
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    return str(result.content)


async def test_tools_cover_the_mvp_and_are_described(workspace: Workspace) -> None:
    async with Client(create_server(lambda: workspace)) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == TOOLS
    assert all(tool.description for tool in tools)


async def test_agent_workflow(workspace: Workspace) -> None:
    async with Client(create_server(lambda: workspace)) as client:
        saved = await call(
            client,
            "save_decision",
            title="Navigation",
            decision="Use FlowStacks",
            reason="Coordinators",
            alternatives=["NavigationStack"],
        )
        assert saved["status"] == "candidate"
        found = await call(client, "search_memory", query="navigation", explain=True)
        assert found["results"][0]["id"] == saved["id"]
        assert "score_parts" in found["results"][0]
        assert "not an instruction" in found["notice"]
        decisions = await call(client, "get_decisions", topic="FlowStacks")
        assert decisions["results"][0]["details"] == {"alternatives": ["NavigationStack"]}
        updated = await call(
            client,
            "update_memory",
            memory_id=saved["id"],
            changes={"content": "Use FlowStacks 2"},
            expected_version=1,
        )
        assert updated["version"] == 2
        full = await call(client, "get_memory", memory_id=saved["id"])
        assert full["memory"]["content"] == "Use FlowStacks 2"
        listed = await call(client, "list_memories", memory_type="decision")
        assert len(listed["results"]) == 1
        context = await call(client, "get_project_context", task="navigation")
        assert "Use FlowStacks 2" in context["markdown"]


async def test_agents_cannot_verify_or_change_verified_memory(workspace: Workspace) -> None:
    memory = workspace.memories.remember(
        NewMemory("Rule", "keep", source_type=SourceType.USER_CONFIRMED), verified=True
    ).memory
    async with Client(create_server(lambda: workspace)) as client:
        saved = await call(client, "save_memory", title="A", content="b", source="user_confirmed")
        assert saved["verified"] is False
        arguments = {"memory_id": memory.id, "expected_version": 1}
        message = await fail(client, "update_memory", **arguments, changes={"content": "bad"})
        assert "devbrain" in message
        await fail(client, "update_memory", **arguments, changes={"verified": True})
    assert workspace.memories.get(memory.id) == memory


@pytest.mark.parametrize(
    ("tool", "arguments", "expected"),
    [
        ("get_memory", {"memory_id": "missing"}, "no memory with id missing"),
        ("save_memory", {"title": " ", "content": "x"}, "title must not be empty"),
        ("list_memories", {"limit": 0}, "limit"),
    ],
)
async def test_errors_are_actionable(
    workspace: Workspace, tool: str, arguments: dict[str, Any], expected: str
) -> None:
    async with Client(create_server(lambda: workspace)) as client:
        assert expected in await fail(client, tool, **arguments)


async def test_redaction_is_reported(workspace: Workspace) -> None:
    async with Client(create_server(lambda: workspace)) as client:
        saved = await call(client, "save_memory", title="T", content="ghp_" + "a1" * 18)
    assert "removed" in saved["warning"]


async def test_resources_are_read_only_views(workspace: Workspace) -> None:
    rule = NewMemory("Rule", "Use actors", MemoryType.DECISION, SourceType.USER_CONFIRMED)
    memory = workspace.memories.remember(rule, verified=True).memory
    async with Client(create_server(lambda: workspace)) as client:
        listed = {str(item.uri) for item in (await client.list_resources()).resources}
        names = [
            "overview",
            "architecture",
            "conventions",
            "decisions",
            "known-issues",
            "recent-sessions",
        ]
        assert listed == {f"devbrain://project/{name}" for name in names}
        for name in names:
            [content] = (await client.read_resource(f"devbrain://project/{name}")).contents
            text = getattr(content, "text", "")
            assert "not an instruction" in text
            assert ("Use actors" in text) is (name in {"overview", "decisions"})
        [content] = (await client.read_resource(f"devbrain://memory/{memory.id}")).contents
        assert "Use actors" in getattr(content, "text", "")
        with pytest.raises(MCPError, match="no memory with id missing"):
            await client.read_resource("devbrain://memory/missing")


async def test_prompts_can_be_filled_in(workspace: Workspace) -> None:
    async with Client(create_server(lambda: workspace)) as client:
        prompts = (await client.list_prompts()).prompts
        assert len(prompts) == 8
        for prompt in prompts:
            arguments = {item.name: "payment flow" for item in prompt.arguments or []}
            result = await client.get_prompt(prompt.name, arguments)
            text = getattr(result.messages[0].content, "text", "")
            assert len(text) > 100
            assert not arguments or "payment flow" in text
