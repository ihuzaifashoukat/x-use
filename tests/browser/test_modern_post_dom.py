"""X's modern web app: pages without data-testid hooks (issue #51).

Markup mirrors live logged-out captures of the modern app (data-app-version
90bf9d98, December 2026) with names, ids and text replaced. Composer, menu and
signed-in-only views are not covered here.
"""
import itertools
from datetime import datetime, timezone

import pytest

from xuse.browser.errors import BrowserActionError, BrowserBlocked
from xuse.browser.page import _count
from test_messaging_dom import app, native_browser  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")

_SHELL = ('<!doctype html><html data-app-env="prod"><meta charset="utf-8"><title>Modern fixture</title>'
          '<nav><button aria-label="Account menu" hidden>Hidden</button>'
          '<button aria-label="Account menu">Account</button></nav><main>{}</main></html>')
_PRESS = ("this.setAttribute('aria-pressed', String(this.getAttribute('aria-pressed') !== 'true'));"
          "document.documentElement.dataset.sendClicks=String(+(document.documentElement.dataset.sendClicks||0)+1)")


_IDS = itertools.count()


def modern(app, path, body):
    app.documents[path] = _SHELL.format(body)


def counts(label, *, liked=False, reposted=False, bookmarked=False, toggles=True, key=None):
    group_id = f' id="{key}-counts"' if key else ""
    onclick = f' onclick="{_PRESS}"' if toggles else ""
    return f'''<div aria-label="{label}"{group_id} role="group">
      <div data-engagement-action="reply"><button aria-label="12 Replies. Reply" type="button"
        onclick="document.documentElement.dataset.sendClicks='reply'">12</button></div>
      <div data-engagement-action="retweet"><button data-slot="xds-menu-trigger" aria-haspopup="menu" id="repost-{next(_IDS)}"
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
  menu.setAttribute('aria-labelledby', button.id);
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


async def test_reply_on_modern_card_without_a_composer_submits_nothing(app):
    modern(app, "/someuser/status/123", focal("123"))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.reply("https://x.com/someuser/status/123", "hello")
    # The reply button only opens the composer. Nothing was typed or sent.
    assert await app.page.locator("html").get_attribute("data-send-clicks") == "reply"


_PROFILE = '''<div><button aria-label="Back" data-slot="xds-button" type="button"></button>
  <div dir="auto">Display Name</div><div>2,323 posts</div></div>
<div><a aria-label="Opens header photo" href="/someuser/header_photo"><img alt="banner"></a>
  <div><a aria-label="Opens profile photo" href="/someuser/photo"><img alt="@someuser"></a>
    <div><span><h1 dir="auto">Display Name<span aria-label="Verified account" role="button"></span></h1></span>
      <span><span dir="ltr">@someuser</span></span>{follows}</div></div>
  <div dir="auto"><span>Building things. </span><a href="https://t.co/bio">example.org/jobs</a></div>
  <div><div><svg data-icon="icon-link"></svg><a href="https://t.co/site">example.org</a></div>
    <div><svg data-icon="icon-calendar"></svg><a href="/someuser/about">Joined December 2015</a></div></div>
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


_POST = "https://x.com/someuser/status/123"


async def pressed(app):
    return await app.page.locator('button[aria-pressed="true"]').count()


@pytest.mark.parametrize("make", [focal, card])
async def test_a_link_inside_the_post_text_is_never_its_permalink(app, make):
    linking = make("456", text='see <a href="/someuser/status/123">my earlier post</a>')
    modern(app, "/someuser/status/456", linking)
    assert [t.tweet_id for t in await app.adapter.get_tweet("https://x.com/someuser/status/456")] == ["456"]
    modern(app, "/someuser/status/123", linking)
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.like(_POST)
    assert await pressed(app) == 0


