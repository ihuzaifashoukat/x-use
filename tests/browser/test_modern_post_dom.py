"""X's modern web app: pages without data-testid hooks (issue #51).

Markup mirrors live logged-out captures of the modern app (data-app-version
90bf9d98, December 2026) with names, ids and text replaced. Composer, menu and
signed-in-only views are not covered here.
"""
import pytest

from xuse.browser.errors import BrowserActionError, BrowserBlocked
from test_messaging_dom import app, native_browser  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")

_SHELL = ('<!doctype html><html data-app-env="prod"><meta charset="utf-8"><title>Modern fixture</title>'
          '<nav><button aria-label="Account menu" hidden>Hidden</button>'
          '<button aria-label="Account menu">Account</button></nav><main>{}</main></html>')
_PRESS = ("this.setAttribute('aria-pressed', String(this.getAttribute('aria-pressed') !== 'true'));"
          "document.documentElement.dataset.sendClicks=String(+(document.documentElement.dataset.sendClicks||0)+1)")


def modern(app, path, body):
    app.documents[path] = _SHELL.format(body)


def counts(label, *, liked=False, reposted=False, bookmarked=False, toggles=True, key=None):
    group_id = f' id="{key}-counts"' if key else ""
    onclick = f' onclick="{_PRESS}"' if toggles else ""
    return f'''<div aria-label="{label}"{group_id} role="group">
      <div data-engagement-action="reply"><button aria-label="12 Replies. Reply" type="button"
        onclick="document.documentElement.dataset.sendClicks='reply'">12</button></div>
      <div data-engagement-action="retweet"><button data-slot="xds-menu-trigger" aria-haspopup="menu"
        aria-label="92 reposts. Repost" aria-pressed="{str(reposted).lower()}" type="button"
        onclick="openRepostMenu(this)">92</button></div>
      <div data-engagement-action="like"><button aria-label="1500 Likes. Like"
        aria-pressed="{str(liked).lower()}" type="button"{onclick}>1.5K</button></div>
      <div data-engagement-action="generic"><button aria-label="40000 views. View post analytics" type="button">40K</button></div>
      <div><span data-engagement-action="bookmark"><button aria-label="Bookmark"
        aria-pressed="{str(bookmarked).lower()}" type="button"{onclick}></button></span></div>
      <button data-engagement-action="share" data-slot="xds-menu-trigger" aria-label="Share" type="button"></button>
    </div>'''


def quote(identifier="999", handle="quoted_user"):
    return f'''<div data-slot="embedded-tweet-frame" role="link" tabindex="0" data-href="/{handle}/status/{identifier}">
      <a aria-hidden="true" href="/{handle}/status/{identifier}" tabindex="-1"></a>
      <article><div aria-hidden="true"><img alt="@{handle}" src="https://x.com/media-fixture/profile/{handle}.jpg"></div>
        <span><div dir="auto">Quoted Name</div><span aria-label="Verified account" role="button"></span></span>
        <span><span dir="ltr">@{handle}</span></span><span><span id="_R_q_">4h</span></span>
        <div dir="auto" lang="en"><span>quoted text</span></div>
        <div inert=""><a href="/{handle}/status/{identifier}/photo/1"><img alt="Image" src="https://x.com/media-fixture/quoted.jpg"></a></div>
      </article></div>'''


def card(identifier, handle="someuser", text="post text", *, embedded="", social="", liked=False, verified=True, **state):
    key = f"_R_{identifier}_"
    badge = '<span aria-label="Verified account" role="button" tabindex="0"></span>' if verified else ""
    context = f'<div id="{key}-social"><span>{social}</span></div>' if social else ""
    return f'''<div role="article"><article role="none">{context}
      <div data-post-avatar="true"></div>
      <div><a tabindex="-1" href="/{handle}"><div><img alt="@{handle}" src="https://x.com/media-fixture/profile/{handle}.jpg"></div></a></div>
      <div id="{key}-author">
        <span><a href="/{handle}"><div dir="auto">Display {handle}</div></a><div>{badge}</div></span>
        <span><a tabindex="-1" href="/{handle}"><span dir="ltr">@{handle}</span></a></span>
      </div>
      <span><a id="{key}-time" href="/{handle}/status/{identifier}">22h</a></span>
      <div><button data-slot="xds-menu-trigger" aria-haspopup="menu" aria-label="More" type="button"></button></div>
      <div dir="auto" lang="en"><span id="{key}-text"><span>{text}</span></span></div>
      <div id="{key}-attachments">
        <a aria-label="Image" data-engagement-action="media" href="/{handle}/status/{identifier}/photo/1">
          <img alt="Image" src="https://x.com/media-fixture/{identifier}.jpg"></a>{embedded}
      </div>
      {counts("12 replies, 92 reposts, 1500 likes, 95 bookmarks, 40000 views", liked=liked, key=key, **state)}
    </article></div>'''


