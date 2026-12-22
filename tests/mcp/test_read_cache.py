"""Identical public reads reach X once; writes and session changes start over."""
import asyncio

import pytest

from test_playwright_integration import async_server  # noqa: F401
from xuse.browser.errors import SessionError
from xuse.mcp.browser_bridge import browser_call
from xuse.mcp.executor import ToolError
from xuse.mcp.read_cache import MISS, ReadCache
from xuse.mcp.safety import PolicyError

pytestmark = pytest.mark.asyncio


@pytest.fixture
def ctx(async_server):
    ctx = async_server.xuse_ctx
    ctx.now = [1000.0]
    ctx.read_cache = ReadCache(30, clock=lambda: ctx.now[0])
    ctx.safety_store.read_interval = 0
    ctx.safety_store.write_interval = 0
    ctx.reads = []

    async def read(*args, **kwargs):
        ctx.reads.append(args)
        await asyncio.sleep(0)
        return [{"n": len(ctx.reads)}]

    for name in ("get_tweet", "get_profile_posts", "get_inbox"):
        setattr(ctx.session_pool.browser, name, read)
    return ctx


async def test_repeat_within_the_window_is_served_without_x_or_budget(ctx):
    first = await browser_call(ctx, "acc1", "get_tweet", "u")
    second = await browser_call(ctx, "acc1", "get_tweet", "u")
    assert first == second == [{"n": 1}] and len(ctx.reads) == 1
    assert ctx.safety_store.status("acc1")["daily_used"]["read"] == 1
    ctx.now[0] += 30
    assert await browser_call(ctx, "acc1", "get_tweet", "u") == [{"n": 2}]


async def test_concurrent_twins_share_one_read(ctx):
    results = await asyncio.gather(*(browser_call(ctx, "acc1", "get_tweet", "u") for _ in range(8)))
    assert results == [[{"n": 1}]] * 8 and len(ctx.reads) == 1
    assert not ctx.read_cache._flights


async def test_a_waiting_twin_retries_after_the_first_read_fails(ctx):
    async def fail_once(*args):
        ctx.reads.append(args)
        await asyncio.sleep(0)
        if len(ctx.reads) == 1:
            raise RuntimeError("first")
        return ["ok"]

    ctx.session_pool.browser.get_tweet = fail_once
    results = await asyncio.gather(*(browser_call(ctx, "acc1", "get_tweet", "u") for _ in range(2)), return_exceptions=True)
    assert isinstance(results[0], RuntimeError) and results[1] == ["ok"]


async def test_different_arguments_and_private_reads_are_not_shared(ctx):
    await browser_call(ctx, "acc1", "get_profile_posts", "u", "posts", 5)
    await browser_call(ctx, "acc1", "get_profile_posts", "u", "posts", 6)
    await browser_call(ctx, "acc1", "get_inbox", 5)
    await browser_call(ctx, "acc1", "get_inbox", 5)
    assert len(ctx.reads) == 4


async def test_callers_cannot_change_a_remembered_result(ctx):
    (await browser_call(ctx, "acc1", "get_tweet", "u"))[0]["n"] = "changed"
    (await browser_call(ctx, "acc1", "get_tweet", "u"))[0]["n"] = "changed"
    assert await browser_call(ctx, "acc1", "get_tweet", "u") == [{"n": 1}]


@pytest.mark.parametrize("outcome", ["succeeds", "fails"])
async def test_a_write_forgets_the_accounts_reads(ctx, outcome):
    async def like(url):
        if outcome == "fails":
            raise RuntimeError("unknown")
        return {"success": True}

    ctx.session_pool.browser.like = like
    await browser_call(ctx, "acc1", "get_tweet", "u")
    await asyncio.gather(browser_call(ctx, "acc1", "like", "u", kind="like"), return_exceptions=True)
    assert await browser_call(ctx, "acc1", "get_tweet", "u") == [{"n": 2}]


async def test_a_session_change_forgets_the_accounts_reads(ctx):
    generation = [0]
    ctx.session_pool.generation = lambda account: generation[0]
    await browser_call(ctx, "acc1", "get_tweet", "u")
    generation[0] += 1
    assert await browser_call(ctx, "acc1", "get_tweet", "u") == [{"n": 2}]


@pytest.mark.parametrize("change", ["removed", "disabled", "replaced"])
async def test_a_waiting_twin_never_outlives_an_account_change(ctx, change):
    release, generation, original = asyncio.Event(), [0], ctx.session_pool.find_account_dict

    async def read(url):
        ctx.reads.append(url)
        if len(ctx.reads) == 1:
            await release.wait()
        return [f"private-{len(ctx.reads)}"]

    def find(account):
        if release.is_set() and change == "removed":
            raise SessionError("unknown_account")
        return {**original(account), **({"is_active": False} if release.is_set() and change == "disabled" else {})}

    ctx.session_pool.browser.get_bookmarks = read
    ctx.session_pool.find_account_dict = find
    ctx.session_pool.generation = lambda account: generation[0]
    twins = [asyncio.create_task(browser_call(ctx, "acc1", "get_bookmarks", 5)) for _ in range(2)]
    while not ctx.reads or not ctx.read_cache._flights:
        await asyncio.sleep(0.01)
    generation[0] += 1
    release.set()
    _, twin = await asyncio.gather(*twins, return_exceptions=True)
    assert twin == ["private-2"] if change == "replaced" else isinstance(twin, (SessionError, ToolError))


async def test_waiting_for_a_twin_respects_the_tool_timeout(ctx):
    ctx.config_loader.settings.setdefault("mcp", {})["tool_timeout_seconds"] = 0.2

    async def stuck(url):
        ctx.reads.append(url)
        await asyncio.sleep(60)

    ctx.session_pool.browser.get_tweet = stuck
    started = asyncio.get_running_loop().time()
    results = await asyncio.gather(*(browser_call(ctx, "acc1", "get_tweet", "u") for _ in range(4)), return_exceptions=True)
    assert [getattr(result, "reason", None) for result in results] == ["tool_timeout"] * 4
    assert asyncio.get_running_loop().time() - started < 2 and not ctx.read_cache._flights


async def test_a_paused_account_gets_no_remembered_reads(ctx):
    await browser_call(ctx, "acc1", "get_tweet", "u")
    ctx.safety_store.pause("acc1", "challenge")
    with pytest.raises(PolicyError):
        await browser_call(ctx, "acc1", "get_tweet", "u")


async def test_the_oldest_entries_leave_first_and_zero_disables():
    cache = ReadCache(30, max_entries=2)
    keys = [cache.key("a", 0, "get_tweet", (n,), {}) for n in range(3)]
    for key in keys:
        cache.put(key, key[-1])
    assert cache.get(keys[0]) is MISS and cache.get(keys[2]) == "[[2], {}]"
    assert ReadCache(0).key("a", 0, "get_tweet", (), {}) is None
    with pytest.raises(ValueError):
        ReadCache(float("nan"))


async def test_the_server_remembers_reads_by_default(async_server):
    assert async_server.xuse_ctx.read_cache.ttl_seconds == 30
