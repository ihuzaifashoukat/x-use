"""Single-attempt controls tied to exact rendered targets and observed outcomes.

Menu variants are deliberately narrow. Missing controls mean unavailable, not
permission to use private APIs or act on a nearby post/conversation.
"""
import asyncio
import re
from contextlib import asynccontextmanager

from .errors import BrowserActionError, BrowserBlocked
from .messaging import (
    _CONVERSATION,
    _HEADER,
    _REQUEST_PROMPT,
    _normalize_testid,
    _safe_dom_errors as safe,
    conversation_url,
)

# Non-interactive drop/overlay layers observed covering the chat panel on X.
_KNOWN_NON_INTERACTIVE_OVERLAYS = frozenset({
    'dm-file-drop-overlay',
    'xchatEmbedOverlays',
})
# Persistent page chrome outside the conversation panel that can overlap the
# request prompt at the bottom of narrow/mobile viewports.
_KNOWN_CHROME_OBSTRUCTIONS = frozenset({
    'BottomBar',
    'bottomBar',
})
_INTERCEPT_TESTID_RE = re.compile(r'data-testid="([^"]{1,120})"')


def _classify_click_error(exc):
    """Extract only an allowlisted blocker class and optional normalized testid."""
    text = str(exc) or ''
    if 'intercepts pointer events' in text:
        intercept_testid = None
        for line in text.splitlines():
            if 'intercepts pointer events' in line:
                match = _INTERCEPT_TESTID_RE.search(line)
                if match:
                    intercept_testid = _normalize_testid(match.group(1))
                break
        return 'intercepted', intercept_testid
    if 'element is not stable' in text:
        return 'not_stable', None
    if 'outside of the viewport' in text:
        return 'outside_viewport', None
    if 'element is not visible' in text:
        return 'not_visible', None
    if 'element is not enabled' in text:
        return 'not_enabled', None
    return 'other', None


async def _hit_test_element(locator):
    """Inspect the topmost element at the locator's center (piercing open shadow DOM)."""
    try:
        info = await locator.evaluate(
            """el => {
              const rect = el.getBoundingClientRect();
              const x = rect.left + rect.width / 2;
              const y = rect.top + rect.height / 2;
              const inViewport = rect.width > 0 && rect.height > 0 &&
                x >= 0 && y >= 0 && x <= window.innerWidth && y <= window.innerHeight;
              let hit = document.elementFromPoint(x, y);
              while (hit && hit.shadowRoot && typeof hit.shadowRoot.elementFromPoint === 'function') {
                const inner = hit.shadowRoot.elementFromPoint(x, y);
                if (!inner || inner === hit) break;
                hit = inner;
              }
              const insideButton = !!(hit && (hit === el || el.contains(hit)));
              const chromeNode = hit ? hit.closest?.('[data-testid="BottomBar"], [data-testid="bottomBar"]') : null;
              const tidNode = hit ? (hit.hasAttribute('data-testid') ? hit : hit.closest?.('[data-testid]')) : null;
              const hitTestid = chromeNode ? chromeNode.getAttribute('data-testid') : (tidNode ? tidNode.getAttribute('data-testid') : null);
              const hitTag = hit ? hit.tagName.toLowerCase() : null;
              const hitInDialogOrMenu = !!(hit && hit.closest?.('[role="dialog"], [role="alertdialog"], [role="menu"]'));
              const hitInConversation = !!(hit && hit.closest?.(
                '[data-testid="dm-conversation-panel"], [data-testid="DMConversationView"], [data-testid="chatConversation"]'
              ));
              const hitInteractive = !!(hit && !insideButton && hit.closest?.(
                'button, a[href], input, textarea, select, [role="button"], [role="dialog"], [role="alertdialog"], [role="menu"]'
              ));
              return { in_viewport: inViewport, inside_button: insideButton,
                       hit_testid: hitTestid, hit_tag: hitTag,
                       hit_in_chrome: !!(chromeNode && !hitInConversation && !hitInDialogOrMenu),
                       hit_interactive: hitInteractive };
            }"""
        )
        if isinstance(info, dict):
            info['hit_testid'] = _normalize_testid(info.get('hit_testid'))
            return info
    except Exception:
        pass
    return {}


