"""Contract fixtures for X's message-request UI and native folder lookup.

These are contract fixtures modelling X's request UI as observed on 2026-12-06
(row testid ``dm-message-request-item-<a>:<b>``, request folder route
``/i/chat/requests/<id>``, optional ``/i/chat/requests/other/<id>`` sub-folder,
and request prompt ``dm-message-request-prompt`` with
``dm-message-request-accept-button``). They use fictional data without live X
authentication; live validation is performed separately.
"""
import asyncio
import json
import time

import pytest

from test_messaging_dom import app, native_browser, conversation, entry  # noqa: F401
from xuse.browser.errors import BrowserActionError, BrowserBlocked


pytestmark = pytest.mark.asyncio(loop_scope="module")

_MSG_INBOX = "11111111-1111-4111-8111-111111111111"
_MSG_REQ = "22222222-2222-4222-8222-222222222222"
_MSG_WRITABLE = "33333333-3333-4333-8333-333333333333"
_MSG_OTHER = "44444444-4444-4444-8444-444444444444"
_MSG_SENT = "55555555-5555-4555-8555-555555555555"


def request_spa_document(*, has_other=True, duplicate_request=False, selection="all",
                         accept_mode="promote", overlay=None, accept_disabled=False,
                         bottom_bar=False, extra_dialog=False, draft="", back_outside=False):
    """Contract fixture for shadow-DOM /i/chat with inbox, requests, optional other, and conversation panel."""
    config = json.dumps({
        "hasOther": has_other,
        "duplicateRequest": duplicate_request,
        "selection": selection,
        "acceptMode": accept_mode,
        "overlay": overlay,
        "acceptDisabled": accept_disabled,
        "bottomBar": bottom_bar,
        "extraDialog": extra_dialog,
        "backOutside": back_outside,
        "sentUuid": _MSG_SENT,
        "threads": {
            "10-20": {
                "folder": "inbox", "handle": "alice", "preview": "Alice\nMain inbox note",
                "unread": False, "pending": False, "draft": draft,
                "messages": [{"id": _MSG_INBOX, "text": "Main inbox note", "status": "sent"}],
            },
            "10-50": {
                "folder": "requests", "handle": "reqsender", "preview": "Member\nSynthetic request hello",
                "unread": False, "pending": True,
                "messages": [{"id": _MSG_REQ, "text": "Synthetic request hello", "status": "sent"}],
            },
            "10-51": {
                "folder": "requests", "handle": "openreq", "preview": "Member\nWritable request hello",
                "unread": False, "pending": False,
                "messages": [{"id": _MSG_WRITABLE, "text": "Writable request hello", "status": "sent"}],
            },
            "10-60": {
                "folder": "other", "handle": "otherreq", "preview": "Member\nOther folder request",
                "unread": False, "pending": True,
                "messages": [{"id": _MSG_OTHER, "text": "Other folder request", "status": "sent"}],
            },
        },
    })
    return """<div data-testid="xchatEmbedRoute" id="chat-host"></div><script>
      const cfg=CONFIG;
      const shadow=document.querySelector('#chat-host').attachShadow({mode:'open'});
      let folder='inbox', selection=cfg.selection, selectedId=null, sentCounter=0;
      const paths={inbox:'/i/chat',requests:'/i/chat/requests',other:'/i/chat/requests/other'};
      const routeFor=id=>{
        const t=cfg.threads[id];
        return t.folder==='inbox'?'/i/chat/'+id:t.folder==='other'?'/i/chat/requests/other/'+id:'/i/chat/requests/'+id;
      };
      const makeRow=msg=>{
        const wrap=document.createElement('div');wrap.dataset.dmItemKey=msg.id;
        const row=document.createElement('div');row.dataset.dmMessageRow=msg.id;row.dataset.testid='message-'+msg.id;row.dataset.sendStatus=msg.status;
        const focus=document.createElement('div');focus.setAttribute('data-dm-message-focus-target','');
        const body=document.createElement('div');body.dataset.testid='message-text-'+msg.id;body.textContent=msg.text;
        const time=document.createElement('time');time.textContent='Now';
        focus.append(body,time);row.append(focus);wrap.append(row);
        return {wrap,row};
      };
      const render=()=>{
        shadow.innerHTML='<style>[hidden]{display:none!important} textarea{display:block;width:300px;height:60px}</style><div data-testid="dm-container"><section data-testid="dm-inbox-panel"></section><div id="detail"></div></div>';
        const panel=shadow.querySelector('[data-testid="dm-inbox-panel"]');
        const makeListRow=(id,t)=>{
          const isReq=t.folder!=='inbox';
          const box=document.createElement('div');
          box.dataset.testid=(isReq?'dm-message-request-item-':'dm-conversation-item-')+id.replace('-',':');
          const a=document.createElement('a');a.href=routeFor(id);a.textContent=t.preview;
          a.onclick=e=>{
            e.preventDefault();
            document.documentElement.dataset.rowClicks=String(Number(document.documentElement.dataset.rowClicks||0)+1);
            selectedId=id;
            history.pushState(null,'',routeFor(id));
            render();
          };
          box.append(a);return box;
        };
        if(folder==='inbox'){
          const trigger=document.createElement('button');trigger.dataset.testid='dm-inbox-dropdown-trigger';trigger.textContent=selection==='unread'?'Unread':'All';
          trigger.onclick=()=>{
            const old=panel.querySelector('[role="menu"]');if(old){old.remove();return;}
            const menu=document.createElement('div');menu.dataset.testid='dm-inbox-dropdown-content';menu.setAttribute('role','menu');
            for(const [val,label] of [['all','All'],['unread','Unread'],['requests','Requests']]){
              const item=document.createElement('button');item.dataset.testid='dm-inbox-dropdown-'+val;item.setAttribute('role','menuitemradio');
              item.setAttribute('aria-checked',selection===val?'true':'false');item.textContent=label;
              item.onclick=()=>{
                if(val==='requests'){folder='requests';selectedId=null;history.pushState(null,'',paths.requests);}
                else{selection=val;history.pushState(null,'',selectedId?routeFor(selectedId):paths.inbox);}
                render();
              };
              menu.append(item);
            }
            panel.append(menu);
          };
          panel.append(trigger);
          const list=document.createElement('div');list.dataset.testid='dm-conversation-list';
          let inboxCount=0;
          for(const [id,t] of Object.entries(cfg.threads)) if(t.folder==='inbox'&&(selection==='all'||t.unread)){list.append(makeListRow(id,t));inboxCount++;}
          if(!inboxCount){const empty=document.createElement('p');empty.textContent='No messages';list.append(empty);}
          panel.append(list);
        }else{
          const root=document.createElement('section');root.dataset.testid='dm-message-requests';
          const back=document.createElement('button');back.dataset.testid='dm-message-requests-back';back.textContent='Back';
          back.onclick=()=>{folder=folder==='other'?'requests':'inbox';selection='all';selectedId=null;history.pushState(null,'',paths[folder]);render();};
          (cfg.backOutside?panel:root).append(back);
          if(folder==='requests'&&cfg.hasOther){
            const other=document.createElement('button');other.dataset.testid='dm-message-requests-other-button';other.textContent='Other';
            other.onclick=()=>{folder='other';selectedId=null;history.pushState(null,'',paths.other);render();};
            root.append(other);
          }
          const scroller=document.createElement('div');scroller.dataset.testid='dm-message-requests-scroller';
          let count=0;
          for(const [id,t] of Object.entries(cfg.threads)) if(t.folder===folder){
            scroller.append(makeListRow(id,t));count++;
            if(cfg.duplicateRequest&&id==='10-50'){scroller.append(makeListRow(id,t));count++;}
          }
          if(!count){const empty=document.createElement('p');empty.textContent='No messages';scroller.append(empty);}
          root.append(scroller);panel.append(root);
        }
        if(selectedId&&cfg.threads[selectedId]){
          const t=cfg.threads[selectedId];
          const view=document.createElement('section');view.dataset.testid='dm-conversation-panel';
          view.style.position='relative';
          const content=document.createElement('div');content.dataset.testid='dm-conversation-content';
          const dropOverlay=document.createElement('div');dropOverlay.dataset.testid='dm-file-drop-overlay';dropOverlay.textContent='.';
          if(cfg.overlay==='dm-file-drop-overlay'){
            dropOverlay.style.cssText='position:absolute;inset:0;z-index:20;pointer-events:auto;';
          }
          const headerLayer=document.createElement('div');headerLayer.dataset.testid='dm-conversation-header-layer';
          const header=document.createElement('header');header.dataset.testid='dm-conversation-header';
          const uname=document.createElement('span');uname.dataset.testid='dm-conversation-username';
          const link=document.createElement('a');link.href='https://x.com/'+t.handle;link.textContent='@'+t.handle;
          uname.append(link);
          const moreBtn=document.createElement('button');moreBtn.dataset.testid='dm-conversation-more-button';moreBtn.textContent='More';
          header.append(uname,moreBtn);headerLayer.append(header);
          const listContainer=document.createElement('div');listContainer.dataset.testid='dm-message-list-container';
          const msgList=document.createElement('div');msgList.dataset.testid='dm-message-list';
          const historyBox=document.createElement('div');historyBox.dataset.testid='dm-message-scroller';historyBox.id='history';
          for(const msg of t.messages) historyBox.append(makeRow(msg).wrap);
          msgList.append(historyBox);listContainer.append(msgList);
          content.append(dropOverlay,headerLayer,listContainer);
          if(t.pending){
            const prompt=document.createElement('section');prompt.dataset.testid='dm-message-request-prompt';
            if(cfg.bottomBar){prompt.style.cssText='position:fixed;left:0;right:0;bottom:0;height:80px;z-index:10;background:#fff;';}
            const accept=document.createElement('button');accept.dataset.testid='dm-message-request-accept-button';accept.textContent='Accept';
            if(cfg.acceptDisabled)accept.disabled=true;
            const delBtn=document.createElement('button');delBtn.textContent='Delete';
            const blkBtn=document.createElement('button');blkBtn.textContent='Block';
            const decoyBtn=document.createElement('button');decoyBtn.textContent='Private Sender Label';
            accept.onclick=()=>{
              document.documentElement.dataset.acceptClicks=String(Number(document.documentElement.dataset.acceptClicks||0)+1);
              if(cfg.acceptMode==='no_op'){return;}
              if(cfg.acceptMode==='confirm_dialog'){
                const dlg=document.createElement('div');dlg.setAttribute('role','dialog');dlg.dataset.testid='dm-accept-confirm-sheet';
                dlg.innerHTML='<button>Accept</button><button>Cancel</button><button>Secret Dialog Text</button>';
                shadow.append(dlg);return;
              }
              t.pending=false;
              if(cfg.acceptMode==='stay_writable'){render();return;}
              t.folder='inbox';
              folder='inbox';
              if(cfg.acceptMode==='main_inbox'){
                selectedId=null;
                history.replaceState(null,'','/i/chat');
              }else{
                history.replaceState(null,'','/i/chat/'+selectedId);
              }
              render();
            };
            prompt.append(accept,delBtn,blkBtn,decoyBtn);content.append(prompt);
          }else{
            const composerBox=document.createElement('div');composerBox.dataset.testid='dm-composer-container';
            if(cfg.bottomBar){composerBox.style.cssText='position:fixed;left:0;right:0;bottom:0;height:80px;z-index:10;background:#fff;display:flex;align-items:center;';}
            const composer=document.createElement('textarea');composer.dataset.testid='dm-composer-textarea';
            composer.value=t.draft||'';
            const controls=document.createElement('div');
            const drawControls=()=>{
              controls.replaceChildren();
              if(composer.value){
                const btn=document.createElement('button');btn.dataset.testid='dm-composer-send-button';btn.textContent='Send';
                btn.onclick=()=>{
                  document.documentElement.dataset.sendClicks=String(Number(document.documentElement.dataset.sendClicks||0)+1);
                  const text=composer.value;
                  const id=sentCounter++===0?cfg.sentUuid:'66666666-6666-4666-8666-666666666666';
                  const msg={id,text,status:'pending'};t.messages.push(msg);
                  const created=makeRow(msg);historyBox.append(created.wrap);
                  setTimeout(()=>{msg.status='sent';created.row.dataset.sendStatus='sent';composer.value='';t.draft='';drawControls();},20);
                };
                controls.append(btn);
              }else{
                const voice=document.createElement('button');voice.dataset.testid='dm-composer-voice-button';voice.textContent='Voice';
                controls.append(voice);
              }
            };
            composer.addEventListener('input',()=>{
              document.documentElement.dataset.composerInputs=String(Number(document.documentElement.dataset.composerInputs||0)+1);
              t.draft=composer.value;
              drawControls();
            });
            drawControls();
            composerBox.append(composer,controls);
            content.append(composerBox);
          }
          if(cfg.overlay==='unknown-interceptor'||cfg.overlay==='dialog-interceptor'){
            const blocker=document.createElement('div');
            blocker.dataset.testid=cfg.overlay;
            if(cfg.overlay==='dialog-interceptor')blocker.setAttribute('role','dialog');
            blocker.style.cssText='position:absolute;inset:0;z-index:30;pointer-events:auto;';
            content.append(blocker);
          }
          view.append(content);
          shadow.querySelector('#detail').append(view);
          if(cfg.bottomBar&&!document.querySelector('[data-testid="BottomBar"]')){
            const bar=document.createElement('div');bar.dataset.testid='BottomBar';
            bar.style.cssText='position:fixed;left:0;right:0;bottom:0;height:120px;z-index:40;';
            bar.innerHTML='<div style="width:100%;height:100%"><a data-testid="AppTabBar_Home_Link" href="/home" style="display:inline-block;width:100%;height:100%">Home</a></div>';
            document.body.append(bar);
          }
          if(cfg.extraDialog&&!document.querySelector('[data-testid="unexpected-dialog"]')){
            const dlg=document.createElement('div');dlg.dataset.testid='unexpected-dialog';dlg.setAttribute('role','dialog');
            dlg.textContent='Dialog';dlg.style.cssText='position:fixed;top:10px;left:10px;width:120px;height:40px;z-index:50;';
            document.body.append(dlg);
          }
        }
      };
      render();
      </script>""".replace("CONFIG", config)


