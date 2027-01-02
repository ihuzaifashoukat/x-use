"""Native standalone posts select the innermost verified visible composer."""
import pytest

from xuse.browser.errors import BrowserActionError
from test_messaging_dom import app, native_browser  # noqa: F401
from test_post_dom import nested_reply_document
from test_quote_post_dom import quote_document

pytestmark = pytest.mark.asyncio(loop_scope="module")


def nested_post(*, hidden_outer=True, duplicate=False, human_draft=False, duplicate_textbox=False):
    outer = ' style="visibility:hidden"' if hidden_outer else ''
    inner = ' style="visibility:visible"' if hidden_outer else ''
    draft = "Human draft" if human_draft else ""
    return '''<div role="dialog" id="outer"''' + outer + '''>
      <div role="dialog" id="composer"''' + inner + '''>
        <div contenteditable="true" data-testid="tweetTextarea_0" id="text">''' + draft + '''</div>
        <button data-testid="tweetButton" disabled>Post</button>
      </div></div><script>
      const field=document.querySelector('#text');const button=document.querySelector('[data-testid=tweetButton]');
      field.addEventListener('input',()=>button.disabled=false);
      button.addEventListener('click',()=>{
        document.documentElement.dataset.sendClicks='1';document.documentElement.dataset.submittedText=field.innerText;
        document.querySelector('#outer').remove();const toast=document.createElement('div');toast.dataset.testid='toast';
        toast.innerHTML='Your post was sent <a href="/fixture/status/124">View</a>';document.body.append(toast);
      });
      ''' + ("document.body.append(document.querySelector('#outer').cloneNode(true));" if duplicate else "") + '''
      ''' + ("field.after(field.cloneNode(true));" if duplicate_textbox else "") + '''
      </script>'''


@pytest.mark.parametrize("hidden_outer", [True, False])
async def test_redirected_post_uses_visible_inner_composer_and_submits_once(app, hidden_outer):
    app.document("/compose/tweet", nested_post(hidden_outer=hidden_outer) +
                 "<script>history.replaceState({}, '', '/compose/post');</script>")
    result = await app.adapter.post("Reviewed standalone post")
    assert result["success"] and result["evidence"]["tweet_id"] == "124"
    assert await app.clicks() == 1
    assert await app.page.locator("html").get_attribute("data-submitted-text") == "Reviewed standalone post"


async def test_native_nonvisible_outer_matches_live_visibility_and_breaks_first_role_wait(app):
    body = nested_post(hidden_outer=False).replace(
        'id="outer"', 'id="outer" style="width:0;height:0"').replace(
        'id="composer"', 'id="composer" style="position:fixed;top:20px;left:20px;width:350px;min-height:150px"')
    app.document("/compose/tweet", body +
                 "<script>history.replaceState({}, '', '/compose/post');</script>")
    await app.page.goto("https://x.com/compose/tweet")
    roles = app.page.get_by_role("dialog")
    assert await roles.count() == 2
    assert [await roles.nth(index).is_visible() for index in range(2)] == [False, True]
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter._wait_visible(roles, timeout_ms=200)
    assert await app.page.locator("#text").inner_text() == ""
    assert await app.clicks() == 0


@pytest.mark.parametrize("option,reason", [("duplicate", "unsupported_dom"),
                                         ("duplicate_textbox", "unsupported_dom"),
                                         ("human_draft", "composer_not_empty")])
async def test_ambiguous_or_nonempty_standalone_composer_never_types_or_submits(app, option, reason):
    app.document("/compose/tweet", nested_post(**{option: True}))
    with pytest.raises(BrowserActionError, match=reason):
        await app.adapter.post("Reviewed standalone post")
    assert await app.clicks() == 0
    assert "Reviewed standalone post" not in await app.page.locator("body").inner_text()


async def test_standalone_post_route_change_after_typing_stops_before_policy_and_submit(app):
    app.document("/compose/tweet", nested_post() + '''<script>
      document.querySelector('#text').addEventListener('input',()=>history.replaceState({}, '', '/home'));
      </script>''')
    policy_checks = []
    app.adapter.action_validator = lambda: policy_checks.append(True)
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post("Reviewed standalone post")
    assert policy_checks == [] and await app.clicks() == 0


