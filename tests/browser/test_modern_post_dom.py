"""X's modern web app: post cards without data-testid hooks (issue #51).

Markup follows the trimmed live card reported in the issue. Only reads are
supported on this layout; writes must keep failing closed.
"""
import pytest

from xuse.browser.errors import BrowserActionError
from test_messaging_dom import app, native_browser  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")

_SHELL = ('<!doctype html><meta charset="utf-8"><title>Modern fixture</title>'
          '<html data-app-env="prod"><nav><button aria-label="Account menu" hidden>Hidden</button>'
          '<button aria-label="Account menu">Account</button></nav><main>{}</main></html>')


def modern(app, path, body):
    app.documents[path] = _SHELL.format(body)


def card(identifier, handle="someuser", text="post text", *, quote=""):
    key = f"_r_{identifier}_"
    return f'''<article role="none">
      <div data-post-avatar="true"><img src="https://x.com/media-fixture/profile_images/{handle}.jpg"></div>
      <div id="{key}-author">
        <a href="/{handle}"><div dir="auto">Display {handle}</div></a>
        <span aria-label="Verified account" role="button">v</span>
        <a tabindex="-1" href="/{handle}"><span dir="ltr">@{handle}</span></a>
      </div>
      <a id="{key}-time" href="/{handle}/status/{identifier}">22h</a>
      <button data-slot="xds-menu-trigger" aria-label="More">...</button>
      <div dir="auto" lang="en"><span id="{key}-text"><span>{text}</span></span></div>
      <div id="{key}-attachments">
        <a aria-label="Image" data-engagement-action="media" href="/{handle}/status/{identifier}/photo/1">
          <img alt="Image" src="https://x.com/media-fixture/media/{identifier}.jpg"></a>
      </div>{quote}
      <div id="{key}-counts" role="group" aria-label="12 replies, 92 reposts, 1.5K likes, 95 bookmarks">
        <div data-engagement-action="reply"><button aria-label="12 Replies. Reply">12</button></div>
        <div data-engagement-action="retweet"><button data-slot="xds-menu-trigger" aria-label="92 reposts. Repost" aria-pressed="false">92</button></div>
        <div data-engagement-action="like"><button aria-label="1.5K Likes. Like" aria-pressed="false"
          onclick="document.documentElement.dataset.sendClicks='1'">1.5K</button></div>
      </div>
    </article>'''


async def test_account_menu_proves_a_ready_session(app):
    modern(app, "/home", "")
    await app.page.goto("https://x.com/home")
    result = await app.adapter.ensure_ready()
    assert result["action"] == "session_ready"


async def test_home_feed_reads_modern_post_cards(app):
    modern(app, "/home", card("123", "someuser", "first post") + card("456", "other_user", "second #post"))
    tweets = await app.adapter.get_home_feed(5)
    assert [(t.tweet_id, t.user_handle, t.text_content) for t in tweets] == [
        ("123", "@someuser", "first post"), ("456", "@other_user", "second #post")]
    first = tweets[0]
    assert str(first.tweet_url) == "https://x.com/someuser/status/123"
    assert first.user_name == "Display someuser" and first.user_is_verified
    assert (first.reply_count, first.retweet_count, first.like_count) == (12, 92, 1500)
    assert [str(item.url) for item in first.media] == ["https://x.com/media-fixture/media/123.jpg"]
    assert str(first.profile_image_url) == "https://x.com/media-fixture/profile_images/someuser.jpg"


async def test_nested_quoted_post_never_replaces_the_outer_post(app):
    quoted = card("999", "quoted_user", "quoted text")
    modern(app, "/home", card("123", "someuser", "outer post", quote=quoted))
    tweets = await app.adapter.get_home_feed(5)
    assert [(t.tweet_id, t.user_handle, t.text_content) for t in tweets] == [("123", "@someuser", "outer post")]


async def test_permalink_read_binds_the_modern_target_card(app):
    modern(app, "/someuser/status/123", card("456", "other_user") + card("123", "someuser", "the target"))
    tweets = await app.adapter.get_tweet("https://x.com/someuser/status/123")
    assert [(t.tweet_id, t.text_content) for t in tweets] == [("123", "the target")]


async def test_bookmarks_read_modern_post_cards(app):
    modern(app, "/i/bookmarks", card("123", "someuser", "saved post"))
    tweets = await app.adapter.get_bookmarks(5)
    assert [(t.tweet_id, t.text_content) for t in tweets] == [("123", "saved post")]


async def test_like_on_modern_card_fails_closed_without_clicking(app):
    modern(app, "/someuser/status/123", card("123"))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.like("https://x.com/someuser/status/123")
    assert await app.clicks() == 0