@pytest.mark.parametrize("pending", [True, False])
async def test_request_route_reports_prompt_or_enabled_composer_without_accepting(app, pending):
    route = "/i/chat/requests/other/10-20"
    document = conversation(existing=entry("Synthetic request", "stable", direction="incoming"))
    if pending:
        document += '''<script>
        document.querySelector('[data-testid="dmComposerTextInput"]').remove();
        const prompt=document.createElement('section');prompt.dataset.testid='dm-message-request-prompt';
        prompt.innerHTML='<button data-testid="dm-message-request-accept-button">Accept</button>';
        prompt.querySelector('button').onclick=()=>document.documentElement.dataset.acceptClicks='1';
        document.querySelector('[data-testid="DMConversationView"]').append(prompt);
        </script>'''
    app.document(route, document)
    await app.page.goto("https://x.com" + route)
    result = await app.adapter.get_conversation("https://x.com" + route)
    assert result["count"] == 1 and result["acceptance_required"] is pending
    assert result["can_reply"] is (not pending)
    assert result["reply_state_source"] == ("visible_request_prompt" if pending else "visible_composer")
    assert await app.page.locator("html").get_attribute("data-accept-clicks") is None
    assert len([r for r in app.requests if r[2] == "document"]) == 1


async def test_conflicting_prompt_and_composer_fail_closed(app):
    route = "/i/chat/requests/other/10-20"
    document = conversation(existing=entry("Synthetic request", "stable", direction="incoming"))
    document += '''<script>const p=document.createElement('section');p.dataset.testid='dm-message-request-prompt';
    p.innerHTML='<button data-testid="dm-message-request-accept-button">Accept</button>';
    document.querySelector('[data-testid="DMConversationView"]').append(p);</script>'''
    app.document(route, document)
    await app.page.goto("https://x.com" + route)
    with pytest.raises(BrowserActionError, match="unsupported_dom"):
        await app.adapter.get_conversation("https://x.com" + route)


