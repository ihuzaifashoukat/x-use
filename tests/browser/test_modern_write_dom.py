"""Posts, replies, follows and connections on X's modern web app (issue #51).

Markup mirrors signed-in views of the modern app (data-app-version 250240a6,
January 2027) with names, ids and text replaced. No test here contacts X.
"""
import time

import pytest

from xuse.browser.errors import BrowserActionError
from test_messaging_dom import app, native_browser  # noqa: F401
from test_modern_post_dom import focal, modern

pytestmark = pytest.mark.asyncio(loop_scope="module")


def new_id(offset=0):
    return str((int((time.time() + offset) * 1000) - 1288834974657) << 22)


def served(app, path, build):
    """Serve a page whose post gets its ID when the page loads, as on X. Return the IDs."""
    identifiers = []

    def document():
        identifiers.append(new_id())
        modern(app, path, build(identifiers[-1]))
        body, app.documents[path] = app.documents[path], document
        return body
    app.documents[path] = document
    return identifiers


async def dispatched_id(app):
    """The ID that the composer gave to the post at the click."""
    return await app.page.locator("html").get_attribute("data-new-id")


@pytest.fixture(autouse=True)
def short_confirmation(app):
    app.adapter.account["self_handles"] = ["fixture"]
    app.adapter.action_confirmation_timeout_ms = 600


def composer(kind="Post", *, draft="", route="/compose/post", toast="", stays_disabled=False, extra=""):
    """The composer dialog: a form with one textarea and an exact Post or Reply button."""
    return f'''<div role="dialog" data-slot="xds-modal-surface"><button aria-label="Close" type="button"></button>
      <form onsubmit="return false"><textarea aria-label="What's happening?">{draft}</textarea>{extra}
      <button aria-label="Add poll" type="button"></button><button aria-label="Schedule post" type="button"></button>
      <button id="send" type="button" disabled><span>{kind}</span></button></form></div>
      <script>(() => {{
      window.newId=(offset=0)=>String((BigInt(Date.now()+offset*1000)-1288834974657n)<<22n);
      history.replaceState({{}}, '', '{route}');
      const box=document.querySelector('[role=dialog] textarea'), send=document.querySelector('#send');
      box.addEventListener('input',()=>{{send.disabled={str(stays_disabled).lower()} || !box.value}});
      send.addEventListener('click',()=>{{
        const root=document.documentElement.dataset;
        root.sendClicks=String(+(root.sendClicks||0)+1);root.submittedText=box.value;
        document.querySelector('[role=dialog]').remove();
        document.body.insertAdjacentHTML('beforeend',`{toast}`.replaceAll('NEW_ID',root.newId=newId()));
      }});}})()</script>'''


def toast(identifier="NEW_ID"):
    return ('<section aria-label="Notifications alt+T"><ol><li data-sonner-toast>Your post was sent. '
            f'<a href="/fixture/status/{identifier}">View</a></li></ol></section>')


def reply_page(app, dialog, *, target="123"):
    escaped = dialog.replace("\\", "\\\\").replace("`", "\\`").replace("${", "\\${").replace("</script>", "<\\/script>")
    modern(app, f"/someuser/status/{target}", focal(target) + '''<form><textarea aria-label="Post your reply"></textarea>
      <button type="button" disabled>Reply</button></form><script>
      document.querySelector('[data-engagement-action=reply] button').onclick=()=>{
        const holder=document.createElement('div');holder.innerHTML=`''' + escaped + '''`;document.body.append(holder);
        for (const old of holder.querySelectorAll('script')) {
          const fresh=document.createElement('script');fresh.textContent=old.textContent;old.replaceWith(fresh);}
      };</script>''')


async def sent(app):
    return await app.page.locator("html").get_attribute("data-submitted-text")


async def test_post_submits_once_and_reads_the_new_permalink_from_the_toast(app):
    modern(app, "/compose/tweet", composer(toast=toast()))
    result = await app.adapter.post("Reviewed post\nsecond line")
    assert result["success"] and result["evidence"]["tweet_id"] == await dispatched_id(app)
    assert await app.clicks() == 1 and await sent(app) == "Reviewed post\nsecond line"


async def test_post_without_a_toast_is_confirmed_once_on_the_own_profile(app):
    modern(app, "/compose/tweet", composer())
    made = served(app, "/fixture", lambda identifier: focal("77", "fixture", "An older post") +
                  focal(identifier, "fixture", "Reviewed post"))
    result = await app.adapter.post("Reviewed post")
    assert [result["evidence"]["tweet_id"]] == made
    assert result["evidence"]["observed"] == "own_profile_new_post_and_text"


@pytest.mark.parametrize("offset,handle,text", [
    (-3600, "fixture", "Reviewed post"), (0, "someone", "Reviewed post"), (0, "fixture", "Different")])
async def test_an_old_foreign_or_different_post_never_confirms_a_submission(app, offset, handle, text):
    modern(app, "/compose/tweet", composer())
    served(app, "/fixture", lambda identifier: focal(new_id(offset) if offset else identifier, handle, text))
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.post("Reviewed post")


@pytest.mark.parametrize("options,reason", [
    ({"draft": "Human draft"}, "composer_not_empty"), ({"route": "/home"}, "unsupported_dom"),
    ({"extra": "<textarea></textarea>"}, "unsupported_dom"), ({"kind": "Reply"}, "unsupported_dom")])
async def test_an_unexpected_composer_never_submits(app, options, reason):
    modern(app, "/compose/tweet", composer(**options))
    with pytest.raises(BrowserActionError, match=reason):
        await app.adapter.post("Reviewed post")
    assert await app.clicks() == 0