def focal(identifier, handle="someuser", text="the focal post", *, embedded="", **state):
    return f'''<article><div><div data-post-avatar="true"></div><div>
      <div data-anchor-to-hovered-child=""><div><a tabindex="-1" href="/{handle}">
        <div><img alt="@{handle}" src="https://x.com/media-fixture/profile/{handle}.jpg"></div></a></div>
        <div><span><a href="/{handle}"><div dir="auto">Display {handle}</div></a>
          <div><span aria-label="Verified account" role="button" tabindex="0"></span></div></span>
          <span><a tabindex="-1" href="/{handle}"><span dir="ltr">@{handle}</span></a></span></div>
        <div><button data-slot="xds-menu-trigger" aria-label="More" type="button"></button></div></div>
      <div dir="auto" lang="en"><span>{text}</span></div>{embedded}
      <div><span><a id="_R_focal_" href="/{handle}/status/{identifier}">5:24 AM · Dec 16, 2026</a></span>
        <span aria-hidden="true">·</span>
        <a href="/{handle}/status/{identifier}"><div>4.7M</div><div>Views</div></a></div>
      {counts("555 replies, 4891 reposts, 17662 likes, 9286 bookmarks, 4736533 views", **state)}
    </div></div></article>'''


_REPOST_MENU = '''<script>
function openRepostMenu(button) {
  const pressed = button.getAttribute('aria-pressed') === 'true';
  const menu = document.createElement('div');
  menu.setAttribute('role', 'menu');
  menu.innerHTML = '<div role="menuitem" tabindex="0">' + (pressed ? 'Undo repost' : 'Repost') + '</div>' +
    '<a role="menuitem" href="/compose/post">Quote</a>';
  menu.firstChild.onclick = () => {
    button.setAttribute('aria-pressed', String(!pressed));
    document.documentElement.dataset.sendClicks = 'repost';
    menu.remove();
  };
  document.body.append(menu);
}
</script>'''


async def test_account_menu_proves_a_ready_session(app):
    modern(app, "/home", "")
    await app.page.goto("https://x.com/home")
    result = await app.adapter.ensure_ready()
    assert result["action"] == "session_ready"


async def test_modern_login_redirect_reports_login_required(app):
    modern(app, "/i/jf/onboarding/web", "<a>Log in</a>")
    await app.page.goto("https://x.com/i/jf/onboarding/web?mode=login&redirect_after_login=%2Fhome")
    with pytest.raises(BrowserBlocked, match="login_required"):
        await app.adapter.check_blocked()


async def test_home_feed_reads_modern_post_cards(app):
    modern(app, "/home", card("123", "someuser", "first post", social="Pinned") +
           card("456", "other_user", "second #post", verified=False))
    tweets = await app.adapter.get_home_feed(5)
    assert [(t.tweet_id, t.user_handle, t.text_content) for t in tweets] == [
        ("123", "@someuser", "first post"), ("456", "@other_user", "second #post")]
    first = tweets[0]
    assert str(first.tweet_url) == "https://x.com/someuser/status/123"
    assert first.user_name == "Display someuser" and first.user_is_verified and not tweets[1].user_is_verified
    assert (first.reply_count, first.retweet_count, first.like_count, first.view_count) == (12, 92, 1500, 40000)
    assert [str(item.url) for item in first.media] == ["https://x.com/media-fixture/123.jpg"]
    assert str(first.profile_image_url) == "https://x.com/media-fixture/profile/someuser.jpg"
    assert tweets[1].tags == ["#post"]