@pytest.mark.parametrize("attribute", ["disabled", "readonly", 'aria-disabled="true"'])
async def test_unwritable_composer_does_not_claim_reply_available(app, attribute):
    route = "/i/chat/10-20"
    document = conversation(existing=entry("Synthetic history", "stable", direction="incoming"))
    document = document.replace('<textarea ', '<textarea ' + attribute + ' ')
    app.document(route, document)
    await app.page.goto("https://x.com" + route)
    result = await app.adapter.get_conversation("https://x.com" + route)
    assert result["acceptance_required"] is False and result["can_reply"] is False


@pytest.mark.parametrize("conv_id,expected_route,expected_text", [
    ("10-50", "https://x.com/i/chat/requests/10-50", "Synthetic request hello"),
    ("10-60", "https://x.com/i/chat/requests/other/10-60", "Other folder request"),
])
async def test_read_request_by_numeric_id_searches_requests_and_other_folders(app, conv_id, expected_route, expected_text):
    app.document("/i/chat", request_spa_document())
    await app.page.goto("https://x.com/i/chat")
    result = await app.adapter.get_conversation(conv_id)
    assert result["conversation_id"] == conv_id
    assert result["url"] == expected_route
    assert result["messages"][0]["text"] == expected_text
    assert result["acceptance_required"] is True and result["can_reply"] is False
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


@pytest.mark.parametrize("back_outside", [True, False])
@pytest.mark.parametrize("folder", ["requests", "other"])
async def test_main_chat_opens_by_id_after_reading_a_request_folder(app, folder, back_outside):
    app.document("/i/chat", request_spa_document(back_outside=back_outside))
    await app.page.goto("https://x.com/i/chat")
    assert (await app.adapter.get_inbox(folder=folder))["count"] >= 1
    result = await app.adapter.get_conversation("10-20")
    assert result["messages"][0]["text"] == "Main inbox note"
    assert app.page.url == "https://x.com/i/chat/10-20"
    assert len([r for r in app.requests if r[2] == "document"]) == 1


BACK_CLICK = "back.onclick=()=>{folder=folder==='other'?'requests':'inbox';selection='all';selectedId=null;history.pushState(null,'',paths[folder]);render();};"


