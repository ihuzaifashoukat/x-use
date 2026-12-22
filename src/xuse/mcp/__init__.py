"""x-use MCP server package.

MCPServer-based (MCP Python SDK v2.x) stdio server exposing typed tools with
draft mode (default on) and a lazy, warm per-account browser pool.

- ``server.py``      — MCPServer app, server factory, stdio entry point
- ``tools.py``       — tool helpers, read-only tools, approve_draft, registrar
- ``write_tools.py`` — post_tweet, generate_and_post, reply_to_tweet, run_cycle
- ``engage.py``      — engage tool (analyzer-gated like/retweet)
- ``executor.py``    — shared context, pacing, dedup, metrics, error contract
- ``actions.py``     — browser/LLM executors used by direct mode and approvals
- ``drafts.py``      — draft store (brand-safety gate)
- ``sessions.py``    — lazy per-account browser session pool
"""

__all__ = ["create_server", "main", "shutdown"]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    if name == "main":
        from .stdio import enforce_stdio_stdout_hygiene
        enforce_stdio_stdout_hygiene()
    from . import server
    return getattr(server, name)