def redirect_while_waiting(app, script):
    """Run ``script`` once post() starts to wait for the composer, as X's late redirect does."""
    visible = app.adapter._visible_composer

    async def redirected():
        await app.page.evaluate(script)
        return await visible()
    app.adapter._visible_composer = redirected


LATE_COMPOSER = '<style id="pending">#outer{display:none}</style>'
SHOW_COMPOSER = "setTimeout(()=>document.querySelector('#pending').remove(),300);"


async def test_post_submits_once_when_the_composer_mounts_after_a_late_redirect(app):
    app.document("/compose/tweet", nested_post(hidden_outer=False) + LATE_COMPOSER)
    redirect_while_waiting(app, "()=>{history.replaceState({}, '', '/compose/post');" + SHOW_COMPOSER + "}")
    result = await app.adapter.post("Reviewed standalone post")
    assert result["success"] and result["evidence"]["tweet_id"] == "124"
    assert await app.clicks() == 1
    assert await app.page.locator("html").get_attribute("data-submitted-text") == "Reviewed standalone post"


@pytest.mark.parametrize("route", ["/home", "/compose/post?in_reply_to=123"])
async def test_post_never_types_in_a_composer_outside_the_compose_routes(app, route):
    app.document("/compose/tweet", nested_post(hidden_outer=False) + LATE_COMPOSER)
    redirect_while_waiting(app, "()=>{history.replaceState({}, '', '" + route + "');" + SHOW_COMPOSER + "}")
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post("Reviewed standalone post")
    assert await app.clicks() == 0
    assert await app.page.locator("#text").inner_text() == ""


OTHER_POST = {
    "reply": '<article data-testid="tweet"><a href="/person/status/123"><time>Earlier</time></a></article>',
    "quote": '<div role="link"><span>@person</span><time>Earlier</time><div data-testid="tweetText">The exact original post</div></div>',
    "framed_quote": '<div data-slot="embedded-tweet-frame"><article><div data-post-avatar></div>The exact original post</article></div>',
    "mention": '<div role="link">@person</div>',
    "link_card": '<div role="link">example.com<span>A page title</span><time hidden>Yesterday</time></div>',
}


def composer_with_late_post(kind):
    return nested_post() + "<template id='late'>" + OTHER_POST[kind] + """</template><script>
      history.replaceState({}, '', '/compose/post');
      document.querySelector('#text').addEventListener('input',()=>{
        const late=document.querySelector('#late');if(late)document.querySelector('#composer').append(late.content),late.remove();
      });</script>"""


@pytest.mark.parametrize("kind,text", [
    ("reply", "Version 3.4 released"), ("quote", "Version 3.4 released"), ("framed_quote", "Version 3.4 released"),
    ("reply", "Worth reading x.com/person/status/123"),
])
async def test_post_is_not_sent_when_another_post_appears_while_typing(app, kind, text):
    app.document("/compose/tweet", composer_with_late_post(kind))
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post(text)
    assert await app.clicks() == 0


@pytest.mark.parametrize("kind,text", [
    ("quote", "Worth reading x.com/person/status/123"), ("framed_quote", "Worth reading x.com/person/status/123"),
    ("mention", "Thanks @person"), ("link_card", "Docs at example.com"),
])
async def test_post_keeps_what_x_draws_for_its_own_text(app, kind, text):
    app.document("/compose/tweet", composer_with_late_post(kind))
    result = await app.adapter.post(text)
    assert result["success"] and await app.clicks() == 1


@pytest.mark.parametrize("kind", ["reply", "quote"])
async def test_post_never_types_in_a_composer_that_shows_another_post(app, kind):
    if kind == "reply":
        app.document("/compose/tweet", nested_reply_document(modal_route="/compose/post"))
        redirect_while_waiting(app, "()=>document.querySelector('#open-reply').click()")
    else:
        app.document("/compose/tweet", quote_document())
        redirect_while_waiting(app, "()=>{document.querySelector('#open-repost').click();document.querySelector('#quote-option').click()}")
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.post("Reviewed standalone post")
    assert await app.clicks() == 0
    assert "Reviewed standalone post" not in await app.page.locator("body").inner_text()