STALE_BACK = {
    "earlier_chat": "history.pushState(null,'','/i/chat/10-20');render();",
    "inbox_then_earlier_chat": "history.pushState(null,'','/i/chat');render();"
                               "setTimeout(()=>history.replaceState(null,'','/i/chat/10-20'),50);",
}


@pytest.mark.parametrize("landing", list(STALE_BACK))
@pytest.mark.parametrize("reference", ["10-20", "@openreq"])
async def test_leaving_an_open_request_never_writes_to_it_as_another_chat(app, landing, reference):
    """X could keep the request's panel after Back, so x-use loads the inbox again instead."""
    body = request_spa_document(back_outside=True, has_other=False)
    assert body.count(BACK_CLICK) == 1 and body.count("t.messages.push(msg);") == 1
    app.document("/i/chat", body.replace(BACK_CLICK, "back.onclick=()=>{folder='inbox';selection='all';" + STALE_BACK[landing] + "};")
                 .replace("t.messages.push(msg);", "t.messages.push(msg);document.documentElement.dataset.sentTo=selectedId;"))
    await app.page.goto("https://x.com/i/chat")
    await app.adapter.get_inbox(folder="requests")
    assert (await app.adapter.get_conversation("10-51"))["messages"][0]["text"] == "Writable request hello"
    assert (await app.adapter.get_inbox())["folder"] == "inbox"
    app.adapter.recipient_validator = lambda handle: None
    if reference == "10-20":
        assert (await app.adapter.send_message(reference, "Exact chat only"))["conversation_id"] == "10-20"
        assert await app.page.locator("html").get_attribute("data-sent-to") == "10-20"
    else:
        with pytest.raises(BrowserActionError):
            await app.adapter.send_message(reference, "Exact chat only")
        assert await app.clicks() == 0


async def test_request_that_loads_after_back_is_never_used_as_another_chat(app):
    body = request_spa_document(back_outside=True, has_other=False)
    assert body.count(BACK_CLICK) == 1 and body.count("if(selectedId&&cfg.threads[selectedId]){") == 1
    app.document("/i/chat", body.replace("if(selectedId&&cfg.threads[selectedId]){", "if(window.loaded&&selectedId&&cfg.threads[selectedId]){")
                 .replace(BACK_CLICK, "back.onclick=()=>{folder='inbox';selection='all';window.loaded=true;"
                                      "history.pushState(null,'','/i/chat/10-20');render();};"))
    await app.page.goto("https://x.com/i/chat")
    await app.adapter.get_inbox(folder="requests")
    with pytest.raises(BrowserActionError):
        await app.adapter.get_conversation("10-51")
    assert app.page.url.endswith("/i/chat/requests/10-51")
    assert (await app.adapter.get_inbox())["folder"] == "inbox"
    assert app.page.url == "https://x.com/i/chat"


async def test_back_without_an_open_chat_keeps_the_unlocked_page(app):
    """Back can land on the chat that was open before Requests, with a fresh panel."""
    body = request_spa_document(back_outside=True, has_other=False)
    assert body.count(BACK_CLICK) == 1
    app.document("/i/chat", body.replace(BACK_CLICK, "back.onclick=()=>{folder='inbox';selection='all';selectedId='10-20';"
                                         "history.pushState(null,'','/i/chat/10-20');render();};"))
    await app.page.goto("https://x.com/i/chat")
    assert (await app.adapter.get_conversation("10-20"))["messages"][0]["text"] == "Main inbox note"
    await app.adapter.get_inbox(folder="requests")
    assert (await app.adapter.get_inbox())["folder"] == "inbox"
    assert (await app.adapter.get_conversation("10-20"))["messages"][0]["text"] == "Main inbox note"
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


async def test_back_that_leads_away_from_the_inbox_stops(app):
    body = request_spa_document(back_outside=True)
    assert body.count(BACK_CLICK) == 1
    app.document("/i/chat", body.replace(BACK_CLICK, "back.onclick=()=>{folder=folder==='other'?'requests':'other';"
                                         "history.pushState(null,'',paths[folder]);render();};"))
    await app.page.goto("https://x.com/i/chat")
    await app.adapter.get_inbox(folder="other")
    with pytest.raises(BrowserActionError, match="unsupported_dom") as caught:
        await asyncio.wait_for(app.adapter.get_inbox(), 20)
    assert "check=request_folder_back_timeout" in caught.value.detail


async def test_send_to_unaccepted_request_raises_acceptance_required_without_typing(app):
    app.document("/i/chat", request_spa_document())
    await app.page.goto("https://x.com/i/chat")
    with pytest.raises(BrowserActionError) as exc:
        await app.adapter.send_message("10-50", "Reply before accept")
    assert exc.value.reason == "acceptance_required"
    assert "check=send_message_acceptance_required" in exc.value.detail
    assert "url=https://x.com/i/chat/requests/10-50" in exc.value.detail
    assert await app.clicks() == 0
    assert await app.page.locator("html").get_attribute("data-accept-clicks") is None
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


async def test_send_to_writable_request_succeeds_directly(app):
    app.document("/i/chat", request_spa_document())
    await app.page.goto("https://x.com/i/chat")
    result = await app.adapter.send_message("10-51", "Direct reply to writable request")
    assert result["success"] is True
    assert result["conversation_id"] == "10-51"
    assert result["url"] == "https://x.com/i/chat/requests/10-51"
    assert result["message_id"] == _MSG_SENT
    assert await app.clicks() == 1
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


async def test_accept_request_moves_chat_to_main_inbox_and_allows_send_by_id(app):
    app.document("/i/chat", request_spa_document())
    await app.page.goto("https://x.com/i/chat")
    accepted = await app.adapter.manage_conversation("10-50", "accept_request")
    assert accepted["success"] is True
    assert accepted["evidence"]["observed"] == "writable_composer"
    assert await app.page.locator("html").get_attribute("data-accept-clicks") == "1"

    requests_after = await app.adapter.get_inbox(folder="requests")
    assert [row["conversation_id"] for row in requests_after["conversations"]] == ["10-51"]
    inbox_after = await app.adapter.get_inbox(folder="inbox")
    assert "10-50" in [row["conversation_id"] for row in inbox_after["conversations"]]

    await app.adapter.get_inbox(folder="requests")
    sent = await app.adapter.send_message("10-50", "Thanks for reaching out")
    assert sent["success"] is True
    assert sent["conversation_id"] == "10-50"
    assert sent["url"] == "https://x.com/i/chat/10-50"
    assert sent["message_id"] == _MSG_SENT
    assert await app.clicks() == 1
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


