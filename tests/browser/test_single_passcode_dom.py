"""The current chat passcode gate has one overlay input, not four inputs.

The fixture copies the structure that the live gate renders: an open shadow
root with a title, a group named Passcode, one numeric input without maxlength,
and a Forgot passcode button. The live gate clears the input after each digit,
moves its label from "Digit 1 of 4" to the next one and submits by itself after
the fourth. The PIN in these tests is fake.
"""
import json

import pytest

from xuse.browser.errors import BrowserActionError, BrowserBlocked
from test_messaging_dom import app, native_browser  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")

INBOX = ('<main><section data-testid="dm-inbox-panel"><a href="/i/chat/fixture_A">Alice</a>'
         '<a href="/i/chat/fixture_B">Bob</a></section></main>')


def single_passcode_screen(*, valid=True, disabled=False, duplicate=False, redirect=False,
                           unknown_after=False, with_maxlength=False, label="Digit 1 of 4", extra="", on_digit="", on_submit=""):
    """Sanitized mirror of the observed one-input open-shadow passcode gate."""
    field = ('<input type="text" inputmode="numeric" pattern="[0-9]*" autocomplete="off"'
             + (' maxlength="1"' if with_maxlength else '') + (' disabled' if disabled else '')
             + f' aria-label="{label}">')
    if duplicate:
        field += '<input type="text" inputmode="numeric" pattern="[0-9]*" autocomplete="off" aria-label="Digit 1 of 4">'
    content = ('<main><div data-testid="pin-title">Enter Passcode</div>'
               '<div>Your passcode is required to recover your encryption keys.</div>'
               '<div role="group" aria-label="Passcode" data-testid="pin-code-input-container">'
               '<div aria-hidden="true"><div></div><div></div><div></div><div></div></div>' + field + '</div>' + extra +
               '<span aria-live="polite">Digit 1 of 4</span>'
               '<button id="forgot" data-testid="pin-forgot-pin">Forgot passcode</button>'
               '<p role="alert" id="error"></p></main>')
    unlocked = '<main>Unknown unlocked UI</main>' if unknown_after else INBOX
    return ('<input id="unrelated" aria-label="Search" value="Human search"><div id="embed"></div>' + f'''<script>
      const shadow=document.querySelector('#embed').attachShadow({{mode:'open'}});
      shadow.innerHTML={json.dumps(content)};
      const input=shadow.querySelector('input');
      document.documentElement.dataset.attempts='0';
      document.documentElement.dataset.forgotClicks='0';
      document.documentElement.dataset.enterKeys='0';
      shadow.querySelector('#forgot').onclick=()=>document.documentElement.dataset.forgotClicks='1';
      shadow.addEventListener('keydown',event=>{{if(event.key==='Enter')document.documentElement.dataset.enterKeys='1';}});
      let typed='';
      const fail=text=>{{shadow.querySelector('#error').textContent=text;}};
      input.addEventListener('input',()=>{{
        if (!input.value) return;
        if ({str(redirect).lower()}) history.replaceState(null,'','/i/chat/wrong-route');
        typed+=input.value;input.value='';
        input.setAttribute('aria-label',`Digit ${{Math.min(typed.length+1,4)}} of 4`);
        {on_digit}
        if (typed.length<4) return;
        document.documentElement.dataset.attempts=String(+document.documentElement.dataset.attempts+1);
        const right={str(valid).lower()} && typed==='1234';typed='';
        input.setAttribute('aria-label','Digit 1 of 4');
        {on_submit}
        if (right) setTimeout(()=>{{shadow.innerHTML={json.dumps(unlocked)};history.replaceState(null,'','/i/chat');}},80);
        else fail('Incorrect passcode');
      }});
      </script>''')


async def attempts(app):
    return await app.page.locator("html").get_attribute("data-attempts")


async def test_single_input_gate_is_typed_once_and_submits_by_itself(app):
    app.document("/i/chat/pin/recovery", single_passcode_screen())
    await app.page.goto("https://x.com/i/chat/pin/recovery?from=%2Fi%2Fchat")
    result = await app.adapter.unlock_messages("1234")
    assert result["success"] and result["status"] == "confirmed"
    assert await attempts(app) == "1"
    assert await app.page.locator("html").get_attribute("data-forgot-clicks") == "0"
    assert await app.page.locator("html").get_attribute("data-enter-keys") == "0"
    assert await app.page.locator("#unrelated").input_value() == "Human search"