async def test_embedded_quote_never_supplies_the_outer_post(app):
    modern(app, "/home", card("123", "someuser", "outer post", embedded=quote()))
    tweets = await app.adapter.get_home_feed(5)
    assert [(t.tweet_id, t.user_handle, t.text_content) for t in tweets] == [("123", "@someuser", "outer post")]
    assert [str(item.url) for item in tweets[0].media] == ["https://x.com/media-fixture/123.jpg"]


async def test_promoted_card_is_excluded(app):
    ad = card("777", "brand", "buy now").replace('<div data-post-avatar="true"></div>',
                                                 '<div data-post-avatar="true"></div><span>Ad</span>')
    modern(app, "/home", ad + card("123"))
    tweets = await app.adapter.get_home_feed(5)
    assert [t.tweet_id for t in tweets] == ["123"]


async def test_permalink_read_uses_the_focal_post_without_element_ids(app):
    page = focal("123", "someuser", embedded=quote()) + card("456", "other_user", "a reply")
    modern(app, "/someuser/status/123", page)
    tweets = await app.adapter.get_tweet("https://x.com/someuser/status/123")
    assert len(tweets) == 1
    tweet = tweets[0]
    assert (tweet.tweet_id, tweet.user_handle, tweet.user_name, tweet.text_content) == (
        "123", "@someuser", "Display someuser", "the focal post")
    assert (tweet.reply_count, tweet.retweet_count, tweet.like_count, tweet.view_count) == (555, 4891, 17662, 4736533)
    assert tweet.user_is_verified and tweet.media == []
    assert str(tweet.profile_image_url) == "https://x.com/media-fixture/profile/someuser.jpg"


async def test_thread_reads_main_column_when_primary_column_is_absent(app):
    modern(app, "/someuser/status/123", focal("123") + card("456", "other_user", "first reply") +
           card("789", "third_user", "second reply"))
    result = await app.adapter.get_thread("https://x.com/someuser/status/123", limit=5)
    assert [t.tweet_id for t in result["tweets"]] == ["123", "456", "789"]
    assert result["entries"][0]["relation"] == "focal"


async def test_bookmarks_read_modern_post_cards(app):
    modern(app, "/i/bookmarks", card("123", "someuser", "saved post"))
    tweets = await app.adapter.get_bookmarks(5)
    assert [(t.tweet_id, t.text_content) for t in tweets] == [("123", "saved post")]


async def test_like_toggles_the_exact_post_and_observes_aria_pressed(app):
    modern(app, "/someuser/status/123", focal("123", embedded=quote()) + card("456", "other_user"))
    result = await app.adapter.like("https://x.com/someuser/status/123")
    assert result["status"] == "confirmed" and result["evidence"]["tweet_id"] == "123"
    pressed = app.page.locator('[data-engagement-action="like"] button')
    assert [await pressed.nth(i).get_attribute("aria-pressed") for i in range(2)] == ["true", "false"]
    again = await app.adapter.like("https://x.com/someuser/status/123")
    assert again["status"] == "already_done" and await app.clicks() == 1


async def test_card_quoting_the_target_is_never_liked(app):
    modern(app, "/someuser/status/123", card("456", "other_user", embedded=quote("123", "someuser")) + focal("123"))
    result = await app.adapter.like("https://x.com/someuser/status/123")
    assert result["evidence"]["tweet_id"] == "123"
    pressed = app.page.locator('[data-engagement-action="like"] button')
    assert [await pressed.nth(i).get_attribute("aria-pressed") for i in range(2)] == ["false", "true"]


async def test_like_without_observed_toggle_is_outcome_unknown(app):
    modern(app, "/someuser/status/123", focal("123", toggles=False))
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.like("https://x.com/someuser/status/123")