@pytest.mark.parametrize("has_other,expected_folders,expected_observed", [
    (True, "searched_folders=inbox,requests,other", "observed_ids=inbox:10-20|requests:10-50,10-51|other:10-60"),
    (False, "searched_folders=inbox,requests", "observed_ids=inbox:10-20|requests:10-50,10-51"),
])
async def test_missing_numeric_id_after_searching_folders_raises_with_detail(app, has_other, expected_folders, expected_observed):
    app.document("/i/chat", request_spa_document(has_other=has_other))
    await app.page.goto("https://x.com/i/chat")
    with pytest.raises(BrowserActionError) as exc:
        await app.adapter.get_conversation("10-99")
    assert exc.value.reason == "conversation_mismatch"
    assert "check=open_conversation_numeric_row_not_found" in exc.value.detail
    assert "expected_id=10-99" in exc.value.detail
    assert expected_folders in exc.value.detail
    assert expected_observed in exc.value.detail
    assert "dm-message-requests" in exc.value.detail
    assert await app.page.locator("html").get_attribute("data-row-clicks") is None
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


async def test_duplicate_request_row_raises_ambiguous_mismatch_without_clicking(app):
    app.document("/i/chat", request_spa_document(duplicate_request=True))
    await app.page.goto("https://x.com/i/chat")
    with pytest.raises(BrowserActionError) as exc:
        await app.adapter.get_conversation("10-50")
    assert exc.value.reason == "conversation_mismatch"
    assert "check=open_conversation_ambiguous_numeric_row" in exc.value.detail
    assert "expected_folder=requests" in exc.value.detail
    assert "match_count=2" in exc.value.detail
    assert "observed_ids=inbox:10-20|requests:10-50,10-51" in exc.value.detail
    assert await app.page.locator("html").get_attribute("data-row-clicks") is None
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


async def test_unread_filter_switches_explicitly_to_all_and_reports_switch_in_detail(app):
    app.document("/i/chat", request_spa_document(selection="unread"))
    await app.page.goto("https://x.com/i/chat")
    result = await app.adapter.get_conversation("10-20")
    assert result["conversation_id"] == "10-20"
    assert result["url"] == "https://x.com/i/chat/10-20"

    await app.page.goto("https://x.com/i/chat")
    with pytest.raises(BrowserActionError) as exc:
        await app.adapter.get_conversation("10-99")
    assert exc.value.reason == "conversation_mismatch"
    assert "switched_from_unread=True" in exc.value.detail
    assert "observed_ids=inbox:10-20|requests:10-50,10-51|other:10-60" in exc.value.detail


@pytest.mark.parametrize("accept_mode,expected_observed", [
    ("stay_writable", "writable_composer"),
    ("main_inbox", "main_inbox_row"),
])
async def test_accept_request_observes_in_place_composer_or_main_inbox_row(app, accept_mode, expected_observed):
    app.document("/i/chat", request_spa_document(accept_mode=accept_mode))
    await app.page.goto("https://x.com/i/chat")
    accepted = await app.adapter.manage_conversation("10-50", "accept_request")
    assert accepted["success"] is True
    assert accepted["evidence"]["observed"] == expected_observed
    assert await app.page.locator("html").get_attribute("data-accept-clicks") == "1"
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


async def test_accept_request_timeout_reports_prompt_testids_and_allowlisted_controls(app):
    app.adapter.action_confirmation_timeout_ms = 250
    try:
        app.document("/i/chat", request_spa_document(accept_mode="no_op"))
        await app.page.goto("https://x.com/i/chat")
        with pytest.raises(BrowserActionError) as exc:
            await app.adapter.manage_conversation("10-50", "accept_request")
    finally:
        app.adapter.action_confirmation_timeout_ms = 15000
    assert exc.value.reason == "outcome_unknown"
    detail = exc.value.detail
    assert "check=accept_request_observe_timeout" in detail
    assert "url=https://x.com/i/chat/requests/10-50" in detail
    assert "request_folder=requests" in detail
    assert "reply_state=prompt" in detail
    assert "prompt_controls=button:Accept,button:Delete,button:Block" in detail
    assert "testids=dm-message-request-prompt,dm-message-request-accept-button" in detail
    assert "Private Sender Label" not in detail


async def test_accept_request_dialog_timeout_reports_dialog_controls_and_testids(app):
    app.adapter.action_confirmation_timeout_ms = 250
    try:
        app.document("/i/chat", request_spa_document(accept_mode="confirm_dialog"))
        await app.page.goto("https://x.com/i/chat")
        with pytest.raises(BrowserActionError) as exc:
            await app.adapter.manage_conversation("10-50", "accept_request")
    finally:
        app.adapter.action_confirmation_timeout_ms = 15000
    assert exc.value.reason == "outcome_unknown"
    detail = exc.value.detail
    assert "check=accept_request_observe_timeout" in detail
    assert "dialog_count=1" in detail
    assert "dialog_controls=button:Accept,button:Cancel" in detail
    assert "dm-accept-confirm-sheet" in detail
    assert "Secret Dialog Text" not in detail
    assert "Private Sender Label" not in detail


async def test_accept_request_clicks_past_file_drop_overlay_via_dom_click(app):
    app.document("/i/chat", request_spa_document(overlay="dm-file-drop-overlay"))
    await app.page.goto("https://x.com/i/chat")
    accepted = await app.adapter.manage_conversation("10-50", "accept_request")
    assert accepted["success"] is True
    assert accepted["evidence"]["observed"] == "writable_composer"
    assert accepted["evidence"]["click_method"] == "dom"
    assert accepted["evidence"]["intercept_testid"] == "dm-file-drop-overlay"
    assert await app.page.locator("html").get_attribute("data-accept-clicks") == "1"


