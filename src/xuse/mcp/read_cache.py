"""Short-lived memory of public X reads, shared by every MCP tool."""
import asyncio
import copy
import json
import math
import time
from collections import Counter, OrderedDict
from contextlib import asynccontextmanager

from .executor import ToolError

CACHEABLE_READS = frozenset({
    "get_profile", "get_profile_context", "get_profile_posts", "get_profile_connections",
    "get_tweet", "get_thread", "search_tweets", "search_profile", "get_home_feed", "get_bookmarks",
})
MISS = object()


class ReadCache:
    """Return an identical read from memory, and run concurrent twins once.

    A write or a session change starts a new epoch for its account, so a read
    that began earlier can never answer a later question.
    """

    def __init__(self, ttl_seconds=30, *, max_entries=256, clock=time.monotonic):
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, (int, float)) or not math.isfinite(ttl_seconds) or ttl_seconds < 0:
            raise ValueError("mcp.read_cache_seconds must be a finite nonnegative number.")
        self.ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._clock = clock
        self._entries = OrderedDict()
        self._epochs = Counter()
        self._flights = {}

    def key(self, account, generation, operation, args, kwargs):
        if not self.ttl_seconds or operation not in CACHEABLE_READS:
            return None
        return account, self._epochs[account], generation, operation, json.dumps([args, kwargs], sort_keys=True, default=str)

    def get(self, key):
        entry = self._entries.get(key)
        if entry is None:
            return MISS
        expires, value = entry
        if self._clock() >= expires:
            del self._entries[key]
            return MISS
        self._entries.move_to_end(key)
        return copy.deepcopy(value)

    def put(self, key, value):
        self._entries[key] = (self._clock() + self.ttl_seconds, copy.deepcopy(value))
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def invalidate(self, account):
        self._epochs[account] += 1

    @asynccontextmanager
    async def flight(self, key, timeout):
        """Hold the only slot for this read, waiting no longer than one tool call may take."""
        lock, waiting = self._flights.get(key, (asyncio.Lock(), 0))
        self._flights[key] = lock, waiting + 1
        try:
            try:
                await asyncio.wait_for(lock.acquire(), timeout)
            except asyncio.TimeoutError:
                raise ToolError("An identical read is still running. Try again shortly.", reason="tool_timeout") from None
            try:
                yield
            finally:
                lock.release()
        finally:
            lock, waiting = self._flights[key]
            if waiting == 1:
                del self._flights[key]
            else:
                self._flights[key] = lock, waiting - 1