@pytest.mark.parametrize("broken", [
    card("123").replace('href="/someuser"', 'href="/other"').replace("@someuser", "@other"),
    card("123").replace('id="_R_123_-counts"', 'id="_R_999_-counts"'),
    focal("123").replace('<span aria-hidden="true">·</span>', '<a href="/someuser/status/124">Another</a>'),
    card("123").replace('id="_R_123_-text"', 'id="_R_999_-text"'),
    card("123").replace('id="_R_123_-attachments"', 'id="_R_999_-attachments"'),
], ids=["author", "counts", "permalinks", "text", "attachments"])
async def test_a_card_with_conflicting_identity_is_never_read_or_liked(app, broken):
    modern(app, "/someuser/status/123", broken)
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.like(_POST)
    assert await pressed(app) == 0
    modern(app, "/home", broken)
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.get_home_feed(5)


@pytest.mark.parametrize("embedded", [
    '<div data-slot="embedded-tweet-frame"><article><button data-testid="like">Like</button></article></div>',
    '<div role="link">' + counts("7 likes") + "</div>",
    '<div data-testid="quoteTweet">' + counts("7 likes") + "</div>",
], ids=["legacy-control", "role-link", "legacy-quote"])
async def test_controls_inside_an_embedded_post_are_never_used(app, embedded):
    modern(app, "/someuser/status/123", focal("123", embedded=embedded))
    assert (await app.adapter.get_tweet(_POST))[0].like_count == 17662
    assert (await app.adapter.like(_POST))["status"] == "confirmed"
    own = app.page.locator('main > article > div > div > [role="group"] [data-engagement-action="like"] button')
    assert await own.get_attribute("aria-pressed") == "true" and await pressed(app) == 1


@pytest.mark.parametrize("method,reposted,label", [("retweet", False, "Repost"), ("undo_retweet", True, "Undo repost")])
@pytest.mark.parametrize("already_open", [True, False])
@pytest.mark.parametrize("hook", ["", ' data-testid="retweetConfirm"', ' data-testid="unretweetConfirm"'])
async def test_a_menu_opened_for_another_post_is_never_confirmed(app, method, reposted, label, already_open, hook):
    stale = (f'<div role="menu" aria-labelledby="another-trigger"><div role="menuitem" tabindex="0"{hook} '
             f"onclick=\"document.documentElement.dataset.sendClicks='wrong'\">{label}</div></div>")
    page = focal("123", reposted=reposted)
    if already_open:
        page = page.replace("openRepostMenu(this)", "void 0") + stale
    else:
        page = page.replace("openRepostMenu(this)", "document.getElementById('late').hidden=false")
        page += "<div id='late' hidden>" + stale + "</div>"
    modern(app, "/someuser/status/123", page)
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await getattr(app.adapter, method)(_POST)
    assert await app.page.locator("html").get_attribute("data-send-clicks") is None


@pytest.mark.parametrize("method", ["like", "bookmark_tweet"])
@pytest.mark.parametrize("change", [
    "history.replaceState({},'','/home');",
    "this.closest('article').querySelectorAll('a[href*=status]').forEach(a=>a.href='/someuser/status/456');",
], ids=["route", "recycled"])
async def test_a_write_that_loses_its_target_is_outcome_unknown(app, method, change):
    app.adapter.action_confirmation_timeout_ms = 2000
    modern(app, "/someuser/status/123", focal("123").replace("this.setAttribute(", change + "this.setAttribute("))
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await getattr(app.adapter, method)(_POST)


async def test_counts_left_out_of_the_label_come_from_the_action_buttons(app):
    label = "12 replies, 92 reposts, 1500 likes, 95 bookmarks, 40000 views"
    quiet = card("123").replace("92 reposts. Repost", "0 reposts. Repost").replace("1500 Likes. Like", "0 Likes. Like")
    unlabelled = card("789").replace(f'aria-label="{label}"', "")
    foreign = card("321").replace(label, "2 respuestas, 4 Me gusta").replace("12 Replies. Reply", "2 respuestas. Responder")
    foreign = foreign.replace("92 reposts. Repost", "Repostear").replace("1500 Likes. Like", "4 Me gusta. Me gusta")
    modern(app, "/home", quiet.replace(label, "12 replies") + unlabelled + foreign.replace("40000 views. View", "Ver"))
    tweets = await app.adapter.get_home_feed(5)
    assert [(t.reply_count, t.retweet_count, t.like_count, t.view_count) for t in tweets] == [
        (12, 0, 0, 40000), (12, 92, 1500, 40000), (None, None, None, None)]