async def test_accept_request_clicks_past_bottom_bar_chrome_via_dom_click(app):
    app.document("/i/chat", request_spa_document(bottom_bar=True))
    await app.page.goto("https://x.com/i/chat")
    accepted = await app.adapter.manage_conversation("10-50", "accept_request")
    assert accepted["success"] is True
    assert accepted["evidence"]["observed"] == "writable_composer"
    assert accepted["evidence"]["click_method"] == "dom"
    assert accepted["evidence"]["intercept_testid"] == "BottomBar"
    assert await app.page.locator("html").get_attribute("data-accept-clicks") == "1"


async def test_accept_request_bottom_bar_with_dialog_fails_closed(app):
    app.adapter.action_confirmation_timeout_ms = 600
    try:
        app.document("/i/chat", request_spa_document(bottom_bar=True, extra_dialog=True))
        await app.page.goto("https://x.com/i/chat")
        with pytest.raises(BrowserActionError) as exc:
            await app.adapter.manage_conversation("10-50", "accept_request")
    finally:
        app.adapter.action_confirmation_timeout_ms = 15000
    assert exc.value.reason == "outcome_unknown"
    assert "check=accept_request_click_error" in exc.value.detail
    assert "click_blocker=intercepted" in exc.value.detail
    assert "intercept_testid=BottomBar" in exc.value.detail
    assert "dialog_count=1" in exc.value.detail
    assert await app.page.locator("html").get_attribute("data-accept-clicks") is None


@pytest.mark.parametrize("overlay", ["unknown-interceptor", "dialog-interceptor"])
async def test_accept_request_unknown_or_dialog_interceptor_fails_closed_with_detail(app, overlay):
    app.adapter.action_confirmation_timeout_ms = 600
    try:
        app.document("/i/chat", request_spa_document(overlay=overlay))
        await app.page.goto("https://x.com/i/chat")
        with pytest.raises(BrowserActionError) as exc:
            await app.adapter.manage_conversation("10-50", "accept_request")
    finally:
        app.adapter.action_confirmation_timeout_ms = 15000
    assert exc.value.reason == "outcome_unknown"
    detail = exc.value.detail
    assert "check=accept_request_click_error" in detail
    assert "click_blocker=intercepted" in detail
    assert f"intercept_testid={overlay}" in detail
    assert await app.page.locator("html").get_attribute("data-accept-clicks") is None


async def test_accept_request_disabled_button_under_overlay_fails_closed(app):
    app.document("/i/chat", request_spa_document(overlay="dm-file-drop-overlay", accept_disabled=True))
    await app.page.goto("https://x.com/i/chat")
    with pytest.raises(BrowserActionError) as exc:
        await app.adapter.manage_conversation("10-50", "accept_request")
    assert exc.value.reason == "feature_unavailable"
    assert "check=accept_request_button_disabled" in exc.value.detail
    assert await app.page.locator("html").get_attribute("data-accept-clicks") is None


async def test_accept_request_dom_click_timeout_retains_trial_diagnostics(app):
    app.adapter.action_confirmation_timeout_ms = 500
    try:
        app.document("/i/chat", request_spa_document(overlay="dm-file-drop-overlay", accept_mode="no_op"))
        await app.page.goto("https://x.com/i/chat")
        with pytest.raises(BrowserActionError) as exc:
            await app.adapter.manage_conversation("10-50", "accept_request")
    finally:
        app.adapter.action_confirmation_timeout_ms = 15000
    assert exc.value.reason == "outcome_unknown"
    detail = exc.value.detail
    assert "check=accept_request_observe_timeout" in detail
    assert "click_method=dom" in detail
    assert "click_blocker=intercepted" in detail
    assert "intercept_testid=dm-file-drop-overlay" in detail
    assert await app.page.locator("html").get_attribute("data-accept-clicks") == "1"


async def test_send_message_clicks_past_bottom_bar_chrome_via_dom_click(app):
    app.document("/i/chat", request_spa_document(bottom_bar=True))
    await app.page.goto("https://x.com/i/chat")
    result = await app.adapter.send_message("10-20", "Reply past bottom bar")
    assert result["success"] is True
    assert result["status"] == "confirmed"
    assert result["message_id"] == _MSG_SENT
    assert result["click_method"] == "dom"
    assert result["intercept_testid"] == "BottomBar"
    assert await app.clicks() == 1
    assert await app.page.locator('[data-testid="dm-composer-textarea"]').input_value() == ""
    convo = await app.adapter.get_conversation("10-20")
    assert convo["messages"][-1]["text"] == "Reply past bottom bar"


async def test_send_message_bottom_bar_with_dialog_fails_closed_with_send_diagnostics(app):
    app.document("/i/chat", request_spa_document(bottom_bar=True, extra_dialog=True))
    await app.page.goto("https://x.com/i/chat")
    secret_text = "Private message text must never appear in diagnostics"
    with pytest.raises(BrowserActionError) as exc:
        await app.adapter.send_message("10-20", secret_text)
    assert exc.value.reason == "outcome_unknown"
    detail = exc.value.detail
    assert "check=send_message_click_error" in detail
    assert "stage=click" in detail
    assert "url=https://x.com/i/chat/10-20" in detail
    assert "request_folder=none" in detail
    assert "click_blocker=intercepted" in detail
    assert "intercept_testid=BottomBar" in detail
    assert "in_viewport=True" in detail
    assert "dialog_count=1" in detail
    assert "testids=dm-composer-container,dm-composer-textarea,dm-composer-send-button" in detail
    assert secret_text not in detail
    assert await app.clicks() == 0


async def test_send_message_unknown_interceptor_fails_closed_with_send_diagnostics(app):
    app.document("/i/chat", request_spa_document(overlay="unknown-interceptor"))
    await app.page.goto("https://x.com/i/chat")
    secret_text = "Do not leak send text"
    with pytest.raises(BrowserActionError) as exc:
        await app.adapter.send_message("10-20", secret_text)
    assert exc.value.reason == "outcome_unknown"
    detail = exc.value.detail
    assert "check=send_message_click_error" in detail
    assert "stage=click" in detail
    assert "click_blocker=intercepted" in detail
    assert "intercept_testid=unknown-interceptor" in detail
    assert "testids=dm-composer-container,dm-composer-textarea,dm-composer-send-button" in detail
    assert secret_text not in detail
    assert await app.clicks() == 0