@pytest.mark.parametrize("method,state,after", [
    ("unlike_tweet", {"liked": True}, ("like", "false")),
    ("bookmark_tweet", {}, ("bookmark", "true")),
    ("remove_bookmark", {"bookmarked": True}, ("bookmark", "false")),
])
async def test_modern_toggles_flip_only_the_target_post(app, method, state, after):
    app.adapter.action_confirmation_timeout_ms = 2000
    modern(app, "/someuser/status/123", focal("123", **state) + card("456", "other_user", **state))
    result = await getattr(app.adapter, method)("https://x.com/someuser/status/123")
    assert result["status"] == "confirmed"
    buttons = app.page.locator(f'[data-engagement-action="{after[0]}"] button')
    assert await buttons.nth(0).get_attribute("aria-pressed") == after[1]
    assert await buttons.nth(1).get_attribute("aria-pressed") != after[1]


async def test_repost_uses_the_menu_and_observes_aria_pressed(app):
    modern(app, "/someuser/status/123", focal("123") + _REPOST_MENU)
    result = await app.adapter.retweet("https://x.com/someuser/status/123")
    assert result["status"] == "confirmed"
    assert await app.page.locator('[data-engagement-action="retweet"] button').get_attribute("aria-pressed") == "true"


async def test_undo_repost_uses_the_menu(app):
    app.adapter.action_confirmation_timeout_ms = 2000
    modern(app, "/someuser/status/123", focal("123", reposted=True) + _REPOST_MENU)
    result = await app.adapter.undo_retweet("https://x.com/someuser/status/123")
    assert result["status"] == "confirmed"
    assert await app.page.locator('[data-engagement-action="retweet"] button').get_attribute("aria-pressed") == "false"


async def test_reply_on_modern_card_fails_closed_without_clicking(app):
    modern(app, "/someuser/status/123", focal("123"))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.reply("https://x.com/someuser/status/123", "hello")
    assert await app.page.locator("html").get_attribute("data-send-clicks") is None


_PROFILE = '''<div><button aria-label="Back" data-slot="xds-button" type="button"></button>
  <div dir="auto">Display Name</div><div>2,323 posts</div></div>
<div><a aria-label="Opens header photo" href="/someuser/header_photo"><img alt="banner"></a>
  <div><a aria-label="Opens profile photo" href="/someuser/photo"><img alt="@someuser"></a>
    <div><span><h1 dir="auto">Display Name<span aria-label="Verified account" role="button"></span></h1></span>
      <span><span dir="ltr">@someuser</span></span>{follows}</div></div>
  <div dir="auto"><span>Building things. </span><a href="https://t.co/bio">example.org/jobs</a></div>
  <div><a href="https://t.co/site">example.org</a><a href="/someuser/about">Joined December 2015</a></div>
  <div><a href="/someuser/following"><span>1,432</span> <span>Following</span></a>
    <a href="/someuser/verified_followers"><span>5.6M</span> <span>Followers</span></a></div>
  <div><button data-slot="xds-button" type="button"><span>Follow</span></button></div></div>
<div role="tablist"><button role="tab" aria-selected="true">Posts</button>
  <a role="tab" href="/someuser/with_replies" aria-selected="false">Replies</a></div>
<h2>Display Name's posts</h2>'''


async def test_profile_reads_the_modern_header(app):
    modern(app, "/someuser", _PROFILE.format(follows="<span>Follows you</span>") + card("123"))
    profile = await app.adapter.get_profile("someuser")
    assert profile == {"handle": "someuser", "name": "Display Name", "display_name": "Display Name",
                       "bio": "Building things. example.org/jobs", "url": "https://x.com/someuser",
                       "location": None, "website": "example.org", "joined": "Joined December 2015",
                       "can_message": False, "follows_you": True,
                       "followers_count": 5600000, "following_count": 1432}


async def test_profile_rejects_a_header_for_another_handle(app):
    modern(app, "/someuser", _PROFILE.replace("@someuser", "@impostor").format(follows=""))
    with pytest.raises(BrowserActionError, match="unsupported_dom|profile_mismatch"):
        await app.adapter.get_profile("someuser")


async def test_profile_context_reads_header_and_authored_posts(app):
    modern(app, "/someuser", _PROFILE.format(follows="") + card("123") + card("456", "other_user"))
    result = await app.adapter.get_profile_context("someuser", post_limit=5)
    assert result["profile"]["name"] == "Display Name"
    assert [t.tweet_id for t in result["posts"]] == ["123"]
