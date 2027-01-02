"""Bounded X DOM reads and single-attempt writes using native Playwright.

Selectors intentionally fail closed when X changes. Successful writes carry
observed DOM evidence; a click alone never constitutes success.
"""
import asyncio
import functools
import json
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from xuse.models import MediaItem, ScrapedTweet

from .analytics import AnalyticsMixin
from .errors import BrowserActionError, BrowserBlocked, SessionError
from .messaging import MessagingMixin
from .notifications import NotificationsMixin
from .controls import ControlsMixin

_HANDLE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
_STATUS = re.compile(r"^/(?:[A-Za-z0-9_]{1,15}|i/web)/status/([0-9]+)(?:/(?:photo|video)/[0-9]+)?/?$")
_POST_LINK = re.compile(r"/status/[0-9]")
_COUNT = re.compile(r"(?<![0-9.,])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([KMB])?(?![0-9.,])", re.I)
_LEGACY_CARD = 'article[data-testid="tweet"]'
_MODERN_CARD = 'article:not([data-testid="tweet"]):has([data-post-avatar])'
_CARD = _LEGACY_CARD + ', ' + _MODERN_CARD
_EMBEDDED = '[data-slot="embedded-tweet-frame"], [data-testid="quoteTweet"], div[role="link"]'
_UNFRAMED_CARD = ':is(' + _CARD + '):not(:is(' + _EMBEDDED + ') *)'
_QUOTED_POST = ('[data-slot="embedded-tweet-frame"], [data-testid="quoteTweet"], '
                'div[role="link"]:has(time:visible, [data-testid="tweetText"]:visible)')
_MODERN_OWN = ':not(article article *):not(:is(' + _EMBEDDED + ') *)'
_WRITTEN = 'div[dir="auto"][lang], [id$="-text"], [id$="-attachments"], [id$="-social"], [id$="-reply"]'
_QUOTED_DESCENDANTS = '[data-testid="quoteTweet"] *, div[role="link"] *, article[data-testid="tweet"] article[data-testid="tweet"] *'
_PRIMARY_TIME = 'time:not(' + _QUOTED_DESCENDANTS + '):not(:is(' + _EMBEDDED + ') *)'
_MODERN_CONTROLS = {
    "reply": '[data-engagement-action="reply"] button',
    "like": '[data-engagement-action="like"] button[aria-pressed="false"]',
    "unlike": '[data-engagement-action="like"] button[aria-pressed="true"]',
    "bookmark": '[data-engagement-action="bookmark"] button[aria-pressed="false"]',
    "removeBookmark": '[data-engagement-action="bookmark"] button[aria-pressed="true"]',
    "retweet": '[data-engagement-action="retweet"] button[aria-pressed="false"]',
    "unretweet": '[data-engagement-action="retweet"] button[aria-pressed="true"]',
}
_MODERN_MENU_ITEMS = {"retweetConfirm": "Repost", "unretweetConfirm": "Undo repost"}
# The new app's composer is a dialog with one plain textarea and an exact Post or Reply button.
_MODERN_COMPOSER = '[role="dialog"]:visible:has(form textarea)'
_DRAFT_MEDIA = ('[aria-label*="attachment" i], [id$="-attachments"], video, img[src^="blob:"], '
                'img[src*="pbs.twimg.com/media/"], button[aria-label^="Remove" i]')
# The last check runs inside the click itself, before the app can handle the event.
_SEND_GUARD = """(button, expected) => {
  const form = button.closest('form'), box = form.querySelector('textarea'), dialog = button.closest('[role="dialog"]');
  const inside = selector => dialog.querySelectorAll(selector).length;
  const posts = inside('article'), media = inside(expected.media);
  const state = {clicked: false, blocked: false, links: []};
  const unchanged = event => location.href === expected.route && event.composedPath().includes(button) &&
    button.form === form && box.form === form && form.querySelectorAll('textarea').length === 1 && box.isConnected &&
    box.value === expected.text && inside('article') === posts && inside(expected.media) === media;
  const check = event => {
    if (!event.isTrusted) return;
    removeEventListener('click', check, true);
    if (unchanged(event)) {
      state.links = [...document.querySelectorAll('a[href*="/status/"]')].map(a => a.getAttribute('href'));
      state.clicked = true;
      return;
    }
    state.blocked = true;
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  addEventListener('click', check, true);
  return state;
}"""
_TOASTS = """nodes => nodes.filter(node => node.getClientRects().length).slice(0, 16).map(node => ({
  text: node.innerText, links: [...node.querySelectorAll('a[href*="/status/"]')].slice(0, 8).map(a => a.getAttribute('href'))}))"""
_SENT = re.compile(r"\bYour (?:post|reply) was sent\b", re.I)
_MODERN_TOAST = '[data-sonner-toast], section[aria-label^="Notifications"] li'
_MODERN_FOLLOW = 'main button[aria-label="{} @{}" i]:not(article *):not(aside *):visible'
# X names the state by its action: the button of a followed account reads "Unfollow @name".
_MODERN_RELATION = r"""handle => [...document.querySelectorAll('main button[aria-label]')]
  .filter(node => !node.closest('article, aside') && node.getClientRects().length && getComputedStyle(node).visibility === 'visible')
  .map(node => node.getAttribute('aria-label').trim().toLowerCase())
  .filter(label => label.endsWith(' @' + handle.toLowerCase()))
  .map(label => label.slice(0, label.lastIndexOf(' @')))
  .filter(state => /^(?:follow|follow back|following|unfollow|requested|pending|cancel(?: follow)? request|unblock|blocked)$/.test(state))"""
# The server sends finished markup, and React attaches to it seconds later. A click before that does nothing.
_MODERN_LIVE = """node => !document.documentElement.hasAttribute('data-app-version') ||
  Object.keys(node).some(key => key.startsWith('__reactProps'))"""
_URL = re.compile(r"https?://\S+", re.I)
_CLOCK_SKEW = timedelta(seconds=2)
_MODERN_CONNECTIONS = r"""limit => {
  const label = /^(?:Follow|Follow back|Following|Unfollow|Requested|Pending|Unblock|Blocked) @([A-Za-z0-9_]{1,15})$/;
  const visible = node => !!node.getClientRects().length && getComputedStyle(node).visibility === 'visible';
  const main = [...document.querySelectorAll('main')].filter(visible);
  if (main.length !== 1) return null;
  const tabs = [...main[0].querySelectorAll('[role="tab"][aria-selected="true"]')].filter(visible);
  if (tabs.length > 1 || tabs.some(tab => new URL(tab.getAttribute('href') || '', location.href).pathname.toLowerCase() !==
    location.pathname.replace(/\/$/, '').toLowerCase())) return null;
  const title = /^(?:who to follow|you might like|suggested|recommended)/i;
  const headings = [...main[0].querySelectorAll('h2, h3, [role="heading"]')];
  const suggested = node => title.test((node.closest('section, [role="region"]')?.getAttribute('aria-label') || '').trim()) ||
    title.test((headings.filter(h => h.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING).pop()?.textContent || '').trim());
  const owned = node => [...node.querySelectorAll('button[aria-label]')].filter(button =>
    label.test(button.getAttribute('aria-label')) && visible(button) && !button.closest('article, aside') && !suggested(button));
  const rows = [], seen = new Set();
  for (const button of owned(main[0]).slice(0, 100)) {
    const handle = button.getAttribute('aria-label').match(label)[1].toLowerCase();
    if (seen.has(handle)) continue;
    let row = button;
    while (row.parentElement !== main[0] && owned(row.parentElement).length === 1 &&
      !row.parentElement.querySelector('[role="tablist"], h1')) row = row.parentElement;
    const identity = [...row.querySelectorAll('a[href]')].some(a =>
      a.getAttribute('href').toLowerCase() === '/' + handle && a.textContent.trim().toLowerCase() === '@' + handle);
    if (!identity) return null;
    seen.add(handle);
    rows.push({handle, visible_text:row.innerText.slice(0, 2000)});
    if (rows.length >= limit) break;
  }
  return rows;
}"""
_ELIGIBLE_CARD = r"""card => {
  const legacy = card.matches('article[data-testid="tweet"]');
  if (!card.getClientRects().length || card.parentElement.closest(legacy ?
    'article[data-testid="tweet"], [data-testid="quoteTweet"], div[role="link"], ' +
    'aside, [data-testid="sidebarColumn"], [role="dialog"], ' +
    '[data-testid="placementTracking"], [data-testid="promotedTweet"]' :
    'article, aside, [data-testid="sidebarColumn"], [role="dialog"], [data-slot="embedded-tweet-frame"], div[role="link"], ' +
    '[data-testid="placementTracking"], [data-testid="promotedTweet"], [data-testid="quoteTweet"]')) return false;
  for (let node=card; node; node=node.parentElement) {
    const style=getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' ||
        style.visibility === 'collapse' || style.opacity === '0') return false;
  }
  if (!legacy) return ![...card.querySelectorAll('span, div')].some(node =>
    node.closest('article') === card && !node.closest('[data-slot="embedded-tweet-frame"], div[role="link"]') &&
    ((/-promoted$/.test(node.id) && (node.childElementCount || node.textContent.trim())) || (!node.children.length &&
    !node.closest('a, div[dir="auto"][lang], [id$="-author"]') &&
    /^(?:Ad|Promoted)$/.test(node.textContent.trim()))));
  const markers=[...card.querySelectorAll(
    '[data-testid="promotedIndicator"], [data-testid="ad"], [data-testid="socialContext"]'
  )].filter(node => node.closest('article[data-testid="tweet"]') === card &&
    !node.closest('[data-testid="quoteTweet"], div[role="link"]'));
  return !markers.some(node => node.dataset.testid !== 'socialContext' ||
    /^(?:Ad|Promoted)$/i.test(node.textContent.trim()));
}"""


