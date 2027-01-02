"""What X's modern web app must prove before a write, at the click and after it."""
import pytest

from xuse.browser.errors import BrowserActionError
from test_messaging_dom import app, native_browser  # noqa: F401
from test_modern_post_dom import card, focal, modern
from test_modern_write_dom import (composer, dispatched_id, early_clicks, new_id, profile, reply_page, row, sent, served,
                                   server_markup, short_confirmation, toast)  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")
URL = "https://x.com/someuser/status/123"
REPLY_ROUTE = "/compose/post?in_reply_to=123"


def hook(body):
    return ("<script>(() => {const send=document.querySelector('#send'),"
            "box=document.querySelector('[role=dialog] textarea');" + body + "})()</script>")


async def unknown(app, text="Reviewed"):
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.post(text)
    assert await app.page.locator("html").get_attribute("data-send-clicks") in (None, "1")


@pytest.mark.parametrize("drift", [
    "history.replaceState({},'','/compose/post?in_reply_to=999')", "box.value='Rev'",
    "box.closest('form').insertAdjacentHTML('beforeend','<textarea></textarea>')"])
async def test_a_change_between_the_last_check_and_the_click_sends_nothing(app, drift):
    reply_page(app, composer("Reply", route=REPLY_ROUTE, toast=toast())
               + hook("send.onpointerdown=()=>{" + drift + "}"))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply(URL, "Reviewed")
    assert await app.clicks() == 0 and await sent(app) is None


async def test_a_reply_dialog_that_shows_another_post_never_submits(app):
    reply_page(app, composer("Reply", route=REPLY_ROUTE, toast=toast(), extra=focal("999", "other", "Other")))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply(URL, "Reviewed")
    assert await app.clicks() == 0


async def test_a_reply_dialog_may_show_its_own_target(app):
    reply_page(app, composer("Reply", route=REPLY_ROUTE, toast=toast(), extra=focal("123")))
    assert (await app.adapter.reply(URL, "Reviewed"))["evidence"]["tweet_id"] == await dispatched_id(app)


@pytest.mark.parametrize("extra", [
    '<div aria-label="Attachments"><button type="button">Remove image</button></div>',
    '<img alt="" src="blob:https://x.com/1" style="width:9px;height:9px">', focal("999", "other", "Other")])
async def test_a_composer_that_holds_other_content_never_submits(app, extra):
    modern(app, "/compose/tweet", composer(toast=toast(), extra=extra))
    with pytest.raises(BrowserActionError, match="composer_not_empty|unsupported_dom"):
        await app.adapter.post("Reviewed")
    assert await app.clicks() == 0 and await sent(app) is None


async def test_the_button_must_belong_to_the_form_that_holds_the_text(app):
    modern(app, "/compose/tweet", composer(toast=toast()).replace(
        '<button id="send"', '</form><form><input value="UNREVIEWED"><button id="send"'))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post("Reviewed")
    assert await app.clicks() == 0


async def test_a_sent_toast_that_appears_before_the_click_is_not_evidence(app):
    modern(app, "/compose/tweet", composer() + hook(
        "box.addEventListener('input',()=>document.body.insertAdjacentHTML('beforeend',`" + toast() + "`.replaceAll('NEW_ID',newId())))"))
    await unknown(app)


async def test_a_second_old_toast_is_not_evidence(app):
    modern(app, "/compose/tweet", composer() + toast("1") + toast("2") + hook(
        "box.addEventListener('input',()=>document.querySelectorAll('section a').forEach((a,n)=>a.href='/fixture/status/'+newId(n)));"
        "send.addEventListener('click',()=>document.querySelector('section').remove())"))
    await unknown(app)


@pytest.mark.parametrize("offset,handle", [(-3600, "fixture"), (3600, "fixture"), (0, "other")])
async def test_a_toast_for_an_old_future_or_foreign_post_is_not_evidence(app, offset, handle):
    modern(app, "/compose/tweet", composer(toast=toast(new_id(offset) if offset else "NEW_ID").replace("/fixture/", f"/{handle}/")))
    await unknown(app)