@pytest.mark.parametrize("likes,expected", [
    ("2,501 likes", 2501), ("1 like", 1), ("1.001K likes", 1001), ("1.7M likes", 1700000),
    ("1,2K likes", None), ("1\u202f234 likes", None), ("1.234.567 likes", None),
])
async def test_only_whole_count_tokens_are_parsed(app, likes, expected):
    modern(app, "/home", focal("123").replace("17662 likes", likes).replace("1500 Likes. Like", "Like"))
    assert (await app.adapter.get_home_feed(1))[0].like_count == expected


async def test_a_views_only_label_still_yields_counts(app):
    page = focal("123").replace("555 replies, 4891 reposts, 17662 likes, 9286 bookmarks, 4736533 views", "123 views")
    modern(app, "/home", page.replace("1500 Likes. Like", "0 Likes. Like"))
    tweet = (await app.adapter.get_home_feed(1))[0]
    assert (tweet.like_count, tweet.view_count) == (0, 123)


async def test_creation_time_comes_from_the_post_id(app):
    modern(app, "/home", card("2126364720827605381") + card("29700859247"))
    modern_id, old_id = await app.adapter.get_home_feed(2)
    assert modern_id.created_at.replace(microsecond=0) == datetime(2026, 11, 27, 17, 17, 10, tzinfo=timezone.utc)
    assert old_id.created_at is None


async def test_structural_ads_and_sidebar_cards_are_excluded(app):
    tracked = '<div data-testid="placementTracking">' + card("666") + "</div>"
    icon = card("555").replace('<div data-post-avatar', '<div id="_R_555_-promoted"><svg aria-label="Promoted"></svg></div><div data-post-avatar')
    ad = tracked + icon + card("777", "brand").replace('<div data-post-avatar', '<div id="_R_777_-promoted"><svg></svg>Ad</div><div data-post-avatar')
    modern(app, "/home", ad + '<div data-testid="sidebarColumn">' + card("888") + "</div>" + card("123", social="Joe reposted"))
    assert [t.tweet_id for t in await app.adapter.get_home_feed(5)] == ["123"]


@pytest.mark.parametrize("login", [
    '<a href="/i/jf/onboarding/web?mode=login&amp;redirect_after_login=%2F">Log in</a>',
    '<a hidden href="/i/jf/onboarding/web?mode=login&amp;redirect_after_login=%2F">Log in</a><input name="password" type="password">',
], ids=["link", "form"])
async def test_logged_out_landing_page_reports_login_required(app, login):
    modern(app, "/", '<button type="button">Continue with phone</button>' + login)
    await app.page.goto("https://x.com/")
    with pytest.raises(BrowserBlocked, match="login_required"):
        await app.adapter.check_blocked()


@pytest.mark.parametrize("button", ["aria-label='Account menu'", "data-testid='SideNav_AccountSwitcher_Button'"])
async def test_a_post_cannot_prove_a_ready_session(app, monkeypatch, button):
    app.documents["/home"] = f"<main><article><button {button}>x</button></article></main>"
    await app.page.goto("https://x.com/home")
    wait = app.adapter._wait_visible
    monkeypatch.setattr(app.adapter, "_wait_visible", lambda locator, timeout_ms=0: wait(locator, timeout_ms=500))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.ensure_ready()


@pytest.mark.parametrize("button,expected", [
    ('<button type="button"><span>Message</span></button>', True),
    ('<button type="button" aria-label="Message"></button>', True),
    ('<button type="button" aria-label="Message" disabled></button>', False),
    ('<button type="button" aria-label="Message" style="visibility:hidden"></button>', False),
    ('<button type="button"><span>Mention</span></button>', False),
    ('<div aria-label="Message">Message</div>', False),
])
async def test_profile_reads_message_button_and_location(app, button, expected):
    page = _PROFILE.format(follows=button).replace(
        '<div><svg data-icon="icon-link">', '<div><svg data-icon="icon-location-pin"></svg><span>Kolkata</span></div><div><svg data-icon="icon-link">')
    modern(app, "/someuser", page + card("123").replace("<div data-post-avatar", '<svg data-icon="icon-location-pin"></svg><b>Elsewhere</b><div data-post-avatar'))
    profile = await app.adapter.get_profile("someuser")
    assert profile["can_message"] is expected
    assert (profile["location"], profile["website"], profile["joined"]) == ("Kolkata", "example.org", "Joined December 2015")