async def test_send_message_reuses_exact_restored_draft_without_retyping_past_bottom_bar(app):
    draft = "Hey bro, sorry for the late reply"
    app.document("/i/chat", request_spa_document(bottom_bar=True, draft=draft))
    await app.page.goto("https://x.com/i/chat")
    result = await app.adapter.send_message("10-20", draft)
    assert result["success"] is True
    assert result["reused_draft"] is True
    assert result["click_method"] == "dom"
    assert result["intercept_testid"] == "BottomBar"
    assert await app.page.locator("html").get_attribute("data-composer-inputs") is None
    assert await app.clicks() == 1
    assert await app.page.locator('[data-testid="dm-composer-textarea"]').input_value() == ""
    convo = await app.adapter.get_conversation("10-20")
    assert convo["messages"][-1]["text"] == draft


async def test_send_message_preserves_different_restored_draft_and_never_sends(app):
    app.document("/i/chat", request_spa_document(bottom_bar=True, draft="Stale unsent draft"))
    await app.page.goto("https://x.com/i/chat")
    with pytest.raises(BrowserActionError) as exc:
        await app.adapter.send_message("10-20", "Fresh reply")
    assert exc.value.reason == "composer_not_empty"
    assert await app.clicks() == 0
    assert await app.page.locator('[data-testid="dm-composer-textarea"]').input_value() == "Stale unsent draft"


async def test_accept_then_send_past_bottom_bar_end_to_end(app):
    app.document("/i/chat", request_spa_document(bottom_bar=True))
    await app.page.goto("https://x.com/i/chat")
    accepted = await app.adapter.manage_conversation("10-50", "accept_request")
    assert accepted["success"] is True
    assert accepted["evidence"]["click_method"] == "dom"
    assert accepted["evidence"]["intercept_testid"] == "BottomBar"
    sent = await app.adapter.send_message("10-50", "Reply after accepting request")
    assert sent["success"] is True
    assert sent["click_method"] == "dom"
    assert sent["intercept_testid"] == "BottomBar"
    assert await app.clicks() == 1
    convo = await app.adapter.get_conversation("10-50")
    assert convo["messages"][-1]["text"] == "Reply after accepting request"


def embed_load_error_document(
    *,
    has_button=True,
    clears_on_click=True,
    error_text="Something went wrong loading Chat. Please try again.",
    bottom_bar=False,
    conversation_mode=False,
    folder_error=False,
):
    """Contract fixture for X's xchatEmbedLoadError inside an open shadow root."""
    cfg = json.dumps({
        "hasButton": has_button,
        "clearsOnClick": clears_on_click,
        "errorText": error_text,
        "bottomBar": bottom_bar,
        "conversationMode": conversation_mode,
        "folderError": folder_error,
        "msgId": _MSG_INBOX,
    })
    return """<div data-testid="AppTabBar_DirectMessage_Link">DM</div>
      <div data-testid="AppTabBar_More_Menu">More</div>
      <div data-testid="xchatEmbedRoute" id="chat-host"></div>
      <div data-testid="xchatEmbedOverlays" style="width:1px;height:1px">.</div>
      <script>
      const cfg=CFG;
      const shadow=document.querySelector('#chat-host').attachShadow({mode:'open'});
      const renderInbox=()=>{
        shadow.innerHTML='<section data-testid="dm-inbox-panel">' +
          (cfg.folderError ? '<button data-testid="dm-inbox-dropdown-trigger">All</button>' : '') +
          '<div data-testid="dm-conversation-list">' +
          '<div data-testid="dm-conversation-item-10:20"><a href="/i/chat/10-20">Alice\\nMain inbox note</a></div>' +
          '</div></section>';
        if(cfg.folderError){
          const panel=shadow.querySelector('[data-testid="dm-inbox-panel"]');
          const trigger=panel.querySelector('[data-testid="dm-inbox-dropdown-trigger"]');
          trigger.onclick=()=>{
            const menu=document.createElement('div');menu.dataset.testid='dm-inbox-dropdown-content';menu.setAttribute('role','menu');
            const req=document.createElement('button');req.dataset.testid='dm-inbox-dropdown-requests';
            req.setAttribute('role','menuitemradio');req.setAttribute('aria-checked','false');req.textContent='Requests';
            req.onclick=()=>{
              history.pushState(null,'','/i/chat/requests');
              renderError(()=>{
                shadow.innerHTML='<section data-testid="dm-message-requests">' +
                  '<div data-testid="dm-message-requests-scroller">' +
                  '<div data-testid="dm-message-request-item-10:50"><a href="/i/chat/requests/10-50">Member\\nReq note</a></div>' +
                  '</div></section>';
              });
            };
            menu.append(req);panel.append(menu);
          };
        }
      };
      const renderConversation=()=>{
        shadow.innerHTML='<section data-testid="dm-conversation-panel">' +
          '<header data-testid="dm-conversation-header"><a href="https://x.com/alice">@alice</a></header>' +
          '<div data-dm-item-key="'+cfg.msgId+'"><div data-dm-message-row="'+cfg.msgId+'" data-testid="message-'+cfg.msgId+'" data-send-status="sent">' +
          '<div data-dm-message-focus-target><div data-testid="message-text-'+cfg.msgId+'">Recovered chat message</div></div></div></div>' +
          '<textarea data-testid="dm-composer-textarea"></textarea></section>';
      };
      const renderError=(onRecover)=>{
        shadow.innerHTML='';
        const box=document.createElement('div');box.dataset.testid='xchatEmbedLoadError';
        if(cfg.bottomBar){box.style.cssText='position:fixed;left:0;right:0;bottom:0;height:80px;z-index:10;background:#fff;';}
        const msg=document.createElement('p');msg.textContent=cfg.errorText;box.append(msg);
        if(cfg.hasButton){
          const btn=document.createElement('button');btn.textContent='Retry';
          btn.onclick=()=>{
            document.documentElement.dataset.retryClicks=String(Number(document.documentElement.dataset.retryClicks||0)+1);
            if(cfg.clearsOnClick){setTimeout(onRecover,25);}
          };
          box.append(btn);
        }
        shadow.append(box);
        if(cfg.bottomBar&&!document.querySelector('[data-testid="BottomBar"]')){
          const bar=document.createElement('div');bar.dataset.testid='BottomBar';
          bar.style.cssText='position:fixed;left:0;right:0;bottom:0;height:120px;z-index:40;';
          bar.innerHTML='<div style="width:100%;height:100%"><a data-testid="AppTabBar_Home_Link" href="/home" style="display:inline-block;width:100%;height:100%">Home</a></div>';
          document.body.append(bar);
        }
      };
      if(cfg.folderError){renderInbox();}
      else if(cfg.conversationMode){renderError(renderConversation);}
      else{renderError(renderInbox);}
      </script>""".replace("CFG", cfg)