async def test_two_new_matching_cards_are_ambiguous(app):
    cards = card("FIRST", "fixture", "Reviewed") + card("SECOND", "fixture", "Reviewed")
    modern(app, "/compose/tweet", composer() + hook(
        "send.addEventListener('click',()=>document.querySelector('main').insertAdjacentHTML('beforeend',`" + cards +
        "`.replaceAll('FIRST',newId()).replaceAll('SECOND',newId(1))))"))
    await unknown(app)


@pytest.mark.parametrize("text,shown", [
    ("Read https://example.org spoiler", "Readily unrelated"),
    ("Read https://example.org spoiler", "Read example.org something else"),
    ("One\n\nTwo", "One Two"), ("https://example.org/one", "example.org/one")])
async def test_a_profile_post_with_other_text_never_confirms(app, text, shown):
    modern(app, "/compose/tweet", composer())
    served(app, "/fixture", lambda identifier: focal(identifier, "fixture", shown))
    await unknown(app, text)


@pytest.mark.parametrize("text,shown", [
    ("Read https://example.org/a/long/path now", "Read example.org/a/long… now"),
    ("Read https://www.example.org/a", "Read example.org/a"), ("Read https://example.org/a", "Read")])
async def test_a_profile_post_confirms_when_only_its_link_is_shortened(app, text, shown):
    modern(app, "/compose/tweet", composer())
    site = '<a href="https://t.co/x" aria-label="example.org Example page">From example.org</a>' if shown == "Read" else ""
    made = served(app, "/fixture", lambda identifier: focal(identifier, "fixture", shown, embedded=site))
    assert [(await app.adapter.post(text))["evidence"]["tweet_id"]] == made


async def test_a_post_made_just_before_the_submission_never_confirms_it(app):
    modern(app, "/compose/tweet", composer())
    modern(app, "/fixture", focal(new_id(-4), "fixture", "Reviewed"))
    await unknown(app)


@pytest.mark.parametrize("own", [[], ["fixture", "second"]])
async def test_the_profile_is_not_read_without_one_known_handle(app, own):
    app.adapter.account["self_handles"] = own
    modern(app, "/compose/tweet", composer())
    served(app, "/fixture", lambda identifier: focal(identifier, "fixture", "Reviewed"))
    await unknown(app)
    assert not any(path == "/fixture" for _, path, _ in app.requests)


async def test_a_profile_that_moves_elsewhere_never_confirms(app):
    modern(app, "/compose/tweet", composer())
    served(app, "/fixture", lambda identifier: "<script>history.replaceState({},'','/home')</script>" +
           focal(identifier, "fixture", "Reviewed"))
    await unknown(app)


async def test_a_failed_profile_read_keeps_the_outcome_unknown(app):
    modern(app, "/compose/tweet", composer())
    await unknown(app)


@pytest.mark.parametrize("below", [True, False])
async def test_a_reply_is_confirmed_only_below_its_target(app, below):
    path, loads = "/someuser/status/123", []
    reply_page(app, composer("Reply", route=REPLY_ROUTE))
    page = app.documents[path]

    def document():
        loads.append(new_id())
        if len(loads) == 1:
            return page
        own = card(loads[-1], "fixture", "Reviewed")
        return page.replace("</main>", own + "</main>", 1) if below else page.replace("<main>", "<main>" + own, 1)
    app.documents[path] = document
    if not below:
        with pytest.raises(BrowserActionError, match="outcome_unknown"):
            await app.adapter.reply(URL, "Reviewed")
        return
    result = await app.adapter.reply(URL, "Reviewed")
    assert result["evidence"]["tweet_id"] == loads[1] and result["evidence"]["reply_to"] == "123" and len(loads) == 2


async def test_a_reply_on_the_own_profile_is_not_proof_of_its_target(app):
    reply_page(app, composer("Reply", route=REPLY_ROUTE))
    for path in ("/fixture", "/fixture/with_replies"):
        served(app, path, lambda identifier: card(identifier, "fixture", "Reviewed", social="Replying to @someoneelse"))
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.reply(URL, "Reviewed")


@pytest.mark.parametrize("operation,name,state", [
    ("bookmark_tweet", "bookmark", {}), ("remove_bookmark", "bookmark", {"bookmarked": True}),
    ("unlike_tweet", "like", {"liked": True}), ("like", "like", {})])