async def test_get_inbox_reports_pin_required_on_the_single_input_gate(app):
    # A locked inbox opens at /i/chat and the app moves the route to the recovery gate.
    app.document("/i/chat", single_passcode_screen()
                 + '<script>history.replaceState(null,"","/i/chat/pin/recovery?from=%2Fi%2Fchat");</script>')
    with pytest.raises(BrowserBlocked) as caught:
        await app.adapter.get_inbox()
    assert caught.value.reason == "pin_required"
    assert await attempts(app) == "0"


@pytest.mark.parametrize("options,reason,count", [
    ({"valid": False}, "unlock_failed", "1"),
    ({"disabled": True}, "unlock_failed", "0"),
    ({"duplicate": True}, "unsupported_dom", "0"),
    ({"redirect": True}, "unlock_failed", "0"),
    ({"unknown_after": True}, "unlock_failed", "1"),
])
async def test_single_input_gate_errors_do_not_retry_or_claim_success(app, options, reason, count):
    app.document("/i/chat/pin/recovery", single_passcode_screen(**options))
    await app.page.goto("https://x.com/i/chat/pin/recovery?from=%2Fi%2Fchat")
    with pytest.raises(BrowserActionError) as caught:
        await app.adapter.unlock_messages("1234")
    assert caught.value.reason == reason
    assert await attempts(app) == count
    assert await app.page.locator("html").get_attribute("data-forgot-clicks") == "0"
    assert await app.page.locator("html").get_attribute("data-enter-keys") == "0"
    assert await app.page.locator("#unrelated").input_value() == "Human search"
    assert await app.page.locator("#embed input").evaluate_all("inputs=>inputs.every(input=>input.value==='')")


async def test_single_input_gate_requires_a_four_digit_pin(app):
    app.document("/i/chat/pin/recovery", single_passcode_screen())
    await app.page.goto("https://x.com/i/chat/pin/recovery")
    with pytest.raises(BrowserActionError) as caught:
        await app.adapter.unlock_messages("123456")
    assert caught.value.reason == "unsupported_dom"
    assert await attempts(app) == "0"
    assert await app.page.locator("#embed input").evaluate_all("inputs=>inputs.every(input=>input.value==='')")


async def test_single_input_gate_needs_the_recovery_route(app):
    app.document("/i/chat", single_passcode_screen())
    await app.page.goto("https://x.com/i/chat")
    with pytest.raises(BrowserActionError) as caught:
        await app.adapter.unlock_messages("1234")
    assert caught.value.reason == "unsupported_dom"
    assert await attempts(app) == "0"


async def test_an_old_input_with_maxlength_is_not_the_single_gate(app):
    # A lone input with maxlength 1 is a partly mounted four-input gate. It never receives a digit.
    app.document("/i/chat/pin/recovery", single_passcode_screen(with_maxlength=True))
    await app.page.goto("https://x.com/i/chat/pin/recovery")
    with pytest.raises(BrowserActionError) as caught:
        await app.adapter.unlock_messages("1234")
    assert caught.value.reason == "unsupported_dom"
    assert await attempts(app) == "0"
    assert await app.page.locator("#embed input").evaluate_all("inputs=>inputs.every(input=>input.value==='')")


async def refuse(app, reason, count="0", **options):
    app.document("/i/chat/pin/recovery", single_passcode_screen(**options))
    await app.page.goto("https://x.com/i/chat/pin/recovery")
    with pytest.raises(BrowserActionError) as caught:
        await app.adapter.unlock_messages("1234")
    assert caught.value.reason == reason and await attempts(app) == count
    assert await app.page.locator("#unrelated").input_value() == "Human search"
    assert await app.page.locator("#embed input").evaluate_all("inputs=>inputs.every(input=>input.value==='')")


