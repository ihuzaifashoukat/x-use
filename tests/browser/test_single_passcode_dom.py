"""The current chat passcode gate has one overlay input, not four inputs.

The fixture copies the structure that the live gate renders: an open shadow
root with a title, a group named Passcode, one numeric input labelled
"Digit 1 of 4" without maxlength, and a Forgot passcode button. The gate
submits by itself after the fourth digit. The PIN in these tests is fake.
"""
import json

import pytest

from xuse.browser.errors import BrowserActionError, BrowserBlocked
from test_messaging_dom import app, native_browser  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="module")

INBOX = ('<main><section data-testid="dm-inbox-panel"><a href="/i/chat/fixture_A">Alice</a>'
         '<a href="/i/chat/fixture_B">Bob</a></section></main>')


def single_passcode_screen(*, valid=True, disabled=False, duplicate=False, redirect=False,
                           unknown_after=False, with_maxlength=False):
    """Sanitized mirror of the observed one-input open-shadow passcode gate."""
    field = ('<input type="text" inputmode="numeric" pattern="[0-9]*" autocomplete="off"'
             + (' maxlength="1"' if with_maxlength else '') + (' disabled' if disabled else '')
             + ' aria-label="Digit 1 of 4">')
    if duplicate:
        field += '<input type="text" inputmode="numeric" pattern="[0-9]*" autocomplete="off" aria-label="Digit 1 of 4">'
    content = ('<main><div data-testid="pin-title">Enter Passcode</div>'
               '<div>Your passcode is required to recover your encryption keys.</div>'
               '<div role="group" aria-label="Passcode" data-testid="pin-code-input-container">'
               '<div aria-hidden="true"><div></div><div></div><div></div><div></div></div>' + field + '</div>'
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
      let submitted=false;
      input.addEventListener('input',()=>{{
        if ({str(redirect).lower()} && input.value) history.replaceState(null,'','/i/chat/wrong-route');
        if (!submitted && input.value.length===4) {{
          submitted=true;
          document.documentElement.dataset.attempts='1';
          if ({str(valid).lower()} && input.value==='1234') setTimeout(()=>{{shadow.innerHTML={json.dumps(unlocked)};history.replaceState(null,'','/i/chat');}},80);
          else shadow.querySelector('#error').textContent='Incorrect passcode';
        }}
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
