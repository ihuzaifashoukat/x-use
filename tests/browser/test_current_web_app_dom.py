"""Reads on the current X web app, which has no data-testid hooks.

The fixtures copy the structure that the current app renders: article elements
in main, an aria label that holds the counts, role=link embedded posts, svg
data-icon names on profile rows and no time element. All identities are fictional.
"""
import html
from datetime import datetime, timezone

import pytest

from xuse.browser.errors import BrowserActionError, BrowserBlocked
from xuse.browser.page import _SNOWFLAKE_EPOCH_MS, _snowflake_time, tweet_from_snapshot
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
    return str((int(moment.timestamp() * 1000) - _SNOWFLAKE_EPOCH_MS) << 22)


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


def detail(handle, identifier, text, *, after="", counts="1 reply, 115 views"):
    # The detail view has no header time and no semantic ids. Its permalink sits in the footer.
    return (f'<article>{author(handle)}<div dir="auto" lang="en"><span>{html.escape(text)}</span></div>{after}'
            f'<a href="/{handle}/status/{identifier}">6:19 PM · Dec 21, 2026</a>'
            f'<a href="/{handle}/status/{identifier}/analytics"><span>115</span><span>Views</span></a>'
            f'{actions(counts)}</article>')


async def test_session_gate_accepts_the_visible_account_menu(app):
    page(app, "/home", "<main></main>")
    result = await app.adapter.verify_session()
    assert result["success"] and result["action"] == "session_ready"


async def test_feed_cards_read_identity_counts_media_and_derived_time(app):
    identifier = snowflake(SOON)
    photos = ('<a aria-label="Image" href="/bob/status/102/photo/1"><img alt="First view" src="https://x.com/p1.jpg"></a>'
              '<a aria-label="Image" href="/bob/status/102/photo/2"><img alt="Image" src="https://x.com/p2.jpg"></a>')
    page(app, "/home", "<main>" + card("alice", identifier, "Plain post #ai @bob", verified=True, name="Alice A") +
         card("bob", "102", "Photo post", after=photos) +
         card("carol", "103", "Quote text", after=embedded("dave", "999", "Quoted text")) +
         card("erin", "104", "Sponsored", after='<span id="c104-promoted">Ad</span>') +
         card("frank", "105", "Reposted post", before='<span id="c105-social">Alice reposted</span>') +
         "</main><aside>" + card("gina", "106", "Sidebar") + "</aside>")
    tweets = await app.adapter.get_home_feed(8)
    assert [tweet.tweet_id for tweet in tweets] == [identifier, "102", "103", "105"]
    first, photo, quote, repost = tweets
    assert (first.user_handle, first.user_name, first.user_is_verified) == ("@alice", "Alice A", True)
    assert first.text_content == "Plain post #ai @bob" and first.tags == ["#ai"] and first.mentions == ["@bob"]
    assert (first.reply_count, first.retweet_count, first.like_count, first.view_count) == (12, 5, 107, None)
    assert first.created_at == SOON
    assert str(first.profile_image_url) == "https://x.com/alice.jpg"
    assert [(item.type, str(item.url), item.alt_text) for item in photo.media] == [
        ("image", "https://x.com/p1.jpg", "First view"), ("image", "https://x.com/p2.jpg", "Image")]
    assert photo.created_at is None
    # The embedded post supplies no author, text, time, media or separate result.
    assert (quote.user_handle, quote.text_content, quote.media) == ("@carol", "Quote text", [])
    assert repost.user_handle == "@frank"


async def test_counts_left_out_of_the_label_are_zero_and_a_missing_label_is_unknown(app):
    page(app, "/home", "<main>" + card("alice", "201", "One reply", counts="1 reply") +
         card("bob", "202", "No label", counts="Actions").replace('role="group" aria-label="Actions"', "") + "</main>")
    tweets = await app.adapter.get_home_feed(2)
    assert [(t.reply_count, t.retweet_count, t.like_count) for t in tweets] == [(1, 0, 0), (None, None, None)]


async def test_exact_counts_in_the_label_beat_abbreviated_button_text(app):
    page(app, "/home", "<main>" + card("alice", "211", "Popular", counts="19 replies, 36 reposts, 4095 likes, 580 bookmarks") + "</main>")
    (tweet,) = await app.adapter.get_home_feed(1)
    assert (tweet.reply_count, tweet.retweet_count, tweet.like_count) == (19, 36, 4095)


async def test_detail_view_binds_the_footer_permalink_not_the_embedded_post(app):
    # The embedded post sits before the footer link and has its own plain permalink.
    page(app, "/alice/status/301", "<main>" + detail("alice", "301", "Focal post", after=embedded("bob", "999", "Quoted text")) + "</main>")
    (tweet,) = await app.adapter.get_tweet("https://x.com/alice/status/301")
    assert (tweet.tweet_id, tweet.user_handle, tweet.text_content) == ("301", "@alice", "Focal post")
    assert (tweet.reply_count, tweet.view_count) == (1, 115)


async def test_detail_view_fails_closed_when_the_permalink_is_another_post(app):
    page(app, "/alice/status/301", "<main>" + detail("alice", "302", "Another post") + "</main>")
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.get_tweet("https://x.com/alice/status/301")