async def test_digits_go_to_the_gate_when_the_page_moves_the_focus(app):
    app.document("/i/chat/pin/recovery", single_passcode_screen() + """<script>
      document.querySelector('#embed').shadowRoot.querySelector('input').addEventListener('focus',()=>document.querySelector('#unrelated').focus());
      </script>""")
    await app.page.goto("https://x.com/i/chat/pin/recovery")
    assert (await app.adapter.unlock_messages("1234"))["status"] == "confirmed"
    assert await app.page.locator("#unrelated").input_value() == "Human search" and await attempts(app) == "1"


@pytest.mark.parametrize("on_digit", [
    "input.replaceWith(input.cloneNode(true));", "input.type='password';", "input.setAttribute('aria-label','Digit 1 of 6');",
    "fail('Too many attempts. Try again later.');", "fail('Incorrect passcode');", "input.value='7';",
    "input.disabled=true;", "input.readOnly=true;",
    "input.insertAdjacentHTML('afterend','<input type=\"text\" inputmode=\"numeric\" maxlength=\"1\" pattern=\"[0-9]*\" aria-label=\"Digit 2 of 4\">');"])
async def test_an_unexpected_change_after_a_digit_stops_before_the_next(app, on_digit):
    await refuse(app, "unlock_failed", on_digit=on_digit)


@pytest.mark.parametrize("label", ["Digit 1 of 6", "Digit 1 of 2", "Digit"])
async def test_a_gate_with_another_length_gets_no_digit(app, label):
    await refuse(app, "unsupported_dom", label=label)


async def test_both_gate_styles_at_once_get_no_digit(app):
    old = ('<input type="text" inputmode="numeric" maxlength="1" pattern="[0-9]*" aria-label="Digit 1 of 4">')
    await refuse(app, "unsupported_dom", extra=old)


@pytest.mark.parametrize("gone", ["input.style.display='none';", "input.disabled=true;"])
async def test_a_failed_unlock_leaves_no_digit_in_a_hidden_or_disabled_input(app, gone):
    await refuse(app, "unlock_failed", "1", valid=False, on_submit="input.value='1234';" + gone)


async def test_an_inbox_that_shows_before_the_gate_route_ends_is_not_an_unlock(app):
    inbox = json.dumps(INBOX)
    await refuse(app, "unlock_failed", "1", on_submit=f"shadow.innerHTML={inbox};return;")


OLD_GATES = {
    "standard": '<input type="password" inputmode="numeric" autocomplete="off"><button type="button">Unlock</button>',
    "segmented": "".join(f'<input type="text" inputmode="numeric" maxlength="1" pattern="[0-9]*" aria-label="Digit {n} of 4">' for n in range(1, 5)),
}


@pytest.mark.parametrize("gate", list(OLD_GATES))
async def test_older_gates_keep_no_digit_when_the_page_redraws_them(app, gate):
    path = "/i/chat/pin/recovery" if gate == "segmented" else "/i/chat"
    app.document(path, '<input id="unrelated" aria-label="Search" value="Human search"><main><div>Enter Passcode</div><div id="gate">' + OLD_GATES[gate] + """</div></main><script>
      document.querySelector('#gate').addEventListener('input', event => {
        const copy = event.target.cloneNode(true); copy.value = event.target.value; event.target.replaceWith(copy); });
      </script>""")
    await app.page.goto("https://x.com" + path)
    with pytest.raises(BrowserActionError, match="unlock_failed"):
        await app.adapter.unlock_messages("1234")
    assert await app.page.locator("#gate input").evaluate_all("inputs => inputs.every(input => input.value === '')")
    assert await app.page.locator("#unrelated").input_value() == "Human search"


@pytest.mark.parametrize("gate", list(OLD_GATES))
async def test_older_gates_never_give_a_digit_to_the_focused_field(app, gate):
    path = "/i/chat/pin/recovery" if gate == "segmented" else "/i/chat"
    app.document(path, '<input id="unrelated" aria-label="Search"><main><div>Enter Passcode</div><div id="gate">' + OLD_GATES[gate] + """</div></main><script>
      document.querySelector('#gate').addEventListener('focusin', event => {
        if (event.target.matches('input')) document.querySelector('#unrelated').focus(); });
      </script>""")
    await app.page.goto("https://x.com" + path)
    with pytest.raises(BrowserActionError, match="unlock_failed"):
        await app.adapter.unlock_messages("1234")
    assert await app.page.locator("#unrelated").input_value() == ""