def validate_x_url(value):
    if not isinstance(value, str) or len(value) > 8192 or any(ord(c) < 32 for c in value):
        raise BrowserActionError("invalid_url")
    try:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or parsed.hostname != "x.com" or parsed.port not in (None, 443) or parsed.username is not None or parsed.password is not None:
            raise ValueError()
    except ValueError:
        raise BrowserActionError("invalid_url") from None
    return value


def status_id(value):
    """Extract only a genuine X permalink, with exact numeric ID boundaries."""
    if not isinstance(value, str):
        return None
    try:
        value = urljoin("https://x.com", value)
        validate_x_url(value)
        match = _STATUS.fullmatch(urlsplit(value).path)
        return match.group(1) if match else None
    except BrowserActionError:
        return None


def _handle(value):
    if not isinstance(value, str) or not _HANDLE.fullmatch(value.removeprefix("@")):
        raise BrowserActionError("invalid_input")
    return value.removeprefix("@")


def _limit(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
        raise BrowserActionError("invalid_input")
    return value


def _count(value):
    text = str(value or "")
    match = _COUNT.search(text)
    if not match:
        return None if re.search("[0-9]", text) else 0
    try:
        return round(float(match.group(1).replace(",", "")) * {"": 1, "k": 1000, "m": 1000000, "b": 1000000000}[(match.group(2) or "").lower()])
    except (ValueError, OverflowError):
        return 0


def _https(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme == "https" and parsed.hostname else None
    except ValueError:
        return None


def _posted_at(tweet_id):
    """Creation time held in a snowflake post ID; older IDs were sequential."""
    value = int(tweet_id)
    if not 29700859247 < value < 1 << 63:
        return None
    created = datetime.fromtimestamp(((value >> 22) + 1288834974657) / 1000, tz=timezone.utc)
    return created if created < datetime.now(timezone.utc) + timedelta(days=1) else None


def _shown_text(text):
    """Collapse the spaces X may change, but keep every line break and paragraph."""
    lines = "\n".join(" ".join(line.split()) for line in text.strip().splitlines())
    return re.sub(r"\n{3,}", "\n\n", lines)


def _sent_text(text):
    """Return a pattern for all of a sent text, and the site of a final link.

    X shortens links but keeps their site. It can also move a final link out of
    the text into a card, and then the card must name that site.
    """
    shown = _shown_text(text)
    parts, sites = _URL.split(shown), [re.sub(r"^www\.", "", urlsplit(url).netloc.lower()) for url in _URL.findall(shown)]
    if not any(part.strip() for part in parts):
        return None, None
    pattern = re.escape(parts[0])
    for site, part in zip(sites, parts[1:]):
        pattern += r"(?:https?://)?(?:www\.)?" + re.escape(site) + r"(?![\w.-]*\w)\S*" + re.escape(part)
    final = sites[-1] if sites and not parts[-1] else None
    return re.compile(pattern, re.I if sites else 0), final


def tweet_from_snapshot(data):
    """Convert a credential-free card snapshot to the existing ScrapedTweet model."""
    if not isinstance(data, dict):
        return None
    permalink = urljoin("https://x.com", str(data.get("status_url") or ""))
    tweet_id = status_id(permalink)
    text = data.get("text")
    if not tweet_id or not isinstance(text, str):
        return None
    created = None
    if data.get("created_at"):
        try:
            created = datetime.fromisoformat(data["created_at"].replace("Z", "+00:00"))
        except (ValueError, TypeError, AttributeError):
            pass
    if created is None:
        created = _posted_at(tweet_id)
    media = []
    seen = set()
    for item in (data.get("media") or [])[:16]:
        if not isinstance(item, dict):
            continue
        url = _https(item.get("url"))
        if url and url not in seen and item.get("type") in ("image", "video"):
            try:
                media.append(MediaItem(type=item["type"], url=url, alt_text=item.get("alt_text"),
                                       poster_url=_https(item.get("poster_url")),
                                       source_url=_https(item.get("source_url"))))
                seen.add(url)
            except ValueError:
                continue
    handle = data.get("handle")
    path = urlsplit(permalink).path.split("/")
    path_handle = path[1] if path[1:3] != ["i", "web"] else None
    if (isinstance(handle, str) and _HANDLE.fullmatch(handle.removeprefix("@"))
            and path_handle is not None and handle.removeprefix("@").lower() != path_handle.lower()):
        return None
    if not isinstance(handle, str) or not _HANDLE.fullmatch(handle.removeprefix("@")):
        handle = "@" + path_handle if path_handle and _HANDLE.fullmatch(path_handle) else None
    try:
        return ScrapedTweet(
            tweet_id=tweet_id, tweet_url=permalink,
            user_handle=handle, user_name=data.get("name"), text_content=text,
            user_is_verified=bool(data.get("verified")), created_at=created,
            reply_count=_count(data["reply_count"]) if data.get("reply_count") is not None else None,
            retweet_count=_count(data["retweet_count"]) if data.get("retweet_count") is not None else None,
            like_count=_count(data["like_count"]) if data.get("like_count") is not None else None,
            view_count=_count(data["view_count"]) if data.get("view_count") is not None else None,
            profile_image_url=_https(data.get("profile_image_url")), media=media,
            embedded_media_urls=[item.url for item in media],
            tags=re.findall(r"(?<!\w)#[\w]+", text),
            mentions=re.findall(r"(?<!\w)@[A-Za-z0-9_]{1,15}\b", text),
            is_thread_candidate=bool(re.search(r"(?:\bthread\b|\b1/\d+\b|ðŸ§µ)", text, re.I)),
        )
    except (ValueError, TypeError):
        return None


_LEGACY_SNAPSHOT = r"""card => {
  const own = node => node.closest('article') === card && !node.closest('@EMBEDDED@');
  const first = selector => [...card.querySelectorAll(selector)].find(own);
  const time = first('time');
  const primary = time && time.closest('a[href*="/status/"]');
  const text = first('[data-testid="tweetText"]');
  const user = first('[data-testid="User-Name"]');
  const strings = user ? [...user.querySelectorAll('span')].map(x => x.textContent) : [];
  const handle = strings.find(x => /^@[A-Za-z0-9_]{1,15}$/.test(x)) || null;
  const count = name => {
    const node = first(`[data-testid="${name}"]`);
    return node ? (node.textContent || node.getAttribute('aria-label') || '') : null;
  };
  const media = [...card.querySelectorAll('[data-testid="tweetPhoto"] img')]
    .filter(own)
    .map(x => ({type:'image',url:x.src,alt_text:x.alt || null}));
  for (const video of card.querySelectorAll('video')) {
    if (own(video)) {
      const src = video.currentSrc || video.src ||
        (video.querySelector('source[src]') || {}).src || null;
      const source = src && src.startsWith('https://') ? src : null;
      media.push({type:'video',url:video.poster || source,poster_url:video.poster || null,
        source_url:source,alt_text:video.getAttribute('aria-label') || null});
    }
  }
  const avatar = first('[data-testid^="UserAvatar-Container"] img');
  const analytics = first('a[href$="/analytics"]');
  return {status_url:primary && primary.getAttribute('href'),
    text:text ? text.innerText : '', handle,
    name:strings.find(x => x && !x.startsWith('@') && x !== 'Â·') || null,
    created_at:time && time.getAttribute('datetime'),
    verified:!!(user && user.querySelector('[data-testid="icon-verified"]')),
    reply_count:count('reply'),retweet_count:count('retweet') ?? count('unretweet'),
    like_count:count('like') ?? count('unlike'),view_count:analytics ? analytics.textContent : null,
    profile_image_url:avatar && avatar.src, media};
}""".replace("@EMBEDDED@", _EMBEDDED)
_MODERN_SNAPSHOT = r"""card => {
  const own = node => node.closest('article') === card && !node.closest('@EMBEDDED@');
  const all = selector => [...card.querySelectorAll(selector)].filter(own);
  const stamps = all('a[id$="-time"][href*="/status/"]');
  const key = stamps.length ? stamps[0].id.slice(0, -'-time'.length) : null;
  const part = suffix => key === null ? null : all('[id]').find(node => node.id === key + suffix) || null;
  const links = stamps.length ? stamps : all('a[href]').filter(a => !a.closest('@WRITTEN@') &&
    /^\/[A-Za-z0-9_]{1,15}\/status\/[0-9]+$/.test(a.getAttribute('href')));
  const time = new Set(links.map(a => a.getAttribute('href'))).size === 1 ? links[0] : null;
  const author = part('-author');
  const owner = time && '/' + time.getAttribute('href').split('/')[1].toLowerCase();
  const identity = time && (author ? [...author.querySelectorAll('a[href]')] : key === null ? all('a[href]') : [])
    .find(a => !a.closest('@WRITTEN@') && a.getAttribute('href').toLowerCase() === owner &&
      a.textContent.trim().toLowerCase() === '@' + owner.slice(1));
  const handle = identity ? identity.textContent.trim() : null;
  const actions = name => all(`[data-engagement-action="${name}"] button`);
  const like = actions('like');
  const group = like.length === 1 ? like[0].closest('[role="group"], [id$="-counts"]') : null;
  const coherent = !!handle && ['reply', 'retweet', 'like', 'bookmark'].every(name => actions(name).length <= 1) &&
    !all('[id$="-time"], [id$="-author"], [id$="-text"], [id$="-attachments"], [id$="-counts"]')
      .some(node => !node.id.startsWith(key + '-'));
  const text = part('-text') || all('div[dir="auto"][lang]')[0] || null;
  const label = group ? group.getAttribute('aria-label') || '' : '';
  const number = '([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\\.[0-9]+)?[KMB]?)';
  const count = (action, noun) => {
    const total = label.match(new RegExp('(?:^|, )' + number + ' ' + noun + '(?=,|$)', 'i'));
    if (total) return total[1];
    const stated = actions(action).map(button => (button.getAttribute('aria-label') || '')
      .match(new RegExp('^' + number + ' ' + noun + '\\. ', 'i'))).filter(Boolean);
    return stated.length === 1 ? stated[0][1] : null;
  };
  const name = handle && (author ? [...author.querySelectorAll('a[href] [dir="auto"]')] :
    all('a[href] [dir="auto"]')).find(node => node.closest('a').getAttribute('href').toLowerCase() === '/' + handle.slice(1).toLowerCase());
  const media = all('img').filter(x => x.closest('a[href*="/photo/"]') || /^https:\/\/pbs\.twimg\.com\/media\//.test(x.src))
    .map(x => ({type:'image',url:x.src,alt_text:x.alt || null}));
  for (const video of all('video')) {
    const src = video.currentSrc || video.src ||
      (video.querySelector('source[src]') || {}).src || null;
    const source = src && src.startsWith('https://') ? src : null;
    media.push({type:'video',url:video.poster || source,poster_url:video.poster || null,
      source_url:source,alt_text:video.getAttribute('aria-label') || null});
  }
  const avatar = all('[data-post-avatar] img')[0] ||
    (handle && all('img[alt]').find(x => x.alt.toLowerCase() === handle.toLowerCase()));
  const stamp = time && time.querySelector('time[datetime]');
  const verified = author ? author.querySelector('[aria-label="Verified account"]') :
    all('[aria-label="Verified account"]')[0];
  return {status_url:coherent ? time.getAttribute('href') : null,
    text:text ? text.innerText : '', handle,
    name:name ? name.textContent.trim() || null : null,
    created_at:stamp ? stamp.getAttribute('datetime') : null,
    verified:!!verified,
    reply_count:count('reply', 'repl(?:y|ies)'), retweet_count:count('retweet', 'reposts?'),
    like_count:count('like', 'likes?'), view_count:count('generic', 'views?'),
    profile_image_url:avatar ? avatar.src : null, media};
}""".replace("@EMBEDDED@", _EMBEDDED).replace("@WRITTEN@", _WRITTEN)
_SNAPSHOT = ("card => card.matches('article[data-testid=\"tweet\"]') ? (" + _LEGACY_SNAPSHOT +
             ")(card) : (" + _MODERN_SNAPSHOT + ")(card)")
_MODERN_PROFILE = r"""handle => {
  const h1s = [...document.querySelectorAll('main h1')].filter(node => node.textContent.trim());
  if (h1s.length !== 1) return null;
  const h1 = h1s[0];
  let header = h1.parentElement;
  while (header && header.tagName !== 'MAIN' && !header.querySelector('a[href$="/following"], a[href$="/about"]'))
    header = header.parentElement;
  if (!header || header.tagName === 'MAIN') return null;
  const owners = [...header.querySelectorAll('span[dir="ltr"]')].filter(node => !node.closest('div[dir="auto"], article') &&
    /^@[A-Za-z0-9_]{1,15}$/.test(node.textContent.trim()));
  if (owners.length !== 1 || owners[0].textContent.trim().toLowerCase() !== '@' + handle.toLowerCase()) return null;
  const visible = node => !!node.getClientRects().length && getComputedStyle(node).visibility === 'visible';
  const link = suffix => [...header.querySelectorAll('a[href]')]
    .find(a => a.getAttribute('href').toLowerCase() === '/' + handle.toLowerCase() + suffix && visible(a)) || null;
  const row = icon => {
    const icons = [...header.querySelectorAll(`svg[data-icon="${icon}"]`)].filter(node => !node.closest('article, button'));
    // The value is an element or plain text, and another icon can follow it.
    let value = icons.length === 1 ? icons[0].nextSibling : null;
    while (value && !value.textContent.trim()) value = value.nextSibling;
    const owner = value && (value.nodeType === Node.TEXT_NODE ? value.parentElement : value);
    return owner && visible(owner) ? (value.innerText ?? value.textContent).trim() || null : null;
  };
  const bio = header.querySelector('div[dir="auto"]:not(a *, button *, article *)');
  const followers = link('/verified_followers') || link('/followers');
  const following = link('/following');
  const messages = [...header.querySelectorAll('button')].filter(node => visible(node) && !node.closest('article') &&
    (node.getAttribute('aria-label') || node.innerText).trim() === 'Message');
  return {name:h1.innerText.trim() || null, bio:bio ? bio.innerText.trim() : '',
    location:row('icon-location-pin'), website:row('icon-link'), joined:row('icon-calendar'),
    followers:followers ? followers.innerText : null, following:following ? following.innerText : null,
    follows_you:[...header.querySelectorAll('span, div')].some(node =>
      !node.children.length && node.textContent.trim() === 'Follows you' && visible(node)),
    can_message:messages.length === 1 && !messages[0].disabled && messages[0].getAttribute('aria-disabled') !== 'true'};
}"""
_VISIBLE_SNAPSHOT = "card => (" + _ELIGIBLE_CARD + ")(card) ? (" + _SNAPSHOT + ")(card) : null"


def _safe(reason="read_failed"):
    def decorate(function):
        @functools.wraps(function)
        async def invoke(*args, **kwargs):
            try:
                return await function(*args, **kwargs)
            except SessionError:
                raise
            except Exception:
                raise BrowserActionError(reason) from None
        return invoke
    return decorate


class XBrowser(ControlsMixin, NotificationsMixin, AnalyticsMixin, MessagingMixin):
    backend = "playwright"
    action_confirmation_timeout_ms = 15000
    navigation_reuse_seconds = 30

    def __init__(self, page, account=None):
        self.page = page
        self.account = account or {}
        self._reusable_navigation = None
        self._server_ahead = timedelta(0)

    @staticmethod
    def _result(action, status="confirmed", **evidence):
        return {"action": action, "success": True, "status": status, "evidence": evidence}

    def _before_write(self):
        validator = getattr(self, "action_validator", None)
        if validator is not None:
            validator()

    async def _is_visible(self, locator):
        return await locator.count() > 0 and await locator.first.is_visible()

    async def _wait_visible(self, locator, timeout_ms=10000):
        try:
            await locator.first.wait_for(state="visible", timeout=timeout_ms)
            return locator.first
        except Exception:
            await self.check_blocked()
            raise BrowserActionError("unsupported_dom") from None

    @_safe()
    async def ensure_ready(self):
        await self.check_blocked()
        await self._wait_visible(self.page.locator(
            '[data-testid="SideNav_AccountSwitcher_Button"]:visible:not(article *), button[aria-label="Account menu"]:visible:not(article *)'),
            timeout_ms=20000)
        return self._result("session_ready", authenticated_navigation=True)

    async def verify_session(self):
        """Read-only recovery probe; never clears a policy pause itself."""
        await self.navigate("https://x.com/home")
        return await self.ensure_ready()

    @_safe("navigation_failed")
    async def navigate(self, url, *, refresh=True, ready=None):
        """Navigate freshly unless a recent document and current DOM prove reuse.

        Reuse is opt-in, query-sensitive, and never extends the freshness window.
        Shared inbox/session callers retain their existing full-navigation default.
        ``ready`` is a non-waiting async predicate proving the operation's identity.
        Returns True only when the proven document was reused; fresh loads retain
        the existing None return value.
        """
        validate_x_url(url)
        if not isinstance(refresh, bool) or (ready is not None and not callable(ready)):
            raise BrowserActionError("invalid_input")
        if not refresh and ready is not None and self.page.url == url:
            await self.check_blocked()
        previous = self._reusable_navigation
        if not refresh and ready is not None and previous is not None:
            route, loaded_at, document = previous
            if (url == route == self.page.url and
                    0 <= time.monotonic() - loaded_at < self.navigation_reuse_seconds):
                if document == await self._document_identity() and await ready():
                    await self.check_blocked()
                    if self.page.url == url and document == await self._document_identity():
                        return True
        self._reusable_navigation = None
        response = await self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        self._note_server_clock(response)
        if response is not None and response.status == 429:
            raise BrowserBlocked("rate_limited")
        if response is not None and response.status in (401, 403):
            raise BrowserBlocked("login_required" if response.status == 401 else "challenge")
        try:
            validate_x_url(self.page.url)
        except BrowserActionError:
            raise BrowserBlocked("external_redirect") from None
        await self.check_blocked()
        if ready is not None and self.page.url == url:
            document = await self._document_identity()
            if document is not None:
                self._reusable_navigation = (url, time.monotonic(), document)

    def _note_server_clock(self, response):
        """Post IDs carry X's time, so remember how far this computer's clock is from it."""
        try:
            served = parsedate_to_datetime(response.headers["date"])
            self._server_ahead = served - datetime.now(timezone.utc)
        except (AttributeError, KeyError, TypeError, ValueError):
            self._server_ahead = timedelta(0)

    async def _document_identity(self):
        try:
            value = await self.page.evaluate("() => [performance.timeOrigin, scrollX, scrollY]")
            return value if isinstance(value, list) and len(value) == 3 else None
        except Exception:
            return None

    @_safe()
    async def check_blocked(self):
        path = urlsplit(self.page.url).path.lower()
        if path.startswith(("/i/flow/login", "/i/jf/onboarding", "/login", "/logout")):
            raise BrowserBlocked("login_required")
        if path.startswith(("/account/access", "/i/flow/verify", "/challenge")):
            raise BrowserBlocked("challenge")
        checks = [
            ("challenge", self.page.locator('iframe[src*="captcha"], iframe[src*="arkoselabs"], [data-testid="ocfEnterTextTextInput"]')),
            ("challenge", self.page.get_by_text(re.compile(r"^(?:Verify you are human|Authenticate your account|Help us keep your account safe)$", re.I))),
            ("account_locked", self.page.get_by_text(re.compile(r"^(?:Your account is locked|Your account is suspended|Account suspended|Your account has been locked)$", re.I))),
            ("rate_limited", self.page.get_by_text(re.compile(r"^(?:Rate limit exceeded|You are rate limited|You have reached your daily limit.*)$", re.I))),
            ("login_required", self.page.get_by_test_id("loginButton")),
        ]
        if path in ("", "/"):
            checks.append(("login_required", self.page.locator(
                'a[href^="/i/jf/onboarding/web"]:visible, input[type="password"]:visible')))
        if path.startswith(("/messages", "/i/chat")):
            checks.extend([
                ("pin_required", self.page.locator('input[name="pin"], input[autocomplete="one-time-code"], input[data-testid*="pin"], input[type="password"]')),
                ("pin_required", self.page.get_by_text(re.compile(r"^(?:Enter (?:your )?(?:PIN|passcode)|Unlock your messages)$", re.I))),
            ])
        if not await functools.reduce(lambda union, locator: union.or_(locator), [locator for _, locator in checks]).count():
            return
        for reason, locator in checks:
            if await self._any_visible(locator):
                raise BrowserBlocked(reason)

    async def _sample_cards(self):
        """Read every rendered card at once; X drops cards between two calls."""
        return await self.page.locator(_CARD).evaluate_all(
            "cards => cards.slice(0, 100).map(" + _VISIBLE_SNAPSHOT + ")")

    async def _snapshots(self):
        return [data for data in await self._sample_cards() if isinstance(data, dict)]

    async def _collect(self, limit, *, author=None, route=None, view_validator=None):
        expected_route = route or self.page.url

        async def verify_route():
            await self.check_blocked()
            if self.page.url != expected_route:
                raise BrowserActionError("profile_mismatch" if author is not None else "unsupported_dom")
            if view_validator is not None:
                await view_validator()

        await verify_route()
        samples = await self._snapshots()
        if not samples and not await self._is_visible(self.page.locator(_CARD)):
            empty = self.page.get_by_text(re.compile(r"^(?:No results for.*|No posts yet|This account doesn.t exist|These posts are protected)$", re.I))
            if await self._is_visible(empty):
                await verify_route()
                return []
            await self._wait_visible(self.page.locator(_CARD))
            samples = await self._snapshots()
        tweets, quiet, recognized = {}, 0, False
        for step in range(min(12, 2 + (limit + 7) // 8)):
            await verify_route()
            before = len(tweets)
            if step:
                samples = await self._snapshots()
            await verify_route()
            for data in samples:
                tweet = tweet_from_snapshot(data)
                recognized = recognized or tweet is not None
                if tweet and (author is None or str(tweet.user_handle or "").lstrip("@").lower() == author.lower()):
                    tweets.setdefault(tweet.tweet_id, tweet)
                    if len(tweets) >= limit:
                        return list(tweets.values())[:limit]
            quiet = quiet + 1 if len(tweets) == before else 0
            if quiet >= 2:
                break
            self._reusable_navigation = None
            await self.page.mouse.wheel(0, 800)
            await asyncio.sleep(0.25)
            await verify_route()
        await verify_route()
        if samples and not recognized:
            raise BrowserActionError("unsupported_dom")
        return list(tweets.values())[:limit]

    @_safe()
    async def search_tweets(self, query, limit=20):
        _limit(limit)
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            raise BrowserActionError("invalid_input")
        target = "https://x.com/search?q=" + quote(query, safe="") + "&src=typed_query&f=live"
        await self.navigate(target)
        return await self._collect(limit, route=target)

    @_safe()
    async def search_profile(self, handle, limit=20):
        _limit(limit)
        handle = _handle(handle)
        target = "https://x.com/" + handle
        await self._navigate_profile(handle)
        return await self._collect(limit, route=target)

    async def _target(self, url, *, wait_for_target=False):
        validate_x_url(url)
        target = status_id(url)
        if not target:
            raise BrowserActionError("invalid_url")
        candidate = None

        async def ready():
            nonlocal candidate
            candidate = await self._find_target(target) if status_id(self.page.url) == target else None
            return candidate is not None

        reused = await self.navigate(url, refresh=False, ready=ready)
        if status_id(self.page.url) != target:
            raise BrowserActionError("tweet_not_found")
        if not reused:
            candidate = await self._find_target(target)
        if candidate is None:
            await self._wait_visible(self.page.locator(_CARD))
            candidate = await self._find_target(target)
        deadline = time.monotonic() + (1.5 if wait_for_target else 0)
        while True:
            found = candidate
            if found is not None:
                if not reused:
                    await self.check_blocked()
                if status_id(self.page.url) != target:
                    raise BrowserActionError("tweet_not_found")
                return found[0], found[1], target
            if time.monotonic() >= deadline:
                break
            await asyncio.sleep(0.25)
            await self.check_blocked()
            candidate = await self._find_target(target)
        raise BrowserActionError("tweet_not_found")

    async def _find_target(self, target):
        cards = self.page.locator(_CARD)
        matches = []
        for index, data in enumerate(await self._sample_cards()):
            if not isinstance(data, dict):
                continue
            card = cards.nth(index)
            if status_id(data.get("status_url")) == target:
                href = json.dumps(data["status_url"])
                primary = self.page.locator(':scope[data-testid="tweet"] a[href=' + href + '] ' + _PRIMARY_TIME + ', '
                                            ':scope:not([data-testid="tweet"]) a[href=' + href + ']' + _MODERN_OWN +
                                            ':not(:is(' + _WRITTEN + ') *)')
                bound = card.filter(has=primary)
                if await bound.count() == 1 and await bound.is_visible():
                    matches.append((bound, data))
        return matches[0] if len(matches) == 1 else None

    async def _verify_action_target(self, card, target):
        if status_id(self.page.url) != target or await card.count() != 1 or not await card.is_visible():
            raise BrowserActionError("tweet_not_found")
        if status_id((await card.evaluate(_SNAPSHOT)).get("status_url")) != target or status_id(self.page.url) != target:
            raise BrowserActionError("tweet_not_found")
        if not await card.evaluate(_ELIGIBLE_CARD):
            raise BrowserActionError("tweet_not_found")

    @staticmethod
    def _target_control(card, testid):
        selector = '[data-testid="' + testid + '"]:not(' + _QUOTED_DESCENDANTS + ')' + _MODERN_OWN
        if testid in _MODERN_CONTROLS:
            selector += ', :scope:not([data-testid="tweet"]) ' + _MODERN_CONTROLS[testid] + _MODERN_OWN
        return card.locator(selector)

    async def _wait_live(self, control, timeout=15):
        """Wait until the app handles events on a control; raise before any click when it never does."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                # Patchright evaluates in an isolated world by default, where React's own keys are not visible.
                try:
                    live = await control.evaluate(_MODERN_LIVE, isolated_context=False)
                except TypeError:
                    live = await control.evaluate(_MODERN_LIVE)
            except Exception:
                raise BrowserActionError("unsupported_dom") from None
            if live:
                return
            if time.monotonic() >= deadline:
                raise BrowserActionError("unsupported_dom")
            await asyncio.sleep(0.1)

    async def _action_button(self, card, testid):
        control = self._target_control(card, testid)
        await self._wait_visible(control)
        if await control.count() != 1:
            raise BrowserActionError("unsupported_dom")
        await self._wait_live(control)
        return control

    async def _open_confirm_menu(self, trigger, testid):
        """Open the trigger's own menu; an item from any other menu never qualifies."""
        legacy = self.page.get_by_test_id(testid)
        if await self._is_visible(legacy.or_(self.page.locator('[role="menu"]:visible'))):
            raise BrowserActionError("unsupported_dom")
        control = legacy
        if await trigger.get_attribute("data-testid") is None:
            trigger_id = await trigger.get_attribute("id")
            if not trigger_id:
                raise BrowserActionError("unsupported_dom")
            menu = self.page.locator('[role="menu"][aria-labelledby=' + json.dumps(trigger_id) + ']:visible')
            control = menu.get_by_role("menuitem", name=_MODERN_MENU_ITEMS[testid], exact=True)
        await trigger.click()
        await self._wait_visible(control)
        if await control.count() != 1:
            raise BrowserActionError("unsupported_dom")
        await self._wait_live(control)
        return control

    async def _verify_written_target(self, card, target):
        """After a dispatched write, lost target proof means an unknown outcome."""
        try:
            await self._verify_action_target(card, target)
        except BrowserActionError:
            raise BrowserActionError("outcome_unknown") from None

    async def _verify_profile_target(self, header, handle):
        if await header.count() != 1 or not await header.is_visible() or self.page.url.rstrip("/").lower() != "https://x.com/" + handle.lower():
            raise BrowserActionError("profile_mismatch")

    @_safe()
    async def get_tweet(self, url):
        _, data, _ = await self._target(url, wait_for_target=True)
        tweet = tweet_from_snapshot(data)
        return [tweet] if tweet else []

    @_safe()
    async def get_thread(self, tweet_url, limit=20):
        """Read ordered, bounded visible conversation context around an exact post."""
        from .threads import read_thread

        return await read_thread(self, tweet_url, limit)

    @_safe()
    async def get_home_feed(self, limit=20):
        _limit(limit)
        await self.navigate("https://x.com/home")
        return await self._collect(limit, route="https://x.com/home")

    def _profile_identity(self, handle):
        exact = re.compile("^@" + re.escape(handle) + "$", re.I)
        legacy = self.page.get_by_test_id("UserName").filter(has=self.page.get_by_text(exact, exact=True))
        modern = self.page.locator(
            'xpath=(//main//h1[normalize-space()][not(//*[@data-testid="UserName"])]/ancestor::*[.//span[@dir="ltr"]][1]'
            '//span[@dir="ltr"][not(ancestor::div[@dir="auto"])])[1]')
        return legacy.or_(modern.filter(has_text=exact))

    @_safe()
    async def get_profile(self, handle):
        handle = _handle(handle)
        await self._navigate_profile(handle)
        name = self._profile_identity(handle)
        await self._wait_visible(name)
        if await name.count() != 1 or urlsplit(self.page.url).path.rstrip("/").lower() != "/" + handle.lower():
            raise BrowserActionError("profile_mismatch")
        if await self.page.get_by_test_id("UserName").count():
            result = await self._legacy_profile(name, handle)
        else:
            result = await self._modern_profile(handle)
        await self.check_blocked()
        await self._verify_profile_target(name, handle)
        return result

    async def _legacy_profile(self, name, handle):
        biography = self.page.get_by_test_id("UserDescription")
        raw_name = await name.inner_text()
        result = {"handle": handle, "name": raw_name,
                  "display_name": re.split("@" + re.escape(handle), raw_name, maxsplit=1, flags=re.I)[0].strip() or None,
                  "bio": await biography.inner_text() if await biography.count() == 1 else "",
                  "url": "https://x.com/" + handle}
        for field, testid in (("location", "UserLocation"), ("website", "UserUrl"), ("joined", "UserJoinDate")):
            locator = self.page.get_by_test_id(testid)
            result[field] = await locator.inner_text() if await locator.count() == 1 and await locator.is_visible() else None
        message = self.page.get_by_test_id("sendDMFromProfile")
        result["can_message"] = bool(await message.count() == 1 and await message.is_visible() and await message.is_enabled())
        result["follows_you"] = bool(await self._is_visible(name.get_by_text("Follows you", exact=True)))
        for relationship, paths in (("followers", ("verified_followers", "followers")), ("following", ("following",))):
            link = self.page.locator(", ".join(f'a[href="/{handle}/{path}"]:visible' for path in paths))
            result[relationship + "_count"] = _count(await link.inner_text()) if await link.count() == 1 and await link.is_visible() else None
        return result

    async def _modern_profile(self, handle):
        data = await self.page.evaluate(_MODERN_PROFILE, handle)
        if not isinstance(data, dict):
            raise BrowserActionError("profile_mismatch")
        return {"handle": handle, "name": data["name"], "display_name": data["name"] or None,
                "bio": data["bio"] or "", "url": "https://x.com/" + handle,
                "location": data["location"], "website": data["website"], "joined": data["joined"],
                "can_message": bool(data["can_message"]), "follows_you": bool(data["follows_you"]),
                "followers_count": _count(data["followers"]) if data["followers"] is not None else None,
                "following_count": _count(data["following"]) if data["following"] is not None else None}

    async def _navigate_profile(self, handle, suffix=""):
        if suffix:
            await self.navigate("https://x.com/" + handle + suffix)
            return

        async def ready():
            identity = self._profile_identity(handle)
            return await identity.count() == 1 and await identity.is_visible()

        await self.navigate("https://x.com/" + handle + suffix, refresh=False, ready=ready)

    @_safe()
    async def get_profile_context(self, handle, post_limit=5):
        """Read an exact profile and bounded authored posts in one operation."""
        handle = _handle(handle)
        _limit(post_limit)
        profile = await self.get_profile(handle)
        posts = await self._collect(post_limit, author=handle, route="https://x.com/" + handle)
        return {"profile": profile, "posts": posts, "partial": True,
                "pagination": "bounded_scroll", "source": "browser_dom"}

    @_safe()
    async def get_profile_posts(self, handle, feed="posts", limit=10):
        """Read authored content from one profile tab, excluding repost authors."""
        handle = _handle(handle)
        _limit(limit)
        suffix = {"posts": "", "replies": "/with_replies", "media": "/media"}.get(feed)
        if suffix is None:
            raise BrowserActionError("invalid_input")
        target = "https://x.com/" + handle + suffix
        await self._navigate_profile(handle, suffix)
        if self.page.url.rstrip("/").lower() != target.lower():
            raise BrowserActionError("profile_mismatch")
        identity = self._profile_identity(handle)
        await self._wait_visible(identity)
        if await identity.count() != 1:
            raise BrowserActionError("profile_mismatch")
        posts = await self._collect(limit, author=handle, route=target)
        return {"handle": handle, "feed": feed, "posts": posts, "count": len(posts),
                "partial": True, "pagination": "bounded_scroll", "source": "browser_dom"}

    @_safe()
    async def get_profile_connections(self, handle, relationship="following", limit=20):
        """Read visible public relationship rows; never infer private contacts."""
        handle = _handle(handle)
        _limit(limit)
        if relationship not in {"followers", "following"}:
            raise BrowserActionError("invalid_input")
        target = f"https://x.com/{handle}/{relationship}"
        await self.navigate(target)
        if self.page.url.rstrip("/").lower() != target.lower():
            raise BrowserActionError("profile_mismatch")
        column = self.page.get_by_test_id("primaryColumn")
        modern = self.page.locator('main button[aria-label*=" @"]:visible')
        await self._wait_visible(column.or_(modern))
        if not await column.count():
            rows = await self.page.evaluate(_MODERN_CONNECTIONS, limit)
            if not rows or self.page.url.rstrip("/").lower() != target.lower():
                raise BrowserActionError("unsupported_dom")
            connections = [{"handle": row["handle"], "url": "https://x.com/" + row["handle"],
                            "visible_text": row["visible_text"]} for row in rows]
            return {"handle": handle, "relationship": relationship, "connections": connections,
                    "count": len(connections), "partial": True, "pagination": "visible_only", "source": "browser_dom"}
        if await column.count() != 1:
            raise BrowserActionError("unsupported_dom")
        rows = column.get_by_test_id("UserCell")
        if not await self._is_visible(rows):
            empty = column.get_by_test_id("emptyState")
            if await empty.count() == 1 and await empty.is_visible():
                return {"handle": handle, "relationship": relationship, "connections": [], "count": 0,
                        "partial": True, "pagination": "visible_only", "source": "browser_dom"}
            await self._wait_visible(rows)
        connections, seen = [], set()
        for index in range(min(await rows.count(), 100)):
            row = rows.nth(index)
            if not await row.is_visible():
                continue
            identities = set()
            labelled_handles = set()
            links = row.locator("a[href]")
            for link_index in range(min(await links.count(), 20)):
                href = await links.nth(link_index).get_attribute("href")
                parsed = urlsplit(urljoin("https://x.com", href or ""))
                candidate = parsed.path.strip("/")
                if parsed.scheme == "https" and parsed.netloc == "x.com" and not parsed.query and not parsed.fragment and _HANDLE.fullmatch(candidate) and candidate.lower() not in {"home", "i", "search", "messages", "settings", "explore"}:
                    identities.add(candidate.lower())
                    if (await links.nth(link_index).inner_text()).strip().lower() == "@" + candidate.lower():
                        labelled_handles.add(candidate.lower())
            if len(identities) > 1:
                avatar = row.locator('[data-testid^="UserAvatar-Container-"]')
                if await avatar.count() == 1 and await avatar.is_visible():
                    owner = (await avatar.get_attribute("data-testid") or "").removeprefix("UserAvatar-Container-").lower()
                    avatar_links = avatar.locator('a[href]')
                    if (_HANDLE.fullmatch(owner) and owner in labelled_handles
                            and await avatar_links.count() == 1
                            and urljoin("https://x.com", await avatar_links.get_attribute("href") or "").lower() == "https://x.com/" + owner):
                        identities = {owner}
            if len(identities) != 1:
                raise BrowserActionError("unsupported_dom")
            candidate = identities.pop()
            if candidate in seen:
                continue
            seen.add(candidate)
            connections.append({"handle": candidate, "url": "https://x.com/" + candidate,
                                "visible_text": await row.inner_text()})
            if len(connections) >= limit:
                break
        return {"handle": handle, "relationship": relationship, "connections": connections,
                "count": len(connections), "partial": True, "pagination": "visible_only", "source": "browser_dom"}

    @_safe("outcome_unknown")
    async def like(self, url):
        card, _, target = await self._target(url)
        inverse = self._target_control(card, "unlike")
        if await self._is_visible(inverse):
            await self._verify_action_target(card, target)
            return self._result("like", "already_done", tweet_id=target, observed="unlike_control")
        button = await self._action_button(card, "like")
        await self._verify_action_target(card, target)
        self._before_write()
        await self._click_once(button)
        try:
            await inverse.wait_for(state="visible", timeout=10000)
        except Exception:
            await self.check_blocked()
            raise BrowserActionError("outcome_unknown") from None
        await self._verify_written_target(card, target)
        return self._result("like", tweet_id=target, observed="unlike_control")

    @_safe("outcome_unknown")
    async def retweet(self, url):
        card, _, target = await self._target(url)
        inverse = self._target_control(card, "unretweet")
        if await self._is_visible(inverse):
            await self._verify_action_target(card, target)
            return self._result("retweet", "already_done", tweet_id=target, observed="unretweet_control")
        button = await self._action_button(card, "retweet")
        await self._verify_action_target(card, target)
        confirm = await self._open_confirm_menu(button, "retweetConfirm")
        await self._verify_action_target(card, target)
        self._before_write()
        await self._click_once(confirm)
        try:
            await inverse.wait_for(state="visible", timeout=10000)
        except Exception:
            await self.check_blocked()
            raise BrowserActionError("outcome_unknown") from None
        await self._verify_written_target(card, target)
        return self._result("retweet", tweet_id=target, observed="unretweet_control")

    @_safe("outcome_unknown")
    async def follow(self, handle):
        handle = _handle(handle)
        await self.navigate("https://x.com/" + handle)
        header = self.page.get_by_test_id("UserName").filter(has=self.page.get_by_text(re.compile("^@" + re.escape(handle) + "$", re.I), exact=True))
        modern = self.page.locator(", ".join(_MODERN_FOLLOW.format(word, handle) for word in ("Follow", "Follow back", "Following", "Unfollow")))
        await self._wait_visible(header.or_(modern))
        if not await header.count():
            return await self._modern_follow(handle)
        region = header.first.locator('xpath=ancestor::div[.//button[substring(@data-testid, string-length(@data-testid)-6)="-follow" or substring(@data-testid, string-length(@data-testid)-8)="-unfollow"]][1]')
        await self._wait_visible(region)
        await self._verify_profile_target(header, handle)
        inverse = region.locator('button[data-testid$="-unfollow"]')
        if await self._is_visible(inverse):
            return self._result("follow", "already_done", handle=handle, observed="unfollow_control")
        button = region.locator('button[data-testid$="-follow"]')
        if await button.count() != 1:
            raise BrowserActionError("unsupported_dom")
        await self._verify_profile_target(header, handle)
        self._before_write()
        await self._click_once(button)
        try:
            await inverse.wait_for(state="visible", timeout=10000)
        except Exception:
            await self.check_blocked()
            raise BrowserActionError("outcome_unknown") from None
        return self._result("follow", handle=handle, observed="unfollow_control")

    async def _modern_follow(self, handle):
        async def relation():
            if (self.page.url.rstrip("/").lower() != "https://x.com/" + handle.lower()
                    or await self.page.evaluate(_MODERN_PROFILE, handle) is None):
                raise BrowserActionError("profile_mismatch")
            states = await self.page.evaluate(_MODERN_RELATION, handle)
            return states[0] if len(states) == 1 else None
        state = await relation()
        if state in ("following", "unfollow"):
            return self._result("follow", "already_done", handle=handle, observed="following_control")
        if state not in ("follow", "follow back"):
            raise BrowserActionError("unsupported_dom")
        button = self.page.locator(_MODERN_FOLLOW.format(state, handle))
        await self._wait_live(button)
        if await relation() != state:
            raise BrowserActionError("unsupported_dom")
        self._before_write()
        await self._click_once(button)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            await self.check_blocked()
            if await relation() in ("following", "unfollow"):
                return self._result("follow", handle=handle, observed="following_control")
            await asyncio.sleep(0.1)
        raise BrowserActionError("outcome_unknown")

    @staticmethod
    def _text(text):
        if not isinstance(text, str) or not text.strip() or len(text) > 25000 or "\x00" in text:
            raise BrowserActionError("invalid_input")
        return text

    def _own_handles(self):
        return {str(value).removeprefix("@").lower() for value in (self.account.get("self_handles") or [])}

    def _created_since(self, tweet_id, submitted_at):
        """True for a post ID made after the submission, by this clock or by X's."""
        created, now = _posted_at(tweet_id), datetime.now(timezone.utc)
        ahead = self._server_ahead
        return (created is not None and
                min(submitted_at, submitted_at + ahead) - _CLOCK_SKEW <= created <= max(now, now + ahead) + _CLOCK_SKEW)

    async def _toasts(self):
        toasts = self.page.get_by_test_id("toast").or_(self.page.locator(_MODERN_TOAST))
        return await toasts.evaluate_all(_TOASTS)

    async def _observe_submission(self, before, text, action, target=None, submitted_at=None):
        deadline = time.monotonic() + self.action_confirmation_timeout_ms / 1000
        own, candidates = self._own_handles(), set()
        while time.monotonic() < deadline:
            await self.check_blocked()
            cards = {}
            for data in await self._snapshots():
                tweet = tweet_from_snapshot(data)
                if (tweet and own and tweet.tweet_id not in before and tweet.text_content == text
                        and str(tweet.user_handle).removeprefix("@").lower() in own
                        and (submitted_at is None or self._created_since(tweet.tweet_id, submitted_at))):
                    cards[tweet.tweet_id] = str(tweet.tweet_url)
            links = {}
            for href in (href for toast in await self._toasts() if _SENT.search(toast["text"]) for href in toast["links"]):
                identifier, author = status_id(href), urlsplit(urljoin("https://x.com", href)).path.split("/")[1].lower()
                if (identifier and identifier not in before and (not own or author in own or (author == "i" and submitted_at is None))
                        and (submitted_at is None or self._created_since(identifier, submitted_at))):
                    links[identifier] = urljoin("https://x.com", href)
            candidates |= cards.keys() | links.keys()
            if len(candidates) > 1:
                break
            for found, observed in ((cards, "new_own_permalink_and_text"), (links, "submission_toast_and_new_permalink")):
                for identifier, url in found.items():
                    return self._result(action, tweet_id=identifier, tweet_url=url, reply_to=target, observed=observed)
            await asyncio.sleep(0.25)
        if candidates:
            raise BrowserActionError("outcome_unknown", detail="check=submission_ambiguous")
        raise BrowserActionError("outcome_unknown")

    async def _confirm_by_reading(self, text, action, submitted_at, before, target_url=None):
        """Load the one page that must show the sent post, and never submit again.

        A post is looked for on the account's own profile. A reply must be the
        first card below its target, because that place proves what it answers.
        """
        own, (expected, final_site) = self._own_handles(), _sent_text(text)
        if expected is None or len(own) != 1:
            raise BrowserActionError("outcome_unknown")
        handle, = own
        target = status_id(target_url)
        place = target_url or "https://x.com/" + handle
        await self.navigate(place)
        deadline = time.monotonic() + self.action_confirmation_timeout_ms / 1000
        while True:
            await self.check_blocked()
            if self.page.url.rstrip("/").lower() != place.lower():
                break
            tweets = [tweet for data in await self._snapshots() if (tweet := tweet_from_snapshot(data))]
            order = [tweet.tweet_id for tweet in tweets]
            if target is not None:
                place_in_list = order.index(target) + 1 if target in order else len(order)
                tweets = tweets[place_in_list:place_in_list + 1]
            found = {}
            for tweet in tweets:
                if (tweet.tweet_id not in before and str(tweet.user_handle).removeprefix("@").lower() == handle
                        and self._created_since(tweet.tweet_id, submitted_at)
                        and await self._shows_sent_text(tweet, expected, final_site, target_url)):
                    found[tweet.tweet_id] = tweet
            if len(found) == 1:
                (identifier, tweet), = found.items()
                return self._result(action, tweet_id=identifier, tweet_url=str(tweet.tweet_url), reply_to=target,
                                    observed="own_reply_below_its_target" if target else "own_profile_new_post_and_text")
            if found or time.monotonic() >= deadline:
                break
            await asyncio.sleep(0.25)
        raise BrowserActionError("outcome_unknown")

    async def _shows_sent_text(self, tweet, expected, final_site, target_url):
        card = self.page.locator(_CARD).filter(has=self.page.locator(f'a[href$="/status/{tweet.tweet_id}"]'))
        facts = await card.evaluate_all("""cards => cards.slice(0, 1).map(card => ({
          site: [card.innerText, ...[...card.querySelectorAll('a[aria-label], [id$="-attachments"] a')].map(a => a.getAttribute('aria-label') || a.innerText)].join(' '),
          answers: [...card.querySelectorAll('[id$="-social"], [id$="-reply"]')].map(node => node.innerText).join(' ')}))""")
        if not facts:
            return False
        answered = {name.lower() for name in re.findall(r"@([A-Za-z0-9_]{1,15})", facts[0]["answers"])}
        if target_url and answered and urlsplit(target_url).path.split("/")[1].lower() not in answered:
            return False
        shown = _shown_text(tweet.text_content)
        if expected.fullmatch(shown):
            return True
        # Without its final link the text must still match, and the card must name the site.
        return bool(final_site and re.search(r"(?<![\w.-])" + re.escape(final_site) + r"(?![\w-])", facts[0]["site"], re.I)
                    and expected.fullmatch(shown + " " + final_site))

    async def _verify_signed_in(self):
        """Stop before typing when X shows another account. A narrow page shows no handle to check."""
        own = self._own_handles()
        menus = self.page.locator('[data-testid="SideNav_AccountSwitcher_Button"]:visible:not(article *), button[aria-label="Account menu"]:visible:not(article *)')
        shown = {name.lower() for text in await menus.all_inner_texts() for name in re.findall(r"@([A-Za-z0-9_]{1,15})\b", text)}
        if own and shown and not shown & own:
            raise BrowserActionError("ownership_unverified")

    async def _submission_baseline(self):
        identifiers = {status_id(data.get("status_url")) for data in await self._snapshots()}
        return identifiers | {status_id(href) for toast in await self._toasts() for href in toast["links"]}

    async def _verify_reply_target(self, composer, target, original=None, route=None):
        if route is not None and self.page.url != route:
            raise BrowserActionError("tweet_not_found")
        originals = composer.locator(_LEGACY_CARD + ':visible:not(' + _QUOTED_DESCENDANTS + ')')
        count = await originals.count()
        if count != 1:
            raise BrowserActionError("tweet_not_found")
        previews = [await originals.nth(index).evaluate(_SNAPSHOT) for index in range(min(count, 8))]
        identifiers = {status_id(data.get("status_url")) for data in previews} - {None}
        if target in identifiers:
            return
        if identifiers or original is None or count != 1 or not await originals.is_visible():
            raise BrowserActionError("tweet_not_found")
        verified = tweet_from_snapshot(original)
        if verified is None or verified.tweet_id != target or not verified.user_handle:
            raise BrowserActionError("tweet_not_found")
        expected_author = verified.user_handle.removeprefix("@").lower()
        user = originals.get_by_test_id("User-Name")
        if await user.count() != 1:
            raise BrowserActionError("tweet_not_found")
        preview = previews[0]
        preview_author = preview.get("handle")
        if preview_author and preview_author.removeprefix("@").lower() != expected_author:
            raise BrowserActionError("tweet_not_found")
        links = user.locator("a[href]")
        link_count = await links.count()
        if link_count == 0:
            if not isinstance(preview_author, str) or not _HANDLE.fullmatch(preview_author.removeprefix("@")):
                raise BrowserActionError("tweet_not_found")
            handles = user.get_by_text(re.compile(r"^@[A-Za-z0-9_]{1,15}$"), exact=True)
            if await handles.count() != 1 or not await handles.is_visible() or (await handles.inner_text()).strip().removeprefix("@").lower() != expected_author:
                raise BrowserActionError("tweet_not_found")
            avatar = originals.locator('[data-testid^="UserAvatar-Container-"]:visible')
            if await avatar.count() != 1 or (await avatar.get_attribute("data-testid") or "").lower() != "useravatar-container-" + expected_author:
                raise BrowserActionError("tweet_not_found")
            links = avatar.locator("a[href]")
            link_count = await links.count()
            if link_count != 1 or not await links.is_visible():
                raise BrowserActionError("tweet_not_found")
        if not 1 <= link_count <= 8:
            raise BrowserActionError("tweet_not_found")
        authors = set()
        for index in range(link_count):
            href = urljoin("https://x.com", await links.nth(index).get_attribute("href") or "")
            try:
                validate_x_url(href)
            except BrowserActionError:
                raise BrowserActionError("tweet_not_found") from None
            parsed = urlsplit(href)
            handle = parsed.path.strip("/")
            if _HANDLE.fullmatch(handle) and not parsed.query and not parsed.fragment:
                authors.add(handle.lower())
        if authors != {expected_author}:
            raise BrowserActionError("tweet_not_found")
        source_text = " ".join(verified.text_content.split())
        preview_text = " ".join(str(preview.get("text") or "").split())
        if not source_text:
            raise BrowserActionError("tweet_not_found")
        if preview_text == source_text:
            return
        if verified.media and re.fullmatch(re.escape(source_text) + r"\s+https://\s*pic\.x\.com/[A-Za-z0-9]+", preview_text):
            return
        raise BrowserActionError("tweet_not_found")

    async def _verify_standalone(self, composer, text=None):
        """Refuse a composer that shows another post, unless X previews a post link in ``text``."""
        if text is None:
            other_post = _CARD + ', ' + _EMBEDDED
        elif _POST_LINK.search(text):
            other_post = _UNFRAMED_CARD
        else:
            other_post = _CARD + ', ' + _QUOTED_POST
        if await self._any_visible(composer.locator(other_post)):
            raise BrowserActionError("unsupported_dom")

    async def _verify_quote_target(self, composer, author):
        handles = composer.get_by_text(re.compile("^@" + re.escape(author) + "$", re.I), exact=True)
        if await handles.count() < 1 or not await handles.first.is_visible():
            raise BrowserActionError("tweet_not_found")

    async def _submit(self, text, composer, action, *, media=None, media_manifest=None, target=None, reply_snapshot=None, reply_route=None, submission_route=None, quote_author=None):
        from .uploads import reviewed_uploads
        async with reviewed_uploads(media, media_manifest) as uploads:
            return await self._submit_prepared(text, composer, action, media=uploads, target=target,
                                               reply_snapshot=reply_snapshot, reply_route=reply_route,
                                               submission_route=submission_route, quote_author=quote_author)

    async def _submit_prepared(self, text, composer, action, *, media=None, target=None, reply_snapshot=None, reply_route=None, submission_route=None, quote_author=None):
        if submission_route is not None and self.page.url != submission_route:
            raise BrowserActionError("unsupported_dom")
        await self._verify_signed_in()
        if not await composer.get_by_test_id("tweetTextarea_0").count():
            return await self._submit_modern(text, composer, action, media=media, target=target, reply_snapshot=reply_snapshot,
                                             route=reply_route or submission_route, quote_author=quote_author)
        if target is not None:
            await self._verify_reply_target(composer, target, reply_snapshot, reply_route)
        if quote_author is not None:
            await self._verify_quote_target(composer, quote_author)
        if target is None and quote_author is None:
            await self._verify_standalone(composer)
        textbox = await self._wait_visible(composer.get_by_test_id("tweetTextarea_0"))
        if (await textbox.inner_text()).strip():
            raise BrowserActionError("composer_not_empty")
        if media:
            if not isinstance(media, (list, tuple)) or not 1 <= len(media) <= 4:
                raise BrowserActionError("media_invalid")
            paths = []
            for item in media:
                if not isinstance(item, str) or not Path(item).is_file():
                    raise BrowserActionError("media_invalid")
                paths.append(str(Path(item).resolve()))
            upload = composer.locator('input[type="file"]')
            if await upload.count() != 1:
                raise BrowserActionError("unsupported_dom")
            await upload.set_input_files(paths)
            await self._wait_visible(composer.get_by_test_id("attachments"))
        await textbox.fill(text)
        button = await self._wait_visible(composer.get_by_test_id("tweetButton"))
        if not await button.is_enabled():
            raise BrowserActionError("send_disabled")
        before = await self._submission_baseline()
        if target is not None:
            await self._verify_reply_target(composer, target, reply_snapshot, reply_route)
        if quote_author is not None:
            await self._verify_quote_target(composer, quote_author)
        if target is None and quote_author is None:
            await self._verify_standalone(composer, text)
        if reply_route is not None and self.page.url != reply_route:
            raise BrowserActionError("tweet_not_found")
        if submission_route is not None:
            if (await composer.locator('[data-testid="tweetTextarea_0"]:visible').count() != 1
                    or await composer.locator('[data-testid="tweetButton"]:visible').count() != 1
                    or self.page.url != submission_route):
                raise BrowserActionError("unsupported_dom")
        self._before_write()
        record = await self._click_once(button)
        before |= {status_id(href) for href in (record or {}).get("links", [])}
        return await self._observe_submission(before, text, action, target)

    async def _verify_modern_reply(self, composer, target):
        """The route names the target; a post that the dialog shows must agree with it."""
        cards = composer.locator(_UNFRAMED_CARD + ':visible')
        shown = {status_id((await cards.nth(index).evaluate(_SNAPSHOT)).get("status_url"))
                 for index in range(min(await cards.count(), 8))}
        if shown - {None, target}:
            raise BrowserActionError("tweet_not_found")

    async def _submit_modern(self, text, composer, action, *, media=None, target=None, route=None, reply_snapshot=None, quote_author=None):
        """Submit once in the new app's composer; the route names the exact reply target."""
        if media or quote_author is not None:
            raise BrowserActionError("unsupported_dom")
        routes = (["https://x.com/compose/post?in_reply_to=" + target] if target is not None else
                  ["https://x.com/compose/post", "https://x.com/compose/tweet"])
        mismatch = "tweet_not_found" if target is not None else "unsupported_dom"
        form = composer.locator("form:has(textarea:visible)")
        textbox = form.locator("textarea:visible")
        button = form.get_by_role("button", name="Reply" if target is not None else "Post", exact=True)

        async def verify(written=None):
            if route not in routes or self.page.url != route:
                raise BrowserActionError(mismatch)
            for part in (composer, form, textbox, button):
                if await part.count() != 1:
                    raise BrowserActionError("unsupported_dom")
            if target is not None:
                await self._verify_modern_reply(composer, target)
            else:
                await self._verify_standalone(composer, written)
            value = await textbox.input_value()
            if value != written if written is not None else value.strip():
                raise BrowserActionError("unsupported_dom" if written is not None else "composer_not_empty")
            # X previews a link in the text, and that preview can hold pictures.
            if not (written and _URL.search(written)) and await self._any_visible(form.locator(_DRAFT_MEDIA)):
                raise BrowserActionError("unsupported_dom" if written is not None else "composer_not_empty")
        await verify()
        await self._wait_live(textbox)
        await verify()
        await textbox.fill(text)
        deadline = time.monotonic() + 5
        while not await button.is_enabled():
            if time.monotonic() >= deadline:
                raise BrowserActionError("send_disabled")
            await asyncio.sleep(0.1)
        await self._wait_live(button)
        before = await self._submission_baseline()
        await verify(text)
        self._before_write()
        submitted_at = datetime.now(timezone.utc)
        record = await self._click_once(button, _SEND_GUARD, {"route": route, "text": text, "media": _DRAFT_MEDIA})
        if record is None:
            raise BrowserActionError("outcome_unknown")
        if record["blocked"]:
            raise BrowserActionError(mismatch)
        before |= {status_id(href) for href in record["links"]}
        target_url = urljoin("https://x.com", reply_snapshot["status_url"]) if target is not None else None
        try:
            return await self._observe_submission(before, text, action, target, submitted_at)
        except BrowserActionError as unknown:
            if unknown.detail:
                raise
        try:
            return await self._confirm_by_reading(text, action, submitted_at, before, target_url)
        except BrowserBlocked:
            raise
        except Exception:
            raise BrowserActionError("outcome_unknown") from None

    async def _visible_composer(self):
        buttons = self.page.locator('[data-testid="tweetButton"]:visible')
        modern = self.page.locator(_MODERN_COMPOSER)
        await self._wait_visible(buttons.or_(modern))
        if not await buttons.count():
            if await modern.count() != 1:
                raise BrowserActionError("unsupported_dom")
            return modern
        if await buttons.count() != 1:
            raise BrowserActionError("unsupported_dom")
        composer = buttons.locator('xpath=ancestor::*[@role="dialog"][1]')
        if await composer.count() != 1 or not await composer.is_visible():
            raise BrowserActionError("unsupported_dom")
        textboxes = composer.locator('[data-testid="tweetTextarea_0"]:visible')
        await self._wait_visible(textboxes)
        if await textboxes.count() != 1:
            raise BrowserActionError("unsupported_dom")
        return composer

    async def _open_quote_composer(self, url):
        """Open X's quote composer from the exact target's repost menu."""
        card, original, target = await self._target(url)
        source_route = self.page.url
        quoted = tweet_from_snapshot(original)
        if quoted is None or not quoted.user_handle:
            raise BrowserActionError("tweet_not_found")
        if await self.page.locator('[data-testid="tweetButton"]:visible').count():
            raise BrowserActionError("composer_not_empty")
        repost = card.locator('[data-testid="retweet"]:not(' + _QUOTED_DESCENDANTS + '), '
                              '[data-testid="unretweet"]:not(' + _QUOTED_DESCENDANTS + ')')
        button = await self._wait_visible(repost)
        if await repost.count() != 1:
            raise BrowserActionError("unsupported_dom")
        await self._verify_action_target(card, target)
        await button.click()
        options = self.page.locator('[role="menuitem"][href*="/compose/"]:visible, '
                                    '[role="menuitem"]:visible:has(a[href*="/compose/"])')
        option = await self._wait_visible(options)
        if await options.count() != 1:
            raise BrowserActionError("unsupported_dom")
        await self._verify_action_target(card, target)
        await option.click()
        composer = await self._visible_composer()
        route = self.page.url
        validate_x_url(route)
        if route not in (source_route, "https://x.com/compose/post"):
            raise BrowserActionError("tweet_not_found")
        return composer, route, target, quoted.user_handle.removeprefix("@")

    @_safe("outcome_unknown")
    async def post(self, text, media=None, community=None, media_manifest=None, quote_tweet_url=None):
        text = self._text(text)
        if community is not None:
            raise BrowserActionError("community_unverified")
        if quote_tweet_url is not None:
            composer, submission_route, target, author = await self._open_quote_composer(quote_tweet_url)
            result = await self._submit(text, composer, "post", media=media, media_manifest=media_manifest,
                                        submission_route=submission_route, quote_author=author)
            result["evidence"]["quote_of"] = target
            return result
        await self.navigate("https://x.com/compose/tweet")
        composer = await self._visible_composer()
        submission_route = self.page.url
        if submission_route not in ("https://x.com/compose/tweet", "https://x.com/compose/post"):
            raise BrowserActionError("unsupported_dom")
        return await self._submit(text, composer, "post", media=media, media_manifest=media_manifest,
                                  submission_route=submission_route)

    @_safe("outcome_unknown")
    async def reply(self, url, text, media=None, media_manifest=None):
        text = self._text(text)
        card, original, target = await self._target(url)
        source_route = self.page.url
        if status_id(source_route) != target:
            raise BrowserActionError("tweet_not_found")
        if await self.page.locator('[data-testid="tweetButton"]:visible, ' + _MODERN_COMPOSER).count():
            raise BrowserActionError("composer_not_empty")
        button = await self._wait_visible(self._target_control(card, "reply"))
        await self._wait_live(button)
        await self._verify_action_target(card, target)
        await button.click()
        composer = await self._visible_composer()
        reply_route = self.page.url
        if reply_route not in (source_route, "https://x.com/compose/post", "https://x.com/compose/post?in_reply_to=" + target):
            raise BrowserActionError("tweet_not_found")
        return await self._submit(text, composer, "reply", target=target, media=media, media_manifest=media_manifest,
                                  reply_snapshot=original, reply_route=reply_route)