async def test_media_on_the_modern_composer_stops_before_upload(app, tmp_path):
    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
    modern(app, "/compose/tweet", composer())
    with pytest.raises(BrowserActionError):
        await app.adapter.post("Reviewed post", media=[str(image)])
    assert await app.clicks() == 0


async def test_reply_uses_the_dialog_bound_to_the_exact_target(app):
    reply_page(app, composer("Reply", route="/compose/post?in_reply_to=123", toast=toast()))
    result = await app.adapter.reply("https://x.com/someuser/status/123", "Reviewed reply")
    assert result["evidence"]["tweet_id"] == await dispatched_id(app) and result["evidence"]["reply_to"] == "123"
    assert await app.clicks() == 1 and await sent(app) == "Reviewed reply"


@pytest.mark.parametrize("route", ["/compose/post?in_reply_to=999", "/compose/post", "/someuser/status/123"])
async def test_reply_without_proof_of_the_target_never_submits(app, route):
    reply_page(app, composer("Reply", route=route, toast=toast()))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply("https://x.com/someuser/status/123", "Reviewed reply")
    assert await app.clicks() == 0


def profile(handle="alice", label="Follow", *, flips=True, shown=None, extra=""):
    flip = ("this.setAttribute('aria-label','Unfollow @" + (shown or handle) + "');" if flips else "")
    return f'''<div><span><h1 dir="auto">Alice A</h1><span><span dir="ltr">@{shown or handle}</span></span></span>
      <div dir="auto"><span>Bio</span></div><a href="/{handle}/following"><span>42</span></a>
      <button aria-label="Turn on post notifications" type="button"></button>
      <button aria-label="{label} @{shown or handle}" type="button" onclick="{flip}document.documentElement.dataset.sendClicks='1'">x</button>
      {extra}</div></main><aside><button aria-label="Follow @bob" type="button"
      onclick="document.documentElement.dataset.sendClicks='bob'">Follow</button></aside><main hidden>'''


@pytest.mark.parametrize("label", ["Follow", "Follow back"])
async def test_follow_clicks_only_the_named_account(app, label):
    modern(app, "/alice", profile(label=label, shown="Alice"))
    result = await app.adapter.follow("alice")
    assert result["success"] and result["status"] == "confirmed" and await app.clicks() == 1


@pytest.mark.parametrize("label", ["Unfollow", "Following"])
async def test_follow_reports_an_account_already_followed_without_a_click(app, label):
    modern(app, "/alice", profile(label=label))
    assert (await app.adapter.follow("alice"))["status"] == "already_done"
    assert await app.clicks() == 0


async def test_follow_without_a_confirmed_state_is_unknown(app, monkeypatch):
    modern(app, "/alice", profile(flips=False))
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.follow("alice")


def server_markup(selector, *, live_after_ms=None):
    """Mark the page as the real app. Its controls do nothing until React attaches."""
    attach = "" if live_after_ms is None else f"setTimeout(()=>{{armed=true;node['__reactProps$test']={{}};}},{live_after_ms});"
    return f'''<script>(() => {{document.documentElement.dataset.appVersion='test';
      const node=document.querySelector(`{selector}`);let armed=false;{attach}
      node.addEventListener('click',event=>{{if(!armed){{event.stopImmediatePropagation();
        document.documentElement.dataset.earlyClicks='1';}}}},true);}})()</script>'''


async def early_clicks(app):
    return await app.page.locator("html").get_attribute("data-early-clicks")


FOLLOW_ALICE = '[aria-label="Follow @alice"]'


async def test_follow_waits_until_the_app_handles_the_button(app):
    modern(app, "/alice", profile(extra=server_markup(FOLLOW_ALICE, live_after_ms=700)))
    assert (await app.adapter.follow("alice"))["status"] == "confirmed"
    assert await app.clicks() == 1 and await early_clicks(app) is None


async def test_a_control_that_never_becomes_live_is_not_clicked(app, monkeypatch):
    original = app.adapter._wait_live
    monkeypatch.setattr(app.adapter, "_wait_live", lambda control: original(control, timeout=0.3))
    modern(app, "/alice", profile(extra=server_markup(FOLLOW_ALICE)))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.follow("alice")
    assert await app.clicks() == 0 and await early_clicks(app) is None


async def test_follow_on_another_profile_never_clicks(app):
    modern(app, "/alice", profile(label="Follow").replace('<span dir="ltr">@alice', '<span dir="ltr">@mallory'))
    with pytest.raises(BrowserActionError, match="profile_mismatch"):
        await app.adapter.follow("alice")
    assert await app.clicks() == 0


def row(handle, *, label="Follow back", bio=""):
    return f'''<div class="row"><a href="/{handle}"><img alt="@{handle}"></a><div><a href="/{handle}"><div>Name {handle}</div></a>
      <span><a href="/{handle}"><span>@{handle}</span></a></span><div>Follows you</div>
      <span><button aria-label="{label} @{handle}" type="button">x</button></span><p>{bio}</p></div></div>'''


async def test_connections_read_one_row_per_named_button(app):
    tabs = '<div role="tablist"><a role="tab" href="/fixture/followers">Followers</a></div>'
    modern(app, "/fixture/followers", tabs + "<div>" + row("alice", bio='Works with <a href="/carol">@carol</a>') +
           row("bob", label="Unfollow") + "</div></main><aside>" + row("dave") + "</aside><main hidden>")
    result = await app.adapter.get_profile_connections("fixture", "followers")
    assert [item["handle"] for item in result["connections"]] == ["alice", "bob"]
    assert "@carol" in result["connections"][0]["visible_text"] and "bob" not in result["connections"][0]["visible_text"]