async def test_chat_embed_load_error_retry_button_recovers_inbox(app):
    app.document("/i/chat", embed_load_error_document(has_button=True, clears_on_click=True, bottom_bar=True))
    result = await app.adapter.get_inbox()
    assert result["count"] == 1
    assert result["conversations"][0]["conversation_id"] == "10-20"
    assert app.adapter._last_embed_recoveries == 1
    assert app.adapter._last_embed_recovery == "button"
    assert await app.page.locator("html").get_attribute("data-retry-clicks") == "1"
    assert [r[1] for r in app.requests if r[2] == "document"] == ["/i/chat"]


async def test_chat_embed_load_error_without_button_reloads_and_recovers_inbox(app):
    loads = 0
    error_doc = (
        '<!doctype html><meta charset="utf-8"><button data-testid="SideNav_AccountSwitcher_Button">Account</button>'
        + embed_load_error_document(has_button=False)
    )
    ok_doc = (
        '<!doctype html><meta charset="utf-8"><button data-testid="SideNav_AccountSwitcher_Button">Account</button>'
        + request_spa_document()
    )

    def serve():
        nonlocal loads
        loads += 1
        return error_doc if loads == 1 else ok_doc

    app.documents["/i/chat"] = serve
    result = await app.adapter.get_inbox()
    assert result["count"] == 1
    assert result["conversations"][0]["conversation_id"] == "10-20"
    assert app.adapter._last_embed_recoveries == 1
    assert app.adapter._last_embed_recovery == "reload"
    assert loads == 2


@pytest.mark.parametrize("has_button,expected_recovery", [(True, "button"), (False, "reload")])
async def test_chat_embed_load_error_persistent_raises_chat_unavailable_fast(app, has_button, expected_recovery):
    app.document(
        "/i/chat",
        embed_load_error_document(
            has_button=has_button,
            clears_on_click=False,
            error_text="Chat service temporarily unavailable. Try again shortly.",
        ),
    )
    previous_timeout = app.adapter.messaging_timeout_ms
    app.adapter.messaging_timeout_ms = 60_000
    started = time.monotonic()
    try:
        with pytest.raises(BrowserActionError) as exc:
            await app.adapter.get_inbox()
    finally:
        app.adapter.messaging_timeout_ms = previous_timeout
    elapsed = time.monotonic() - started
    assert elapsed < 10.0
    assert exc.value.reason == "chat_unavailable"
    detail = exc.value.detail
    assert "check=chat_embed_load_error" in detail
    assert "url=https://x.com/i/chat" in detail
    assert "recoveries=2" in detail
    assert f"recovery={expected_recovery}" in detail
    assert "embed_error=Chat service temporarily unavailable. Try again shortly." in detail
    assert "testids=xchatEmbedLoadError,xchatEmbedRoute,xchatEmbedOverlays" in detail


@pytest.mark.parametrize("pin_mode", ["standard", "segmented"])
async def test_chat_embed_load_error_reload_to_pin_raises_pin_required(app, pin_mode):
    loads = 0
    error_doc = (
        '<!doctype html><meta charset="utf-8"><button data-testid="SideNav_AccountSwitcher_Button">Account</button>'
        + embed_load_error_document(has_button=False)
    )
    if pin_mode == "standard":
        pin_doc = (
            '<!doctype html><meta charset="utf-8"><button data-testid="SideNav_AccountSwitcher_Button">Account</button>'
            '<main><h1>Enter your PIN</h1><input type="password" inputmode="numeric" name="pin"></main>'
        )
    else:
        pin_doc = (
            '<!doctype html><meta charset="utf-8"><button data-testid="SideNav_AccountSwitcher_Button">Account</button>'
            '<div id="host"></div><script>'
            'history.replaceState(null,"","/i/chat/pin/recovery");'
            'const s=document.querySelector("#host").attachShadow({mode:"open"});'
            's.innerHTML="<h1>Enter Passcode</h1>" + [1,2,3,4].map(i=>'
            '\'<input type="text" inputmode="numeric" maxlength="1" pattern="[0-9]*" aria-label="Digit \'+i+\' of 4">\').join("");'
            '</script>'
        )

    def serve():
        nonlocal loads
        loads += 1
        return error_doc if loads == 1 else pin_doc

    app.documents["/i/chat"] = serve
    with pytest.raises(BrowserBlocked) as exc:
        await app.adapter.get_inbox()
    assert exc.value.reason == "pin_required"
    assert loads == 2


async def test_chat_embed_load_error_recovers_on_conversation_view_and_folder_switch(app):
    app.document("/i/chat/10-20", embed_load_error_document(has_button=True, clears_on_click=True, conversation_mode=True))
    convo = await app.adapter.get_conversation("https://x.com/i/chat/10-20")
    assert convo["conversation_id"] == "10-20"
    assert convo["messages"][0]["text"] == "Recovered chat message"
    assert app.adapter._last_embed_recoveries == 1

    app.document("/i/chat", embed_load_error_document(has_button=True, clears_on_click=True, folder_error=True))
    await app.page.goto("https://x.com/i/chat")
    reqs = await app.adapter.get_inbox(folder="requests")
    assert [row["conversation_id"] for row in reqs["conversations"]] == ["10-50"]
    assert app.adapter._last_embed_recoveries == 1