async def test_profile_reads_a_join_date_that_is_plain_text_before_an_arrow_icon(app):
    modern(app, "/someuser", _PROFILE.format(follows="").replace(
        '<div><svg data-icon="icon-calendar"></svg><a href="/someuser/about">Joined December 2015</a></div>',
        '<span><svg data-icon="icon-calendar"></svg>Joined December 2015<svg data-icon="icon-chevron-right-md"></svg></span>'))
    profile = await app.adapter.get_profile("someuser")
    assert (profile["website"], profile["joined"]) == ("example.org", "Joined December 2015")


async def test_a_bio_that_mentions_the_handle_cannot_stand_in_for_the_owner(app):
    page = _PROFILE.format(follows="").replace('<span dir="ltr">@someuser</span>', '<span dir="ltr">@impostor</span>')
    modern(app, "/someuser", page.replace("Building things. ", 'I know <span dir="ltr">@someuser</span> '))
    with pytest.raises(BrowserActionError, match="unsupported_dom|profile_mismatch"):
        await app.adapter.get_profile("someuser")


@pytest.mark.parametrize("path,read", [("/home", "get_home_feed"), ("/someuser/status/123", "get_tweet")])
async def test_a_card_dropped_while_the_timeline_is_read_does_not_stall_it(app, monkeypatch, path, read):
    app.page.set_default_timeout(2000)
    modern(app, path, card("123") + card("456", "other_user"))
    locator_type = type(app.page.locator("article"))
    count = locator_type.count

    async def count_then_virtualize(self):
        total = await count(self)
        if total == 2:
            await app.page.evaluate("() => [...document.querySelectorAll('article')].at(-1).remove()")
        return total

    monkeypatch.setattr(locator_type, "count", count_then_virtualize)
    tweets = await (app.adapter.get_home_feed(5) if read == "get_home_feed" else app.adapter.get_tweet(_POST))
    assert "123" in [t.tweet_id for t in tweets]


@pytest.mark.parametrize("moved", [
    {"embedded": '<div data-slot="embedded-tweet-frame"><a href="/someuser/status/123"><time>Today</time></a></div>'},
    {"text": '<a href="/someuser/status/123"><time>yesterday</time></a>'},
], ids=["embedded", "text"])
async def test_a_row_that_moves_into_the_targets_place_is_never_liked(app, moved):
    app.page.set_default_timeout(1000)
    verify = app.adapter._verify_action_target

    async def verify_then_recycle(card_locator, target):
        await verify(card_locator, target)
        await app.page.locator("article").first.evaluate("node => node.remove()")

    app.adapter._verify_action_target = verify_then_recycle
    modern(app, "/someuser/status/123", focal("123") + card("456", **moved))
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.like(_POST)
    assert await pressed(app) == 0


async def test_a_legacy_card_ignores_a_timestamp_inside_an_embedded_post(app):
    from test_target_action_dom import card as legacy

    frame = '<div data-slot="embedded-tweet-frame"><a href="/person/status/123"><time>Today</time></a></div>'
    app.document("/person/status/123", legacy("456").replace("<a href=", frame + "<a href=", 1))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.get_tweet("https://x.com/person/status/123")


async def test_a_hidden_warning_does_not_mask_a_visible_one(app):
    app.documents["/home"] = "<main><p hidden>Rate limit exceeded</p><p>Rate limit exceeded</p></main>"
    await app.page.goto("https://x.com/home")
    with pytest.raises(BrowserBlocked, match="rate_limited"):
        await app.adapter.check_blocked()


@pytest.mark.parametrize("text,expected", [("", 0), ("12", 12), ("1,234 Followers", 1234), ("5.6M", 5600000), ("1,2K", None)])
async def test_shared_count_parser_rejects_ambiguous_numbers(text, expected):
    assert _count(text) == expected