async def test_every_toggle_waits_until_the_app_handles_it(app, operation, name, state):
    selector = f'[data-engagement-action="{name}"] button'
    modern(app, "/someuser/status/123", focal("123", **state) + server_markup(selector, live_after_ms=700))
    assert (await getattr(app.adapter, operation)(URL))["success"]
    assert await app.clicks() == 1 and await early_clicks(app) is None


async def test_a_fiber_without_handlers_is_not_live(app, monkeypatch):
    original = app.adapter._wait_live
    monkeypatch.setattr(app.adapter, "_wait_live", lambda control: original(control, timeout=0.3))
    modern(app, "/someuser/status/123", focal("123") + server_markup('[data-engagement-action="like"] button').replace(
        "let armed=false;", "let armed=false;node['__reactFiber$test']={};"))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.like(URL)
    assert await app.clicks() == 0 and await early_clicks(app) is None


@pytest.mark.parametrize("markup", [
    profile(label="Requested", extra='<button aria-label="Follow @alice" onclick="document.documentElement.dataset.sendClicks=1">x</button>'),
    profile(extra='<button aria-label="Following @alice">x</button>'), profile(label="Requested")])
async def test_follow_needs_one_clear_state_for_the_account(app, markup):
    modern(app, "/alice", markup)
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.follow("alice")
    assert await app.clicks() == 0


async def test_connections_leave_out_suggestions_and_repeats(app):
    suggestion = '<section aria-label="Who to follow"><h2>Who to follow</h2>' + row("mallory", label="Follow") + "</section>"
    modern(app, "/fixture/followers", "<div>" + row("alice", bio="t" * 12000) + row("alice") + row("bob") + "</div>" + suggestion)
    result = await app.adapter.get_profile_connections("fixture", "followers", 2)
    assert [item["handle"] for item in result["connections"]] == ["alice", "bob"]
    assert all(len(item["visible_text"]) <= 2000 for item in result["connections"])


async def test_connections_of_another_selected_tab_fail_closed(app):
    tab = '<div role="tablist"><a role="tab" aria-selected="true" href="/fixture/following">Following</a></div>'
    modern(app, "/fixture/followers", tab + "<div>" + row("alice") + row("bob") + "</div>")
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.get_profile_connections("fixture", "followers")


async def test_connections_read_a_list_of_pending_requests(app):
    modern(app, "/fixture/following", "<div>" + row("alice", label="Pending") + row("bob", label="Pending") + "</div>")
    result = await app.adapter.get_profile_connections("fixture", "following")
    assert [item["handle"] for item in result["connections"]] == ["alice", "bob"]


OLD_TOAST = '<div data-testid="toast">Your post was sent. <a href="/fixture/status/{}">View</a></div>'


@pytest.mark.parametrize("modern_layout", [True, False])
async def test_a_click_that_x_never_got_is_not_confirmed_by_a_late_message(app, modern_layout):
    late = "send.style.pointerEvents='none';setTimeout(()=>document.body.insertAdjacentHTML('beforeend',`" + OLD_TOAST.format("NEW_ID") + "`.replace('NEW_ID',newId())),500);"
    if modern_layout:
        modern(app, "/compose/tweet", composer() + hook("box.addEventListener('input',()=>{" + late + "})"))
    else:
        app.document("/compose/tweet", '''<div role="dialog"><div data-testid="tweetTextarea_0" role="textbox" contenteditable="true"></div>
          <button data-testid="tweetButton" id="send">Post</button></div><script>
          const send=document.querySelector('#send'), newId=()=>String((BigInt(Date.now())-1288834974657n)<<22n);
          send.addEventListener('click',()=>{document.documentElement.dataset.sendClicks='1'});
          document.querySelector('[contenteditable]').addEventListener('input',()=>{''' + late + "});</script>")
    app.adapter.action_confirmation_timeout_ms = 2500
    await unknown(app)
    assert await app.clicks() == 0


async def test_a_message_that_appears_as_the_mouse_goes_down_is_not_evidence(app):
    modern(app, "/compose/tweet", composer() + hook(
        "send.onpointerdown=()=>document.body.insertAdjacentHTML('beforeend',`" + toast() + "`.replaceAll('NEW_ID',newId()))"))
    await unknown(app)


