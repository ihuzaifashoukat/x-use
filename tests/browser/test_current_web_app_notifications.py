"""Notifications on the current X web app, which has no data-testid hooks.

The fixtures copy the structure that the current app renders: a tablist and a
list of article rows in main, a type icon on each event row, copy such as
"followed you" in a bare span, a date such as "Dec 5" in a bare span, and no
time element. Post rows use the feed card markup. All identities are fictional.
"""
import html
from datetime import datetime, timezone

import pytest

from xuse.browser.errors import BrowserActionError
from xuse.browser.page import XBrowser
from test_messaging_dom import app, native_browser  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")

HEAD = ('<!doctype html><meta charset="utf-8"><title>Offline current app fixture</title>'
        '<style>[hidden]{display:none!important}</style>')
# A second copy of the account button sits hidden in the page header.
SIDEBAR = ('<header><button aria-label="Account menu" hidden>Hidden copy</button></header>'
           '<nav aria-label="Primary"><a aria-label="Home" href="/home">Home</a>'
           '<button aria-label="Account menu">Account</button></nav>')
SOON = datetime(2026, 10, 9, tzinfo=timezone.utc)


def snowflake(moment):
    return str((int(moment.timestamp() * 1000) - 1288834974657) << 22)


def page(app, path, body, *, shell=SIDEBAR):
    app.documents[path] = HEAD + shell + body


def actions(counts):
    return (f'<div role="group" aria-label="{counts}"><button aria-label="Reply">r</button>'
            '<button aria-label="Repost">t</button><button aria-label="Like">l</button>'
            '<button aria-label="Bookmark">b</button><button aria-label="Share">s</button></div>')


def author(handle, name=None, *, verified=False):
    badge = '<span role="button" aria-label="Verified account" tabindex="0"><svg></svg></span>' if verified else ""
    return (f'<a href="/{handle}" tabindex="-1"><div><img alt="@{handle}" src="https://x.com/{handle}.jpg"></div></a>'
            f'<div><span><a href="/{handle}"><div dir="auto">{name or handle.title()}</div></a>{badge}'
            f'<a href="/{handle}" tabindex="-1"><span dir="ltr">@{handle}</span></a></span></div>')


def embedded(handle, identifier, text):
    return (f'<div role="link" data-slot="embedded-tweet-frame" tabindex="0"><a href="/{handle}/status/{identifier}" tabindex="-1">'
            f'<article>{author(handle)}<span>Dec 19</span><div dir="auto" lang="en">{html.escape(text)}</div>'
            '<img alt="Image" src="https://x.com/quoted.jpg"></article></a></div>')


def card(handle, identifier, text, *, ago="2h", counts="12 replies, 5 reposts, 107 likes, 24 bookmarks",
         before="", after="", verified=False, name=None):
    return (f'<div role="article" tabindex="0"><article role="none">{before}{author(handle, name, verified=verified)}'
            f'<a href="/{handle}/status/{identifier}" id="c{identifier}-time">{ago}</a>'
            f'<div dir="auto" lang="en"><span id="c{identifier}-text"><span>{html.escape(text)}</span></span></div>'
            f'{after}{actions(counts)}</article></div>')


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


async def only_row(app, row):
    notifications(app, "/notifications", [row])
    return (await app.adapter.get_notifications())["notifications"][0]


async def test_an_earlier_link_to_another_post_is_not_the_post(app):
    own, other = snowflake(SOON), str(int(snowflake(SOON)) - (1000 << 22))
    row = await only_row(app, card("erin", own, "Actual text", before=f'<a href="/mallory/status/{other}">Earlier</a>'))
    assert [(post["post_id"], post["text"]) for post in row["related_posts"]] == [(own, "Actual text")]
    assert row["created_at"] == "2026-10-09T00:00:00Z"


@pytest.mark.parametrize("change", [
    lambda row: row.replace("/erin/status/", "/mallory/status/"),
    lambda row: row.replace('-time">', '-clock">').replace("</article>", '<a href="/erin/status/1">Other</a></article>')])
async def test_a_post_row_with_conflicting_links_has_no_post_id(app, change):
    row = await only_row(app, change(card("erin", snowflake(SOON), "Actual text")))
    assert all(post["post_id"] is None for post in row["related_posts"])
    assert row["created_at"] is None and row["post_context_partial"]


@pytest.mark.parametrize("copy,preview,expected", [
    ("te sigue", "liked your post", "unknown"), ("liked your post", "followed you", "like")])
async def test_preview_text_never_sets_the_event_type(app, copy, preview, expected):
    row = await only_row(app, event("icon-heart-fill", ["alice"], copy, preview=preview))
    assert row["type"] == expected and row["related_posts"][0]["text"] == preview


async def test_preview_text_never_sets_the_date(app):
    row = await only_row(app, event("icon-heart-fill", ["alice"], "liked your post", when="Yesterday", preview="Dec 1"))
    assert row["timestamp_text"] is None


async def test_an_avatar_inside_the_preview_is_not_an_actor(app):
    extra = '<div dir="auto" lang="en"><a href="/bob"><img alt="@bob" src="https://x.com/bob.jpg"></a></div>'
    row = await only_row(app, event("icon-person-fill", ["alice"], "followed you", extra=extra))
    assert [actor["handle"] for actor in row["actors"]] == ["alice"]


async def test_articles_that_are_not_events_or_posts_are_skipped(app):
    suggestion = ('<section aria-label="Who to follow"><article><a href="/bob"><img alt="@bob" src="https://x.com/bob.jpg"></a>'
                  '<button><svg data-icon="icon-plus"></svg>Follow</button></article></section>')
    notifications(app, "/notifications", [
        event("icon-person-fill", ["alice"], "followed you"), suggestion, "<article>Promoted</article>"])
    result = await app.adapter.get_notifications()
    assert result["count"] == 1 and [a["handle"] for a in result["notifications"][0]["actors"]] == ["alice"]


@pytest.mark.parametrize("hide", [lambda row: row.replace('-time">', '-time" hidden>'), lambda row: row.replace('-time">', '-clock">')])
async def test_a_post_without_its_own_time_link_has_no_id(app, hide):
    earlier = str(int(snowflake(SOON)) - (1000 << 22))
    row = await only_row(app, hide(card("erin", snowflake(SOON), "Actual text", before=f'<a href="/erin/status/{earlier}">Earlier</a>')))
    assert [post["post_id"] for post in row["related_posts"]] == [None] and row["created_at"] is None


async def test_links_and_times_inside_a_preview_are_not_event_facts(app):
    preview = ('<div dir="auto" lang="en">See <a href="/mallory/status/555">this</a> '
               '<time datetime="2026-01-01T00:00:00Z">Jan 1</time></div>')
    row = await only_row(app, event("icon-heart-fill", ["alice"], "liked your post", extra=preview))
    assert all(post["post_id"] is None for post in row["related_posts"]) and row["created_at"] is None


async def test_a_persons_name_is_not_the_date(app):
    row = await only_row(app, event("icon-heart-fill", ["alice"], "liked your post", when="Yesterday").replace("<span>Alice</span>", "<span>Dec 1</span>"))
    assert row["timestamp_text"] is None and row["actors"][0]["name"] == "Dec 1"
