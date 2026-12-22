"""Every tool declares its blast radius, and the declaration matches reality.

x-use's read-only vs write boundary used to live only in prose inside tool
descriptions. Nothing could enforce it, and MCP directories that read
annotations as the authoritative capability declaration saw tools with no
stated behaviour at all.

These tests pin the boundary. The lists below are the contract: moving a tool
between them is a deliberate act that has to be written down here, which is
exactly the point. A new tool with no annotation fails the first test.

All tests run against injected fakes, no browser and no network.
"""
import pytest

from helpers import (  # noqa: F401
    accounts,
    browser_factory,
    config_loader,
    draft_store,
    drafts_path,
    make_account,
    mcp_server,
    mcp_settings,
    queue_store,
    session_pool,
)

READ_ONLY = {
    "get_bookmarks", "get_conversation_controls",
    "get_runtime_info", "preview_campaign_message",
    "get_thread", "get_thread_run",
    "list_accounts", "get_account", "get_account_health", "get_metrics", "get_account_analytics",
    "list_drafts", "get_draft", "list_queue", "list_proxies", "get_run_status",
    "search_tweets", "search_profile", "get_tweet", "prepare_reply", "test_proxy",
    "get_inbox", "get_conversation", "search_conversations", "get_profile",
    "get_profile_context", "get_profile_posts", "get_profile_connections",
    "get_home_feed", "get_notifications", "get_session_status", "get_account_safety",
    "list_leads", "get_lead", "get_campaign", "list_campaigns", "get_campaign_summary",
}

OPEN_WORLD = {
    "get_bookmarks", "get_conversation_controls",
    "get_account_analytics",
    "get_thread", "continue_thread",
    "search_tweets", "search_profile", "get_tweet", "prepare_reply", "test_proxy",
    "approve_draft", "post_tweet", "generate_and_post", "reply_to_tweet",
    "engage", "process_queue", "run_cycle",
    "research_and_stage", "draft_post_variations",
    "get_inbox", "get_conversation", "search_conversations", "get_profile",
    "get_profile_context", "get_profile_posts", "get_profile_connections", "prepare_outreach",
    "get_home_feed", "get_notifications", "resume_account_actions", "unlock_inbox",
}

DESTRUCTIVE = {"remove_account", "remove_proxy", "approve_draft"}

PUBLISH_GATES = {"approve_draft", "process_queue", "continue_thread"}


async def _annotations(server):
    return {t.name: t.annotations for t in await server.list_tools()}


@pytest.mark.asyncio
async def test_every_tool_declares_annotations(mcp_server):
    """A tool with no annotations is invisible to hosts and to directory scanners."""
    missing = [name for name, a in (await _annotations(mcp_server)).items() if a is None]
    assert not missing, f"tools with no annotations: {sorted(missing)}"


@pytest.mark.asyncio
async def test_read_only_set_is_exactly_as_declared(mcp_server):
    ann = await _annotations(mcp_server)
    actual = {name for name, a in ann.items() if a.read_only_hint}
    assert actual == READ_ONLY, (
        f"unexpected read-only: {sorted(actual - READ_ONLY)}; "
        f"no longer read-only: {sorted(READ_ONLY - actual)}"
    )


@pytest.mark.asyncio
async def test_open_world_set_is_exactly_as_declared(mcp_server):
    ann = await _annotations(mcp_server)
    actual = {name for name, a in ann.items() if a.open_world_hint}
    assert actual == OPEN_WORLD, (
        f"newly reaches the network: {sorted(actual - OPEN_WORLD)}; "
        f"no longer reaches it: {sorted(OPEN_WORLD - actual)}"
    )


@pytest.mark.asyncio
async def test_config_removal_and_destructive_approval_are_declared(mcp_server):
    """Approval can delete posts/conversations, while preparing drafts is local."""
    ann = await _annotations(mcp_server)
    actual = {name for name, a in ann.items() if a.destructive_hint}
    assert actual == DESTRUCTIVE


@pytest.mark.asyncio
async def test_read_only_tools_claim_no_write_behaviour(mcp_server):
    """destructiveHint and idempotentHint are meaningless when readOnlyHint is set."""
    for name, a in (await _annotations(mcp_server)).items():
        if a.read_only_hint:
            assert not a.destructive_hint, f"{name} is read-only but flagged destructive"


@pytest.mark.asyncio
async def test_the_publish_gates_are_not_read_only_and_reach_x(mcp_server):
    """The whole draft/queue design rests on these two being the only way out."""
    ann = await _annotations(mcp_server)
    for name in PUBLISH_GATES:
        assert ann[name] is not None, f"{name} lost its annotations"
        assert not ann[name].read_only_hint, f"{name} must not be advertised as read-only"
        assert ann[name].open_world_hint, f"{name} publishes to X and must say so"


@pytest.mark.asyncio
async def test_descriptions_stay_ascii(mcp_server):
    """Descriptions ship in tools/list and get rendered by MCP directories.

    Em dashes were reaching those pages and mojibaking in consumers that assume
    latin-1, so the house no-em-dash rule is pinned where it is actually shipped.
    """
    offenders = {}
    for tool in await mcp_server.list_tools():
        bad = sorted({c for c in (tool.description or "") if ord(c) > 127})
        if bad:
            offenders[tool.name] = bad
    assert not offenders, f"non-ASCII in tool descriptions: {offenders}"