async def test_thread_uses_main_and_leaves_out_the_aside(app):
    page(app, "/alice/status/200", "<main>" + card("bob", "199", "Earlier") + card("alice", "200", "Focal") +
         card("carol", "201", "Reply") + "</main><aside>" + card("dave", "202", "Sidebar") + "</aside>")
    result = await app.adapter.get_thread("https://x.com/alice/status/200", 5)
    assert [tweet.tweet_id for tweet in result["tweets"]] == ["199", "200", "201"]
    assert result["focal_tweet_id"] == "200" and result["partial"]


# The sticky page title above the header also holds an auto-direction block.
PROFILE = '''<main><h1 dir="auto"></h1><span><div dir="auto">Alice A</div><span>12 posts</span></span><div>
  <a href="/alice/header_photo"><img alt="Alice profile banner" src="https://x.com/banner.jpg"></a>
  <a href="/alice/photo"><img alt="@alice" src="https://x.com/alice.jpg"></a>
  <span><h1 dir="auto">Alice A</h1><div><span role="button" aria-label="Verified account"><svg></svg></span></div>
  <span><span dir="ltr">@alice</span></span><span>Follows you</span></span>
  <div dir="auto"><span>Builds useful AI tools</span> <a href="https://t.co/x">example.test</a></div>
  <div><div><svg data-icon="icon-location-pin"></svg><div>Remote</div></div>
  <div><svg data-icon="icon-link"></svg><a href="https://t.co/y">example.test</a></div>
  <div><svg data-icon="icon-calendar"></svg><a href="/alice/about">Joined June 2020</a></div></div>
  <a href="/alice/following"><div><span>42</span><span>Following</span></div></a>
  <a href="/alice/verified_followers"><div><span>1.2K</span><span>Followers</span></div></a>
  <button type="button">Message</button><button aria-label="Follow @carol">Follow</button>
  <div role="tablist"><button role="tab">Posts</button><a role="tab" href="/alice/with_replies">Replies</a></div></div>'''


async def test_profile_header_reads_identity_bio_rows_and_counts(app):
    page(app, "/alice", PROFILE + card("bob", "401", "Reposted") + card("alice", "402", "Authored") + "</main>")
    profile = await app.adapter.get_profile("alice")
    assert profile["handle"] == "alice" and profile["display_name"] == "Alice A"
    assert profile["bio"].startswith("Builds useful AI tools") and "12 posts" not in profile["bio"]
    assert (profile["location"], profile["website"], profile["joined"]) == ("Remote", "example.test", "Joined June 2020")
    assert profile["can_message"] and profile["follows_you"]
    assert (profile["followers_count"], profile["following_count"]) == (1200, 42)


async def test_profile_posts_keep_only_the_exact_author(app):
    page(app, "/alice", PROFILE + card("bob", "401", "Reposted") + card("alice2", "403", "Prefix") +
         card("alice", "402", "Authored") + "</main>")
    result = await app.adapter.get_profile_posts("alice", "posts", 3)
    assert [tweet.tweet_id for tweet in result["posts"]] == ["402"]


async def test_profile_without_a_bio_does_not_borrow_the_text_of_a_post(app):
    bare = PROFILE.replace('<div dir="auto"><span>Builds useful AI tools</span> <a href="https://t.co/x">example.test</a></div>', "")
    page(app, "/alice", bare + card("alice", "402", "Authored") + "</main>")
    assert (await app.adapter.get_profile("alice"))["bio"] == ""


async def test_profile_redirect_cannot_supply_another_person_context(app):
    page(app, "/alice", PROFILE + "<script>history.replaceState({},'', '/bob')</script></main>")
    with pytest.raises(BrowserActionError, match="profile_mismatch"):
        await app.adapter.get_profile("alice")


async def test_logged_out_landing_page_reports_login_required(app):
    page(app, "/home", '<main><button type="button">Continue with phone</button></main>', shell="")
    with pytest.raises(BrowserBlocked, match="login_required"):
        await app.adapter.get_home_feed(1)


async def test_post_text_that_copies_a_sign_in_prompt_does_not_block_reads(app):
    page(app, "/home", "<main>" + card("alice", "501", "Continue with Google") + "</main>")
    (tweet,) = await app.adapter.get_home_feed(1)
    assert tweet.tweet_id == "501"


async def test_post_id_carries_its_creation_time():
    assert _snowflake_time(snowflake(SOON)) == SOON
    assert _snowflake_time("29700859246") is None and _snowflake_time("123") is None
    assert _snowflake_time("not-a-number") is None
    tweet = tweet_from_snapshot({"status_url": "/alice/status/" + snowflake(SOON), "text": "x", "handle": "@alice"})
    assert tweet.created_at == SOON
    stamped = tweet_from_snapshot({"status_url": "/alice/status/" + snowflake(SOON), "text": "x",
                                   "created_at": "2026-10-08T12:00:00Z"})
    assert stamped.created_at == datetime(2026, 10, 8, 12, tzinfo=timezone.utc)
