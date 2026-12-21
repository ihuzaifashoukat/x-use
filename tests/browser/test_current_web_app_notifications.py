"""Notifications on the current X web app, which has no data-testid hooks.

The fixtures copy the structure that the current app renders: a tablist and a
list of article rows in main, a type icon on each event row, copy such as
"followed you" in a bare span, a date such as "Dec 5" in a bare span, and no
time element. Post rows use the feed card markup. All identities are fictional.
"""
import html

import pytest

from xuse.browser.errors import BrowserActionError
from xuse.browser.page import XBrowser
from test_current_web_app_dom import SOON, card, embedded, page, snowflake
from test_messaging_dom import app, native_browser  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")


def tabs(view="all", *, selected=True):
    def tab(name, href):
        on = selected and view == name.lower()
        return (f'<a role="tab" href="{href}" tabindex="{0 if on else -1}" aria-selected="{str(on).lower()}"'
                f'{" aria-current=page" if on else ""}><span><span aria-hidden="true">{name}</span></span></a>')
    return ('<div role="tablist">' + tab("All", "/notifications")
            + tab("Mentions", "/notifications/mentions") + '</div>')


def actor(handle, name=None, *, verified=False):
    badge = '<span role="button" aria-label="Verified account"><svg></svg></span>' if verified else ""
    return (f'<a href="/{handle}"><div><img alt="@{handle}" src="https://x.com/{handle}.jpg"></div></a>',
            f'<a href="/{handle}"><span>{name or handle.title()}</span>{badge}</a>')


def event(icon, handles, copy, *, when="Dec 5", preview=None, extra=""):
    """An event row: an icon, the avatars, the names with the action copy, and a date."""
    pairs = [actor(handle) for handle in handles]
    avatars = "".join(avatar for avatar, _ in pairs)
    names = " ".join(name for _, name in pairs)
    body = (f'<div>{avatars}</div><span>{names} <span>{copy}</span>' if handles else f'<span><span>{copy}</span>')
    text = f'<div dir="auto" lang="en"><span>{html.escape(preview)}</span></div>' if preview else ""
    return ('<li data-index="0"><div role="link" tabindex="0"><article class="flex flex-col gap-1">'
            f'<div class="flex gap-2"><svg data-icon="{icon}"></svg><div>{body}'
            f'<span aria-hidden="true">·</span><span>{when}</span></span>{text}{extra}</div></div></article></div></li>')


def notifications(app, path, rows, *, view="all", header=tabs):
    page(app, path, '<main>' + header(view) + '<ul>' + "".join(rows) + '</ul></main>'
         '<aside><article class="flex flex-col gap-1"><span>Who to follow</span></article></aside>')
    app.adapter = XBrowser(app.page)
    app.adapter.notifications_timeout_ms = 350


async def test_all_view_reads_event_rows_and_post_rows(app):
    post_id = snowflake(SOON)
    notifications(app, "/notifications", [
        event("icon-person-fill", ["alice", "bob"], "followed you"),
        event("icon-heart-fill", ["carol"], "liked your post", preview="A synthetic post that carol liked"),
        event("icon-heart-fill", ["dave"], "liked your reply", when="Dec 1", preview="A synthetic reply"),
        card("erin", post_id, "A synthetic reply that mentions you", ago="3h", name="Erin Example"),
        event("icon-flag-fill", [], "A synthetic system notice with no actor", when="Dec 6"),
    ])
    result = await app.adapter.get_notifications()
    assert result["view"] == "all" and result["view_verified"] and result["count"] == 5
    kinds = [(row["row_kind"], row["type"]) for row in result["notifications"]]
    assert kinds == [("notification", "follow"), ("notification", "like"), ("notification", "like"),
                     ("post", "unknown"), ("notification", "unknown")]
    follow, like, _, post, notice = result["notifications"]
    assert [a["handle"] for a in follow["actors"]] == ["alice", "bob"]
    assert [a["name"] for a in follow["actors"]] == ["Alice", "Bob"]
    assert follow["type_evidence"]["text"] == "followed you" and follow["timestamp_text"] == "Dec 5"
    assert follow["created_at"] is None and follow["created_at_source"] == "not_exposed"
    assert like["related_posts"][0]["text"] == "A synthetic post that carol liked"
    assert like["related_posts"][0]["post_id"] is None and like["post_context_partial"]
    assert post["related_posts"][0]["post_id"] == post_id
    assert post["related_posts"][0]["text"] == "A synthetic reply that mentions you"
    assert post["created_at"] == "2026-10-09T00:00:00Z" and post["created_at_source"] == "post_id_snowflake"
    assert [a["handle"] for a in post["actors"]] == ["erin"] and post["actors"][0]["name"] == "Erin Example"
    assert notice["actors"] == [] and notice["type"] == "unknown"
    assert all(row["unread"] is None and row["notification_id"] is None for row in result["notifications"])


async def test_mentions_view_reads_post_rows(app):
    first, second = snowflake(SOON), str(int(snowflake(SOON)) + (1000 << 22))
    notifications(app, "/notifications/mentions",
                  [card("erin", first, "First synthetic mention"), card("frank", second, "Second synthetic mention")],
                  view="mentions")
    result = await app.adapter.get_notifications(view="mentions")
    assert result["view"] == "mentions" and result["count"] == 2
    assert [row["related_posts"][0]["post_id"] for row in result["notifications"]] == [first, second]


async def test_embedded_post_and_promoted_row_are_not_rows(app):
    post_id = snowflake(SOON)
    quoted = embedded("grace", str(int(post_id) + 1), "A synthetic quoted post")
    promoted = card("heidi", str(int(post_id) + 2), "A synthetic advertisement").replace(
        '<article role="none">', '<article role="none"><span id="p-promoted">Ad</span>')
    notifications(app, "/notifications", [
        card("erin", post_id, "A synthetic reply with a quote", after=quoted), promoted])
    result = await app.adapter.get_notifications()
    assert result["count"] == 1
    row = result["notifications"][0]
    assert [a["handle"] for a in row["actors"]] == ["erin"]
    assert row["related_posts"][0]["text"] == "A synthetic reply with a quote"
    assert "quoted" not in row["related_posts"][0]["text"]


async def test_aside_is_not_a_notification(app):
    notifications(app, "/notifications", [event("icon-person-fill", ["alice"], "followed you")])
    result = await app.adapter.get_notifications()
    assert result["count"] == 1 and "Who to follow" not in result["notifications"][0]["text"]


async def test_an_unselected_tab_fails_closed(app):
    notifications(app, "/notifications", [event("icon-person-fill", ["alice"], "followed you")],
                  header=lambda view: tabs(view, selected=False))
    with pytest.raises(BrowserActionError) as caught:
        await app.adapter.get_notifications()
    assert caught.value.reason == "unsupported_dom"


async def test_a_page_with_no_rows_fails_closed(app):
    notifications(app, "/notifications", [])
    with pytest.raises(BrowserActionError) as caught:
        await app.adapter.get_notifications()
    assert caught.value.reason == "unsupported_dom"