async def test_two_receipts_stay_ambiguous_after_one_disappears(app):
    both = toast("FIRST") + toast("SECOND")
    modern(app, "/compose/tweet", composer() + hook(
        "send.addEventListener('click',()=>{document.body.insertAdjacentHTML('beforeend',`" + both +
        "`.replaceAll('FIRST',newId()).replaceAll('SECOND',newId(1)));setTimeout(()=>document.querySelector('section').remove(),350)})"))
    app.adapter.action_confirmation_timeout_ms = 1500
    await unknown(app)


@pytest.mark.parametrize("menu", ["nav button:not([hidden])", "#legacy"])
async def test_another_signed_in_account_is_refused_before_typing(app, menu):
    extra = '<button id="legacy" data-testid="SideNav_AccountSwitcher_Button">Me</button>'
    modern(app, "/compose/tweet", composer(toast=toast()) + extra +
           f"<script>document.querySelector('{menu}').innerText='Other @other'</script>")
    with pytest.raises(BrowserActionError, match="ownership_unverified"):
        await app.adapter.post("Reviewed")
    assert await app.clicks() == 0 and await sent(app) is None


async def test_a_receipt_without_the_author_is_checked_on_the_profile(app):
    modern(app, "/compose/tweet", composer(toast=toast().replace("/fixture/status", "/i/web/status")))
    served(app, "/fixture", lambda identifier: focal(identifier, "fixture", "Something else"))
    await unknown(app)


@pytest.mark.parametrize("change", [
    "box.closest('[role=dialog]').querySelector('form').insertAdjacentHTML('beforeend',`" + focal("999", "other", "Other") + "`)",
    "box.closest('form').insertAdjacentHTML('beforeend','<div aria-label=\"Attachments\">photo</div>')",
    "document.body.insertAdjacentHTML('beforeend','<form id=\"elsewhere\"></form>');send.setAttribute('form','elsewhere')"])
@pytest.mark.parametrize("when", ["send.onpointerdown=()=>{%s}", "box.addEventListener('input',()=>{%s},{once:true})"])
async def test_content_added_after_the_first_check_sends_nothing(app, change, when):
    reply_page(app, composer("Reply", route=REPLY_ROUTE, toast=toast()) + hook(when % change))
    with pytest.raises(BrowserActionError, match="tweet_not_found|unsupported_dom"):
        await app.adapter.reply(URL, "Reviewed")
    assert await app.clicks() == 0


async def test_a_scripted_click_elsewhere_does_not_use_up_the_last_check(app):
    reply_page(app, composer("Reply", route=REPLY_ROUTE, toast=toast()) + hook(
        "send.onpointerdown=()=>{document.body.click();history.replaceState({},'','/compose/post?in_reply_to=999')}"))
    with pytest.raises(BrowserActionError, match="tweet_not_found"):
        await app.adapter.reply(URL, "Reviewed")
    assert await app.clicks() == 0


@pytest.mark.parametrize("shown", ["Read other.net/a", "Read"])
async def test_another_or_unproven_final_link_never_confirms(app, shown):
    modern(app, "/compose/tweet", composer())
    served(app, "/fixture", lambda identifier: focal(identifier, "fixture", shown))
    await unknown(app, "Read https://example.org/a")


@pytest.mark.parametrize("between,social", [(True, ""), (False, "Replying to @someoneelse")])
async def test_a_reply_to_another_post_below_the_target_never_confirms(app, between, social):
    path, loads = "/someuser/status/123", []
    reply_page(app, composer("Reply", route=REPLY_ROUTE))
    page = app.documents[path]

    def document():
        loads.append(new_id())
        below = (card("456", "other", "Another reply") if between else "") + card(loads[-1], "fixture", "Reviewed", social=social)
        return page if len(loads) == 1 else page.replace("</main>", below + "</main>", 1)
    app.documents[path] = document
    with pytest.raises(BrowserActionError, match="outcome_unknown"):
        await app.adapter.reply(URL, "Reviewed")


async def test_connections_leave_out_suggestions_under_a_plain_heading(app):
    modern(app, "/fixture/followers", "<div>" + row("alice") + "</div><div><h2>Who to follow</h2>" + row("bob", label="Follow") + "</div>")
    result = await app.adapter.get_profile_connections("fixture", "followers")
    assert [item["handle"] for item in result["connections"]] == ["alice"]