class ControlsMixin:
    async def _control_one(self, locator, reason='unsupported_dom', *, check='control_one',
                           root=None, expected=None, expected_handle=None, include_folder=True):
        count = await locator.count()
        visible = await locator.is_visible() if count == 1 else False
        if count != 1 or not visible:
            if reason in ('unsupported_dom', 'conversation_mismatch'):
                raise await self._dom_error(
                    reason, check, root=root, expected=expected, expected_handle=expected_handle,
                    include_folder=include_folder, count=count, visible=visible if count == 1 else None,
                )
            raise BrowserActionError(reason)
        return locator

    async def _control_observe(self, predicate, *, on_timeout=None):
        deadline = asyncio.get_running_loop().time() + self.action_confirmation_timeout_ms / 1000
        while True:
            await self.check_blocked()
            if await predicate():
                return
            if asyncio.get_running_loop().time() >= deadline:
                detail = await on_timeout() if on_timeout is not None else ''
                raise BrowserActionError('outcome_unknown', detail=detail)
            await asyncio.sleep(.1)

    async def _accept_detail(self, check, *, scope=None, expected=None, expected_id=None, **fields):
        extra = dict(fields)
        prompt_controls = []
        dialog_controls = []
        target_scope = scope
        try:
            if target_scope is None:
                roots = await self._visible(self.page.locator(_CONVERSATION))
                target_scope = roots[0] if len(roots) == 1 else self.page
            prompts = await self._visible(target_scope.locator(_REQUEST_PROMPT))
            if prompts:
                prompt_controls = await self._allowlisted_controls(prompts[0])
            else:
                prompt_controls = await self._allowlisted_controls(target_scope)
            dialogs = await self._visible(self.page.locator('[role="dialog"], [role="alertdialog"]'))
            extra.setdefault('dialog_count', len(dialogs))
            for dialog in dialogs[:2]:
                dialog_controls.extend(await self._allowlisted_controls(dialog))
        except Exception:
            pass
        if prompt_controls:
            extra['prompt_controls'] = prompt_controls
        if dialog_controls:
            extra['dialog_controls'] = dialog_controls
        testids = await self._root_testids(target_scope, limit=20, include_dialogs=True)
        if testids:
            extra['testids'] = testids
        return await self._dom_detail(
            check,
            root=target_scope,
            expected=expected,
            expected_id=expected_id,
            include_testids=False,
            max_len=800,
            max_testids=20,
            max_testid_chars=360,
            **extra,
        )

    async def _manage_accept_request(self, conversation_id):
        try:
            scope, url, resolved = await self._open_conversation(conversation_id)
            participants = await self._wait_participants(scope)
            if await self._visible(self.page.get_by_test_id('toast')):
                raise BrowserActionError('unsupported_dom', detail=await self._accept_detail(
                    'manage_conversation_toast_present', scope=scope, expected=url,
                    expected_id=resolved, operation='accept_request', stage='setup',
                ))
        except (BrowserActionError, BrowserBlocked, ValueError):
            raise
        except Exception as exc:
            raise BrowserActionError('outcome_unknown', detail=await self._accept_detail(
                'accept_request_setup_error', stage='setup', error_type=type(exc).__name__,
            )) from None

        try:
            await self._conversation_reply_state(scope)
            prompts = await self._visible(scope.locator(_REQUEST_PROMPT))
            if len(prompts) != 1:
                raise BrowserActionError('feature_unavailable', detail=await self._accept_detail(
                    'accept_request_prompt_missing', scope=scope, expected=url,
                    expected_id=resolved, prompts=len(prompts), stage='pre_click',
                ))
            prompt = prompts[0]
            accept_buttons = await self._visible(prompt.locator('[data-testid="dm-message-request-accept-button"]'))
            if len(accept_buttons) != 1:
                raise BrowserActionError('unsupported_dom', detail=await self._accept_detail(
                    'accept_request_button', scope=prompt, expected=url,
                    expected_id=resolved, visible_count=len(accept_buttons), stage='pre_click',
                ))
            button = accept_buttons[0]
            if not await button.is_enabled() or await button.get_attribute('aria-disabled') == 'true':
                raise BrowserActionError('feature_unavailable', detail=await self._accept_detail(
                    'accept_request_button_disabled', scope=prompt, expected=url,
                    expected_id=resolved, stage='pre_click',
                ))
            await self._conversation_guard(scope, url, participants)
        except (BrowserActionError, BrowserBlocked, ValueError):
            raise
        except Exception as exc:
            raise BrowserActionError('outcome_unknown', detail=await self._accept_detail(
                'accept_request_preclick_error', scope=scope, expected=url,
                expected_id=resolved, stage='pre_click', error_type=type(exc).__name__,
            )) from None

        trial_timeout_ms = max(500, min(2500, self.action_confirmation_timeout_ms))
        click_method = 'native'
        trial_diag = {}
        try:
            await button.evaluate("el => el.scrollIntoView({block: 'center', inline: 'nearest'})")
        except Exception:
            if hasattr(button, 'scroll_into_view_if_needed'):
                try:
                    await button.scroll_into_view_if_needed(timeout=trial_timeout_ms)
                except Exception:
                    pass
        try:
            await button.click(trial=True, timeout=trial_timeout_ms)
        except Exception as trial_exc:
            blocker, err_testid = _classify_click_error(trial_exc)
            hit = await _hit_test_element(button)
            intercept_testid = hit.get('hit_testid') if hit.get('hit_in_chrome') else (err_testid or hit.get('hit_testid'))
            trial_diag = {
                'click_blocker': blocker,
                'intercept_testid': intercept_testid,
                'hit_tag': hit.get('hit_tag'),
                'in_viewport': hit.get('in_viewport'),
            }
            known_overlay = (
                intercept_testid in _KNOWN_NON_INTERACTIVE_OVERLAYS
                and hit.get('hit_interactive') is False
            )
            known_chrome = (
                intercept_testid in _KNOWN_CHROME_OBSTRUCTIONS
                and hit.get('hit_in_chrome') is True
            )
            can_dom_click = (
                blocker == 'intercepted'
                and (known_overlay or known_chrome)
                and not await self._visible(self.page.locator('[role="dialog"], [role="alertdialog"], [role="menu"]'))
                and await button.is_visible()
                and await button.is_enabled()
                and await button.get_attribute('aria-disabled') != 'true'
            )
            if not can_dom_click:
                raise BrowserActionError('outcome_unknown', detail=await self._accept_detail(
                    'accept_request_click_error', scope=scope, expected=url,
                    expected_id=resolved, stage='click', error_type=type(trial_exc).__name__,
                    **trial_diag,
                )) from None
            click_method = 'dom'

        try:
            await self._conversation_guard(scope, url, participants)
            self._before_write()
            if click_method == 'dom':
                await button.evaluate('el => el.click()')
            else:
                await button.click()
        except (BrowserActionError, BrowserBlocked, ValueError):
            raise
        except Exception as exc:
            raise BrowserActionError('outcome_unknown', detail=await self._accept_detail(
                'accept_request_click_error', scope=scope, expected=url,
                expected_id=resolved, stage='click', error_type=type(exc).__name__,
                click_method=click_method, **trial_diag,
            )) from None

        observed_evidence = {'observed': 'writable_composer'}
        last_state = {'stage': 'observe', 'click_method': click_method, **trial_diag}

        async def accepted():
            # Accept can either promote/keep the thread open with a writable
            # composer, or return to the main inbox list with the row present.
            if self._inbox_path() == '/i/chat':
                prompt_visible = bool(await self._visible(self.page.locator(_REQUEST_PROMPT)))
                matching, _, _ = await self._scan_folder_links(
                    self.page,
                    url='https://x.com/i/chat/' + resolved,
                    conversation_id=resolved,
                    numeric_id=False,
                    folder='inbox',
                )
                last_state.update(
                    stage='route_wait',
                    reply_state='prompt' if prompt_visible else 'unknown',
                    match_count=len(matching),
                )
                if not prompt_visible and len(matching) == 1:
                    observed_evidence['observed'] = 'main_inbox_row'
                    return True
                return False
            try:
                current_url, current_id = conversation_url(self.page.url)
            except ValueError:
                raise BrowserActionError('conversation_mismatch', detail=await self._accept_detail(
                    'accept_request_invalid_url', expected=url, expected_id=resolved, stage='observe',
                )) from None
            allowed = {url}
            if url.startswith('https://x.com/i/chat/requests/'):
                allowed.add('https://x.com/i/chat/' + resolved)
            if current_url not in allowed or current_id != resolved:
                raise BrowserActionError('conversation_mismatch', detail=await self._accept_detail(
                    'accept_request_route_mismatch', expected=url, expected_id=resolved,
                    actual_id=current_id, allowed=sorted(allowed), stage='observe',
                ))
            try:
                current_scope = await self._conversation_scope()
                await self._conversation_guard(current_scope, current_url, participants)
                state = await self._conversation_reply_state(current_scope)
            except BrowserActionError as exc:
                if exc.reason == 'recipient_unverified':
                    last_state.update(stage='header_hydrating', reply_state='unknown')
                    return False
                raise
            except BrowserBlocked:
                raise
            except Exception as exc:
                last_state.update(stage='observe', error_type=type(exc).__name__)
                return False
            last_state.update(
                stage='observe',
                reply_state=(
                    'prompt' if state['acceptance_required'] is True
                    else 'composer_writable' if state['can_reply'] is True
                    else 'composer_readonly' if state['acceptance_required'] is False
                    else 'unknown'
                ),
            )
            return state['acceptance_required'] is False and state['can_reply'] is True

        async def on_timeout():
            return await self._accept_detail(
                'accept_request_observe_timeout', expected=url, expected_id=resolved, **last_state,
            )

        await self._control_observe(accepted, on_timeout=on_timeout)
        result_extra = {'click_method': click_method}
        if trial_diag.get('intercept_testid'):
            result_extra['intercept_testid'] = trial_diag['intercept_testid']
        return self._result('manage_conversation', conversation_id=resolved, operation='accept_request',
                            observed=observed_evidence['observed'], **result_extra)

    @safe('read_failed')
    async def get_bookmarks(self, limit=20):
        from .page import _limit
        _limit(limit)
        await self.navigate('https://x.com/i/bookmarks')
        tab = self.page.get_by_role('tab', name='Bookmarks', exact=True)
        empty = self.page.get_by_text(re.compile(r'^(?:Save posts for later|Save Tweets for later|You haven.t added any posts to your Bookmarks yet)$', re.I))
        deadline = asyncio.get_running_loop().time() + 10
        while True:
            await self.check_blocked()
            route = self.page.url.rstrip('/')
            if route not in ('https://x.com/i/bookmarks', 'https://x.com/i/history'):
                raise await self._dom_error('unsupported_dom', 'bookmarks_unexpected_route', expected='https://x.com/i/bookmarks', include_folder=False)
            if route == 'https://x.com/i/history':
                if (await tab.count() == 1 and await tab.is_visible() and
                        await tab.get_attribute('aria-selected') == 'true' and
                        await tab.get_attribute('href') == '/i/history'):
                    break
                # A hydrated, explicitly unselected tab is a different view.
                if await tab.count() == 1 and await tab.get_attribute('aria-selected') == 'false':
                    raise await self._dom_error('unsupported_dom', 'bookmarks_tab_unselected', expected='https://x.com/i/history', aria_selected='false', include_folder=False)
            elif await self._visible(self.page.get_by_test_id('tweet')) or await self._visible(empty):
                break
            if asyncio.get_running_loop().time() >= deadline:
                raise await self._dom_error('unsupported_dom', 'bookmarks_wait_timeout', expected='https://x.com/i/bookmarks', include_folder=False)
            await asyncio.sleep(.1)

        async def verify_view():
            if self.page.url.rstrip('/') != route:
                raise await self._dom_error('unsupported_dom', 'bookmarks_route_changed', expected=route, include_folder=False)
            if route == 'https://x.com/i/history':
                await self._control_one(tab, check='bookmarks_history_tab', expected=route, include_folder=False)
                selected = await tab.get_attribute('aria-selected')
                href = await tab.get_attribute('href')
                if selected != 'true' or href != '/i/history':
                    raise await self._dom_error('unsupported_dom', 'bookmarks_history_tab_mismatch', expected=route, aria_selected=selected or 'none', href=href or 'none', include_folder=False)
        await verify_view()
        if await empty.count() == 1 and await empty.is_visible() and not await self.page.get_by_test_id('tweet').count():
            await verify_view()
            return []
        return await self._collect(limit, route=self.page.url, view_validator=verify_view)

    async def _post_toggle(self, url, action, before, after, confirm=None):
        card, _, target = await self._target(url, wait_for_target=True)
        source, inverse = self._target_control(card, before), self._target_control(card, after)
        await self._verify_action_target(card, target)
        if await inverse.count() == 1 and await inverse.is_visible() and not await source.count():
            return self._result(action, 'already_done', tweet_id=target, observed=after)
        button = await self._control_one(source, check='post_toggle_source', root=card, expected=before, include_folder=False)
        if await inverse.count():
            raise await self._dom_error('unsupported_dom', 'post_toggle_inverse_present', root=card, expected=before, inverse=after, include_folder=False)
        await self._verify_action_target(card, target)
        self._before_write()
        await button.click()
        if confirm:
            button = self.page.get_by_test_id(confirm)
            await self._wait_visible(button)
            await self._control_one(button, check='post_toggle_confirm', expected=confirm, include_folder=False)
            await self._verify_action_target(card, target)
            self._before_write()
            await button.click()

        async def observed():
            await self._verify_action_target(card, target)
            return await inverse.count() == 1 and await inverse.is_visible() and not await source.count()
        await self._control_observe(observed)
        return self._result(action, tweet_id=target, observed=after)

    @safe('outcome_unknown')
    async def bookmark_tweet(self, url):
        return await self._post_toggle(url, 'bookmark_tweet', 'bookmark', 'removeBookmark')

    @safe('outcome_unknown')
    async def remove_bookmark(self, url):
        return await self._post_toggle(url, 'remove_bookmark', 'removeBookmark', 'bookmark')

    @safe('outcome_unknown')
    async def unlike_tweet(self, url):
        return await self._post_toggle(url, 'unlike_tweet', 'unlike', 'like')

    @safe('outcome_unknown')
    async def undo_retweet(self, url):
        return await self._post_toggle(url, 'undo_retweet', 'unretweet', 'retweet', 'unretweetConfirm')

    @safe('outcome_unknown')
    async def unfollow_profile(self, handle):
        from .page import _handle
        handle = _handle(handle)
        await self.navigate('https://x.com/' + handle)
        header = self.page.get_by_test_id('UserName').filter(has=self.page.get_by_text(re.compile('^@' + re.escape(handle) + '$', re.I), exact=True))
        await self._wait_visible(header)
        await self._verify_profile_target(header, handle)
        region = header.locator('xpath=ancestor::div[.//button[substring(@data-testid, string-length(@data-testid)-6)="-follow" or substring(@data-testid, string-length(@data-testid)-8)="-unfollow"]][1]')
        await self._control_one(region, check='unfollow_action_region', expected_handle=handle, include_folder=False)
        source = region.locator('button[data-testid$="-unfollow"]')
        inverse = region.locator('button[data-testid$="-follow"]')
        if await inverse.count() == 1 and await inverse.is_visible() and not await source.count():
            return self._result('unfollow_profile', 'already_done', handle=handle)
        await self._control_one(source, check='unfollow_button', root=region, expected_handle=handle, include_folder=False)
        await self._verify_profile_target(header, handle)
        self._before_write()
        await source.click()
        dialog = self.page.get_by_role('dialog').filter(has=self.page.get_by_test_id('confirmationSheetConfirm'))
        await self._wait_visible(dialog)
        await self._control_one(dialog, check='unfollow_confirm_dialog', expected_handle=handle, include_folder=False)
        # The confirmation must name the exact profile, not just say Unfollow.
        if not re.search(r'@' + re.escape(handle) + r'(?![A-Za-z0-9_])', await dialog.inner_text(), re.I):
            raise BrowserActionError('profile_mismatch')
        confirm = await self._control_one(
            dialog.get_by_test_id('confirmationSheetConfirm'),
            check='unfollow_confirm_button', root=dialog, expected_handle=handle, include_folder=False,
        )
        await self._verify_profile_target(header, handle)
        self._before_write()
        await confirm.click()

        async def observed():
            await self._verify_profile_target(header, handle)
            return await inverse.count() == 1 and await inverse.is_visible() and not await source.count()
        await self._control_observe(observed)
        return self._result('unfollow_profile', handle=handle, observed='follow_control')

    async def _reviewed_post(self, url, expected_text):
        card, data, target = await self._target(url, wait_for_target=True)
        own = {str(h).lstrip('@').lower() for h in self.account.get('self_handles', [])}
        if not data.get('handle') or data['handle'].lstrip('@').lower() not in own:
            raise BrowserActionError('ownership_unverified')
        if data.get('text') != expected_text:
            raise BrowserActionError('stale_review')
        return card, target

    async def _verify_review(self, card, target, expected_text):
        from .page import _SNAPSHOT
        await self._verify_action_target(card, target)
        data = await card.evaluate(_SNAPSHOT)
        own = {str(h).lstrip('@').lower() for h in self.account.get('self_handles', [])}
        if str(data.get('handle') or '').lstrip('@').lower() not in own:
            raise BrowserActionError('ownership_unverified')
        if data.get('text') != expected_text:
            raise BrowserActionError('stale_review')

    async def _post_menu(self, card, target, expected_text, label):
        if await self._visible(self.page.get_by_role('menu')) or await self._visible(self.page.get_by_role('dialog')):
            raise await self._dom_error('unsupported_dom', 'post_menu_already_open', expected=target, include_folder=False)
        button = await self._control_one(
            self._target_control(card, 'caret'), check='post_menu_caret', root=card, expected=target, include_folder=False,
        )
        await self._verify_review(card, target, expected_text)
        await button.click()
        menu = self.page.get_by_role('menu')
        await self._wait_visible(menu)
        await self._control_one(menu, check='post_menu_container', expected=target, include_folder=False)
        option = await self._control_one(menu.get_by_role('menuitem', name=label, exact=True), 'feature_unavailable')
        await self._verify_review(card, target, expected_text)
        return option

    @safe('outcome_unknown')
    async def delete_tweet(self, url, expected_text):
        card, target = await self._reviewed_post(url, expected_text)
        if await self._visible(self.page.get_by_test_id('toast')):
            raise await self._dom_error('unsupported_dom', 'delete_tweet_toast_present', expected=target, include_folder=False)
        option = await self._post_menu(card, target, expected_text, 'Delete')
        await option.click()
        dialog = self.page.get_by_role('dialog').filter(has=self.page.get_by_test_id('confirmationSheetConfirm'))
        await self._wait_visible(dialog)
        await self._control_one(dialog, check='delete_tweet_confirm_dialog', expected=target, include_folder=False)
        if not re.search(r'Delete (?:post|Tweet)\?', await dialog.inner_text(), re.I):
            raise await self._dom_error('unsupported_dom', 'delete_tweet_confirm_prompt_mismatch', root=dialog, expected=target, include_folder=False)
        confirm = await self._control_one(
            dialog.get_by_test_id('confirmationSheetConfirm'),
            check='delete_tweet_confirm_button', root=dialog, expected=target, include_folder=False,
        )
        await self._verify_review(card, target, expected_text)
        self._before_write()
        await confirm.click()

        async def observed():
            # Absence alone can be navigation or virtualization, not deletion.
            toast = self.page.get_by_test_id('toast').filter(has_text=re.compile(r'^(?:Your (?:post|Tweet) was deleted|Post deleted)\.?$', re.I))
            return await toast.count() == 1 and await toast.is_visible() and await self._find_target(target) is None
        await self._control_observe(observed)
        return self._result('delete_tweet', tweet_id=target, observed='deletion_toast_and_target_absent')

    @safe('outcome_unknown')
    async def edit_tweet(self, url, expected_text, text):
        self._text(text)
        card, target = await self._reviewed_post(url, expected_text)
        if await self._visible(self.page.get_by_test_id('toast')):
            raise await self._dom_error('unsupported_dom', 'edit_tweet_toast_present', expected=target, include_folder=False)
        from .page import status_id
        before_ids = {status_id(data.get('status_url')) for data in await self._snapshots()}
        option = await self._post_menu(card, target, expected_text, 'Edit post')
        await option.click()
        dialog = self.page.get_by_role('dialog').filter(has=self.page.get_by_test_id('tweetTextarea_0'))
        await self._wait_visible(dialog)
        await self._control_one(dialog, check='edit_tweet_dialog', expected=target, include_folder=False)
        composer = await self._control_one(
            dialog.get_by_test_id('tweetTextarea_0'), check='edit_tweet_composer', root=dialog, expected=target, include_folder=False,
        )
        if await composer.inner_text() != expected_text:
            raise BrowserActionError('stale_review')
        await composer.fill(text)
        submit = await self._control_one(
            dialog.get_by_test_id('tweetButton'), check='edit_tweet_submit_button', root=dialog, expected=target, include_folder=False,
        )
        if not await submit.is_enabled():
            raise BrowserActionError('feature_unavailable')
        await self._verify_review(card, target, expected_text)
        if await composer.inner_text() != text:
            raise BrowserActionError('stale_review')
        self._before_write()
        await submit.click()

        evidence = {}

        async def observed():
            if await dialog.is_visible():
                return False
            from .page import _SNAPSHOT, status_id
            current = status_id(self.page.url)
            own = {str(h).lstrip('@').lower() for h in self.account.get('self_handles', [])}
            if current == target:
                await self._verify_action_target(card, target)
                data = await card.evaluate(_SNAPSHOT)
                if data.get('text') == text and str(data.get('handle') or '').lstrip('@').lower() in own:
                    evidence.update(tweet_id=target, observed='same_post_updated_text')
                    return True
                return False
            # X can assign a new ID to an edited version. Require the exact new
            # route, a previously unseen own card, reviewed text and edit toast.
            toast = self.page.get_by_test_id('toast').filter(has_text=re.compile(r'^Your post has been edited\.?$', re.I))
            candidate = await self._find_target(current) if current else None
            if not candidate or await toast.count() != 1 or not await toast.is_visible():
                return False
            data = candidate[1]
            if (current in before_ids or data.get('text') != text or
                    str(data.get('handle') or '').lstrip('@').lower() not in own):
                return False
            await self._verify_action_target(candidate[0], current)
            evidence.update(tweet_id=current, original_tweet_id=target, observed='edit_toast_and_new_own_version')
            return True
        await self._control_observe(observed)
        return self._result('edit_tweet', **evidence)

    async def _conversation_info(self, participants):
        # Locator text matching uses textContent, whose block boundaries may
        # have no newlines. Validate the rendered inner_text separately below.
        info = await self._wait_one(
            self.page.get_by_role('dialog').filter(has_text='Conversation info'),
            check='conversation_info_dialog', expected='Conversation info',
        )
        text = await info.inner_text()
        handles = {value.lower() for value in re.findall(r'(?<![A-Za-z0-9_])@([A-Za-z0-9_]{1,15})(?![A-Za-z0-9_])', text)}
        expected = {value.lower().lstrip('@') for value in participants}
        if not text.startswith('Conversation info\n') or handles != expected:
            raise BrowserActionError('recipient_mismatch')
        return info

    async def _conversation_guard(self, scope, url, participants, *, allow_info=False):
        await self._messaging_blocked()
        current = self.page.url.rstrip('/')
        info_route = allow_info and url.startswith('https://x.com/i/chat/') and current == url + '/info'
        route_ok = current == url or info_route
        scope_count = await scope.count() if route_ok else None
        scope_visible = await scope.is_visible() if scope_count == 1 else False
        if not route_ok or scope_count != 1 or not scope_visible:
            raise await self._dom_error(
                'conversation_mismatch', 'conversation_guard_mismatch',
                expected=url, allow_info=allow_info, route_ok=route_ok,
                scope_count=scope_count, scope_visible=scope_visible if scope_count == 1 else None,
                participants=sorted(participants), root=scope if scope_count == 1 else None,
            )
        if await self._participant_handles(scope) != participants:
            raise BrowserActionError('recipient_mismatch')
        if info_route:
            await self._conversation_info(participants)

    async def _conversation_menu(self, scope, url, participants):
        if await self._visible(self.page.get_by_role('menu')):
            raise await self._dom_error('unsupported_dom', 'conversation_menu_already_open', expected=url)
        dialogs = await self._visible(self.page.get_by_role('dialog'))
        if not dialogs:
            header = await self._control_one(scope.locator(_HEADER), check='conversation_menu_header', root=scope, expected=url)
            button = header.get_by_role('button', name=re.compile(r'^(?:More|More options|Conversation options)$', re.I))
            await self._control_one(button, 'feature_unavailable')
            await self._conversation_guard(scope, url, participants, allow_info=True)
            await button.click()
        menu = self.page.get_by_role('menu')
        deadline = asyncio.get_running_loop().time() + self.messaging_timeout_ms / 1000
        while not await self._visible(menu):
            await self._conversation_guard(scope, url, participants, allow_info=True)
            dialogs = await self._visible(self.page.get_by_role('dialog'))
            if dialogs:
                if len(dialogs) != 1:
                    raise await self._dom_error('unsupported_dom', 'conversation_menu_multiple_dialogs', expected=url, dialog_count=len(dialogs))
                info = await self._conversation_info(participants)
                more = await self._control_one(info.get_by_role('button', name='More', exact=True), 'feature_unavailable')
                await self._conversation_guard(scope, url, participants, allow_info=True)
                await more.click()
                if await more.get_attribute('aria-haspopup') == 'dialog':
                    while True:
                        await self._conversation_guard(scope, url, participants, allow_info=True)
                        popup_id = await more.get_attribute('aria-controls')
                        expanded = await more.get_attribute('aria-expanded')
                        if popup_id and re.fullmatch(r'[A-Za-z0-9_:-]{1,200}', popup_id):
                            popup = self.page.locator(f'[role="dialog"][id="{popup_id}"]')
                            if (expanded == 'true' and
                                    await popup.count() == 1 and await popup.is_visible()):
                                return popup
                        if asyncio.get_running_loop().time() >= deadline:
                            raise await self._dom_error('unsupported_dom', 'conversation_menu_popover_timeout', expected=url, popup_id=popup_id or 'none', aria_expanded=expanded or 'none')
                        await asyncio.sleep(.1)
                break
            if asyncio.get_running_loop().time() >= deadline:
                raise BrowserActionError('feature_unavailable')
            await asyncio.sleep(.1)
        await self._wait_visible(menu)
        await self._control_one(menu, check='conversation_menu_container', expected=url)
        await self._conversation_guard(scope, url, participants, allow_info=True)
        return menu

    async def _close_conversation_info(self, scope, url, participants):
        if self.page.url.rstrip('/') != url + '/info':
            return
        info = await self._conversation_info(participants)
        back = await self._control_one(
            info.get_by_role('button', name='Back', exact=True),
            check='conversation_info_back_button', root=info, expected=url,
        )
        await self._conversation_guard(scope, url, participants, allow_info=True)
        await back.click()

        async def closed():
            if self.page.url.rstrip('/') == url + '/info':
                return False
            await self._conversation_guard(scope, url, participants)
            return not await info.is_visible()
        await self._control_observe(closed)

    async def _dismiss_conversation_controls(self, scope, url, participants, menu):
        """Dismiss only controls still bound to the verified conversation."""
        await self._conversation_guard(scope, url, participants, allow_info=True)
        if menu is not None and await menu.is_visible():
            await menu.press('Escape')

            async def dismissed():
                await self._conversation_guard(scope, url, participants, allow_info=True)
                return not await menu.is_visible()
            await self._control_observe(dismissed)
        elif menu is None:
            # Menu discovery may fail after opening the info sheet. Do not
            # dismiss an unrelated or unbound popup in an unsupported layout.
            if await self._visible(self.page.get_by_role('menu')):
                return
            dialogs = await self._visible(self.page.get_by_role('dialog'))
            if len(dialogs) > 1:
                return
        await self._close_conversation_info(scope, url, participants)

    @asynccontextmanager
    async def _conversation_controls(self, scope, url, participants, *, close_on_success=True):
        # Track reopened menu instances too: modern popover IDs can change.
        menus = []
        try:
            menus.append(await self._conversation_menu(scope, url, participants))
            yield menus
        except Exception:
            try:
                await self._dismiss_conversation_controls(scope, url, participants, menus[-1] if menus else None)
            except Exception:
                # Cleanup must not hide the original mismatch, challenge or
                # uncertain write, nor turn it into a successful operation.
                pass
            raise
        else:
            if close_on_success:
                await self._dismiss_conversation_controls(scope, url, participants, menus[-1])

    async def _notification_controls(self, menu):
        controls = {}
        present = 0
        for operation in ('mute', 'unmute'):
            button = await self._conversation_action(menu, operation)
            count = await button.count()
            if count > 1:
                raise await self._dom_error('unsupported_dom', 'notification_control_duplicate', root=menu, operation=operation, count=count)
            present += count
            if (count == 1 and await button.is_visible() and await button.is_enabled()
                    and await button.get_attribute('aria-disabled') != 'true'):
                controls[operation] = button
        if present > 1:
            raise await self._dom_error('unsupported_dom', 'notification_controls_conflicting', root=menu, present=present)
        return controls

    @safe('read_failed')
    async def get_conversation_controls(self, conversation_id):
        scope, url, resolved = await self._open_conversation(conversation_id)
        participants = await self._wait_participants(scope)
        state = await self._conversation_reply_state(scope)
        actions = []
        if state['acceptance_required'] is True:
            accept = scope.locator(_REQUEST_PROMPT).get_by_test_id('dm-message-request-accept-button')
            if await accept.is_enabled() and await accept.get_attribute('aria-disabled') != 'true':
                actions.append('accept_request')
        unsupported_actions = []
        layout = 'request_prompt_only' if actions else 'unavailable'
        try:
            async with self._conversation_controls(scope, url, participants) as menus:
                menu = menus[-1]
                native = await menu.get_attribute('role') == 'dialog'
                layout = 'conversation_info_popover' if native else 'menu'
                deletion = menu.get_by_role('button', name='Delete conversation', exact=True)
                if native and await deletion.count() == 1 and await deletion.is_visible():
                    unsupported_actions.append({'operation': 'delete', 'reason': 'unsupported_confirmation_layout'})
                actions.extend(await self._notification_controls(menu))
                deletion = await self._conversation_action(menu, 'delete')
                if (deletion is not None and await deletion.count() == 1
                        and await deletion.is_visible() and await deletion.is_enabled()
                        and await deletion.get_attribute('aria-disabled') != 'true'):
                    actions.append('delete')
        except BrowserActionError as exc:
            if exc.reason != 'feature_unavailable':
                raise
        await self._conversation_guard(scope, url, participants, allow_info=True)
        return {'conversation_id': resolved, 'url': url, 'actions': actions, 'partial': True,
                'unsupported_actions': unsupported_actions, 'control_layout': layout,
                'can_reply': state['can_reply'], 'acceptance_required': state['acceptance_required'],
                'source': 'visible_controls', 'opening_may_mark_read': True}

    _conversation_labels = {'mute': 'Mute notifications', 'unmute': 'Unmute notifications', 'delete': 'Delete conversation'}

    async def _conversation_action(self, menu, operation):
        if await menu.get_attribute('role') == 'dialog':
            # Modern deletion uses a different confirmation flow, not yet verified.
            if operation == 'delete':
                return None
            return menu.get_by_role('button', name={'mute': 'Mute', 'unmute': 'Unmute'}[operation], exact=True)
        return menu.get_by_role('menuitem', name=self._conversation_labels[operation], exact=True)

    @safe('outcome_unknown')
    async def manage_conversation(self, conversation_id, operation):
        if operation not in {'accept_request', *self._conversation_labels}:
            raise BrowserActionError('invalid_input')
        if operation == 'accept_request':
            return await self._manage_accept_request(conversation_id)
        scope, url, resolved = await self._open_conversation(conversation_id)
        participants = await self._wait_participants(scope)
        if await self._visible(self.page.get_by_test_id('toast')):
            raise await self._dom_error('unsupported_dom', 'manage_conversation_toast_present', expected=url, expected_id=resolved, operation=operation)
        async with self._conversation_controls(scope, url, participants, close_on_success=operation != 'delete') as menus:
            menu = menus[-1]
            if operation != 'delete':
                controls = await self._notification_controls(menu)
                opposite = 'unmute' if operation == 'mute' else 'mute'
                if opposite in controls:
                    await self._conversation_guard(scope, url, participants, allow_info=True)
                    return self._result('manage_conversation', 'already_done', conversation_id=resolved,
                                        operation=operation, observed='inverse_notification_control')
                candidate = controls.get(operation)
            else:
                candidate = await self._conversation_action(menu, operation)
            if candidate is None:
                raise BrowserActionError('feature_unavailable')
            button = await self._control_one(candidate, 'feature_unavailable')
            if not await button.is_enabled() or await button.get_attribute('aria-disabled') == 'true':
                raise BrowserActionError('feature_unavailable')
            await self._conversation_guard(scope, url, participants, allow_info=True)
            self._before_write()
            await button.click()
            if operation == 'delete':
                dialog = self.page.get_by_role('dialog').filter(has=self.page.get_by_test_id('confirmationSheetConfirm'))
                await self._wait_visible(dialog)
                await self._control_one(dialog, check='delete_conversation_confirm_dialog', expected=url)
                if not re.search(r'Delete conversation\?', await dialog.inner_text(), re.I):
                    raise await self._dom_error('unsupported_dom', 'delete_conversation_confirm_prompt_mismatch', root=dialog, expected=url, expected_id=resolved)
                confirm = await self._control_one(
                    dialog.get_by_test_id('confirmationSheetConfirm'),
                    check='delete_conversation_confirm_button', root=dialog, expected=url,
                )
                await self._conversation_guard(scope, url, participants, allow_info=True)
                self._before_write()
                await confirm.click()

                async def deleted():
                    toast = self.page.get_by_test_id('toast').filter(has_text=re.compile(r'^Conversation deleted\.?$', re.I))
                    return (await toast.count() == 1 and await toast.is_visible() and
                            not await scope.is_visible() and self.page.url.rstrip('/') in ('https://x.com/messages', 'https://x.com/i/chat'))
                await self._control_observe(deleted)
                evidence = 'deletion_toast_and_conversation_closed'
            else:
                # Observe the inverse option after reopening the exact same menu.
                await self._conversation_guard(scope, url, participants, allow_info=True)
                if not await menu.is_visible():
                    menu = await self._conversation_menu(scope, url, participants)
                    menus.append(menu)

                async def changed():
                    await self._conversation_guard(scope, url, participants, allow_info=True)
                    return opposite in await self._notification_controls(menu)
                await self._control_observe(changed)
                evidence = 'inverse_notification_control'
        return self._result('manage_conversation', conversation_id=resolved, operation=operation, observed=evidence)
