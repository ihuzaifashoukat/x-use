# Changelog

All notable changes to **x-use** (`x-use-mcp` on PyPI) are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project follows [semantic versioning](https://semver.org/). See
[ROADMAP.md](ROADMAP.md) for what is planned next.

---

## [Unreleased]

### Fixed

- Text posts, replies and follows work on X's new web app (issue #51).
  Posts with media, quote posts, `unfollow_profile`, `delete_tweet`,
  `edit_tweet` and analytics still stop with `unsupported_dom` there.
  - A reply needs the exact address `/compose/post?in_reply_to=<id>` of the
    reviewed post. x-use checks the address, the form and the text before it types,
    before it clicks and inside the click itself. If any of them changed, nothing
    is sent.
  - A post is confirmed only by a single new post ID that X created after the
    click. An older "Your post was sent" message, an older post or a post by
    another account does not count.
  - When X shows no such message, x-use loads one page and never sends again. A
    post must appear on the account's own profile with the full text and the same
    links. A reply must be the first card below the post it answers. Otherwise the
    result is `outcome_unknown`. This needs exactly one handle in `self_handles`.
  - Two possible results for one post are never a confirmation, even if one of
    them disappears.
- Likes, reposts, bookmarks, their undo actions, follows and posts wait until X's
  new web app handles events on the button. The page can show finished buttons
  about three seconds before that. A button that never becomes live is not clicked.
- `get_profile` and `follow_profile` work on profiles where X shows the join date
  as plain text followed by an arrow icon.
- `get_profile_connections` reads followers and following on X's new web app. It
  leaves out "Who to follow" suggestions.
- `unlock_inbox` works on the current chat passcode screen (issue #51), which has
  one input instead of four. x-use gives each digit to that input directly, so a
  digit cannot reach another field when the page moves the focus. It stops if the
  screen does not ask for the expected digit, and it never retries a PIN. The older
  passcode screens get their digits in the same way.
- `get_notifications` reads X's new web app (issue #51). A row must be a post or
  have a type icon. Text, links and pictures inside a post preview never set the
  event type, the date or the people. A post without its own time link has no ID
  here. A post's time comes from its ID. Other rows show only a date such as
  `Dec 5`, so their `created_at` stays `null`.
- `unfollow_profile` no longer ends as `outcome_unknown` when X adds suggested
  accounts beside the button. When a browser click reports an error but the page
  recorded the click, write tools now check the result and still never click twice.
- `post_tweet`, `reply_to_tweet` and threads stop with `ownership_unverified`
  before they type when X shows an account that is not in `self_handles`.
- `post_tweet` no longer stops with `unsupported_dom` when X moves the page from
  `/compose/tweet` to `/compose/post` while it loads. This also affected threads
  that start with a new post. x-use checks the address after the composer opens.
  It also stops if the composer shows another post, before it types and before it
  sends. A preview of a post that the text links to is fine.
- `unfollow_profile`, `delete_tweet` and deleting a conversation recognise X's
  confirmation box when X marks it as an `alertdialog`.
- `delete_tweet` and `edit_tweet` wait up to 10 seconds for a post's "…" button.
  They used to check once.
- Inbox tools can leave the Requests and Other folders. They used to look for
  X's Back button in the wrong part of the page and fail until the page was
  opened again. They now load the inbox again to change folders, instead of
  pressing Back. X may then ask for the PIN.
- The browser Docker image builds with Patchright 1.66, whose Node needs
  `libatomic1`.

## [3.4.0] - 2026-12-22

Support for X's new web app, much faster repeated reads and stricter checks that
an action hits the exact post. The 82 tools and their schemas are unchanged.

### Changed

- An identical public read within 30 seconds is answered from memory. It does
  not contact X and uses no action budget. Identical reads that arrive together
  share one page load. Writes, session changes and `resume_account_actions`
  clear the account's remembered reads. Set `mcp.read_cache_seconds` to change
  the time, or to `0` to turn this off.
- Each page safety check asks the browser once instead of up to eight times.

### Security

- The locked `docutils` is 0.23.1, which fixes CVE-2026-144963 and
  CVE-2026-144966.

### Fixed

- x-use starts installed Chrome or Edge when the bundled Chromium is missing,
  for example after a Patchright update. It used to stop with
  `browser_unavailable`, which looked like a login problem. If no browser can
  start, the error now says how to fix it.
- x-use works on X's new web app, which drops almost all `data-testid` hooks
  ([#51](https://github.com/ihuzaifashoukat/x-use/issues/51)). Accounts that
  still get the old layout keep using the old selectors.
  - The session check accepts the `Account menu` button. The new app's login
    redirect (`/i/jf/onboarding`) and signed-out landing page report
    `login_required`.
  - `get_home_feed`, `search_tweets`, `search_profile`, `get_tweet`,
    `get_thread` and `get_bookmarks` read the new post cards. A quoted post
    never supplies the outer post's id, text or media. A post whose permalink,
    author and buttons do not agree is skipped, and a page where no post can be
    identified stops with `unsupported_dom` instead of returning an empty list.
  - `get_profile`, `get_profile_posts` and `get_profile_context` read the new
    profile header, including `location` and `can_message`.
  - `like`, `unlike_tweet`, `bookmark_tweet`, `remove_bookmark`, `retweet`
    and `undo_retweet` use the new toggle buttons and confirm the result from
    `aria-pressed`. Reposts are confirmed only in the menu that the target
    post's own button opened.
  - Still stopping with `unsupported_dom` on the new layout: `post`, `reply`,
    quote posts, `follow`, `unfollow_profile`, `delete_tweet`, `edit_tweet`,
    `get_profile_connections`, and the notification and analytics tools.
- `like` and `retweet` return `outcome_unknown` when the target post can no
  longer be identified after the click. They used to report success.
- Reads no longer stop with `read_failed` after 30 seconds when X removes an
  off-screen post while the page is being read.
- `created_at` falls back to the time held in the post ID when X shows none.
- `get_profile` reads `followers_count` again when X links followers as
  `/verified_followers`.
- Opening a conversation by numeric ID on `/i/chat` now searches the native
  Requests and Other request folders when the row is not in the main inbox,
  and searches back into the main inbox from a request folder (for example
  after accepting a request). `get_conversation`, `get_conversation_controls`,
  `manage_conversation` (`accept_request`) and `send_message` work on message
  requests by ID without reloading the unlocked chat session. Sending to an
  unaccepted request returns `acceptance_required` before any composer or send
  action, leaving the draft `pending` instead of `uncertain` so it can be
  approved after accepting. `conversation_mismatch` and `unsupported_dom`
  errors now carry an allowlisted `detail` identifying the failed check, route
  and observed DOM state.
- `send_message` reuses a draft X restored in the DM composer only when it
  matches the reply exactly. Any other draft stays in place and the send stops
  with `composer_not_empty`, as before. The composer text is checked again
  just before the Send click.
- An error raised by the Send click itself now returns `send_unconfirmed`
  (diagnostics stage `click_dispatch_error`) instead of `outcome_unknown`,
  because the click may already have reached X.
- Note: in the default headless browser window (no explicit viewport set), X
  rendered its narrow layout with `BottomBar` overlapping the request prompt;
  `accept_request` scrolls the button into view and falls back to a verified
  DOM click when intercepted only by `BottomBar` or known non-interactive
  overlays, in case a desktop viewport is preferred in a follow-up.
- Chat embed waits (`_wait_messaging_view`, `_open_inbox`, conversation open
  and folder switches) now detect X's `xchatEmbedLoadError` instead of waiting
  out the 60 s timeout, attempt at most two recoveries per call (clicking a
  visible button inside the error element with chrome-safe fallback, or
  reloading the page, raising `pin_required` if reload drops the unlocked
  state), and return `chat_unavailable` with sanitized `embed_error` text
  (<=120 chars from the error element only) when the error persists.

## [3.3.0] - 2026-11-16

Quote posts, a cookie import that tolerates full Cookie-Editor exports, Playwright
1.65 support and security updates. The 82 tools and their schemas are unchanged
apart from the new optional `quote_tweet_url` argument on `post_tweet`.
Python 3.11.5 or newer is now required.

### Added

- `post_tweet` accepts `quote_tweet_url` to publish a quote post that carries
  its own text and media. It opens X's quote composer from the exact target's
  repost menu and stops before Post unless the composer shows the quoted
  author. The quote target travels with the draft to `approve_draft` and joins
  the dedup key only when set, so plain-post keys are unchanged. The legacy
  Selenium backend refuses quote posts rather than posting without the quote.

### Changed

- Python 3.11 is now the minimum. Python 3.10 reaches end of life this month,
  and the Pillow 13 security release that fixes the open Pillow advisories
  requires 3.11. The CI matrix, installers and setup script follow the new floor.
- The exact floor is Python 3.11.5. Every patched soupsieve release requires it,
  and below it the universal lock fell back to a 2018 beautifulsoup4.
  `scripts/setup_uv.py` uses Python 3.12 instead of a 3.11.0-3.11.4 caller.

### Fixed

- Browser startup works with Playwright 1.65, which moved its driver process
  from the connection to the client. x-use tracks the driver process to clean
  up the authenticated browser, so 1.65 crashed at startup with
  `'Connection' object has no attribute '_transport'`. Both driver layouts are
  supported now. If neither is found, startup stops with an operator hint
  instead of running a browser x-use cannot track.

- A Cookie-Editor export no longer passes `x-use init` and then fails `x-use doctor`
  and the MCP runtime (#38). Unusable optional cookies (for example insecure
  `no_restriction`, partitioned or duplicated ones) are skipped and reported by
  name and rule in `init`, `doctor` and the `import_cookies` result, never by
  value. Only `auth_token` and `ct0` are required, and a failure on either now
  names the cookie and the rule it broke. `x-use init` now applies the same strict
  rules as doctor and MCP, so a minimal export missing `secure` on `auth_token`/`ct0`
  now warns and asks before importing.

### Security

- Pillow 13.0 and certifi 2026.10.23 clear the advisories that were failing the
  dependency-advisory CI job.
- soupsieve 4.0 (GHSA-mmhr-3c5m-f64f, GHSA-7g44-g9rc-x53w, GHSA-6655-6qjp-jx7x)
  and opentelemetry-api 1.45.2 (GHSA-mf5v-w3w3-f6cg) clear the remaining
  dependency advisories. Playwright 1.65.1, openai 3.50, typer 0.29 and
  pytest-asyncio 1.5 are refreshed in the lock.

## [3.2.0] - 2026-10-13

A maintenance release: the same 82 tools on the MCP Python SDK v2 line, with
refreshed dependencies. MCP clients need no configuration changes.

### Changed

- The MCP server moved to the MCP Python SDK v2 line (`mcp>=2.3,<3`); v1 is no
  longer supported. `FastMCP` became `MCPServer`, which now receives the package
  version directly for `serverInfo`. Tool names, schemas, annotations and result
  envelopes are unchanged on the wire, and the 2024-11-05 through 2025-11-25
  handshake versions still negotiate. Code that imports x-use's server must use
  v2's snake_case model attributes (`is_error`, `structured_content`).
- Dependency refresh: openai 3.27, twine 7 for release checks, a setuptools 84
  build floor, Python 3.14 in the Docker image, and GitHub Actions `setup-node`
  v7, `setup-uv` v10 and `labeler` v7.
- Dependabot auto-merge also accepts signed Docker base-image patch and minor
  updates that omit the `update-type` field, derived from one unambiguous
  version transition. Major, variant and prerelease changes still need
  maintainer review. [Contributor automation](docs/CONTRIBUTOR_AUTOMATION.md).

## [3.1.0] - 2026-10-12

### Added

- A transparent 0–100 operational account-health score, evidence coverage,
  readiness blockers and criterion-level recommendations in `get_account_health`.
  It performs local checks and does not predict X enforcement or award unverified
  live-authentication points. [Scoring guide](docs/ACCOUNT_HEALTH.md).
- Explicit development-only inbox unlock allowance through `XUSE_ENV=development`
  and `XUSE_DEV_UNLOCK_DAILY_CAP`. Normal defaults remain unchanged; the durable
  attempt ledger, challenges, pauses and pacing still apply. Account safety now
  reports remaining daily allowances and the next UTC reset timestamp.
- Local runtime diagnostics (`get_runtime_info`) and a pure campaign-member
  preview (`preview_campaign_message`), bringing the inventory to
  82 tools together with the controls below, up from 70 in 3.0.0.
- Ten publishing/account/inbox controls: bounded bookmark reads, reviewed
  bookmark add/remove, unlike, undo repost, unfollow, own-post edit/delete,
  visible conversation capabilities and request/notification/deletion drafts.
  [Scope and limitations](docs/CONTROLS.md) distinguish fixture validation from
  live X support; every new mutation always requires draft approval.
- Per-tool MCP functional tracing for passing tests without recording arguments
  or private result bodies. Combined with the stdio audit, it tracks positive
  evidence separately from schema/error checks for every registered tool.
- A package-name `x-use-mcp` console entry point that starts MCP directly for
  registry/uvx clients; the existing `x-use mcp` command remains available.
- A credential-free full stdio audit for every tool, all prompts/resources and
  restart persistence, also run against the installed wheel in CI.
- Task-oriented documentation, workflow examples, reusable brand assets,
  contribution forms and clearer installation and capability descriptions.
- Weekly dependency updates, verified patch/minor auto-merge eligibility,
  CodeQL analysis, dependency review, PR path labels and issue triage labels.
  A required CI aggregate blocks merging when any test matrix or policy fails.
- Guarded manual release recovery runs corrected CI fixtures while building the
  original published tag. Runtime and packaging differences are rejected, and
  the full cross-platform verification remains required before publication.

### Fixed

- Account changes cancel older cold starts and invalidate queued acquisitions
  before they can publish stale sessions. Invalid account requests no longer
  evict a healthy context before credential, proxy and ownership checks.
- Proxy resolution rejects broken pools, missing environment values and malformed
  routes without silently using a direct connection. Selenium rejects unsupported
  proxy authentication and routing overrides; probes use the configured backend
  with a separate cookieless browser.
- Account cookie imports follow the selected configuration directory instead of
  a global destination; relative-path diagnostics and inline-source precedence
  match startup. Duplicate account IDs are rejected before saving, and validation
  errors identify invalid fields without echoing credential values.
- Patchright/Playwright idle cleanup retires the browser and driver after the last
  context, including failed authentication startup. Teardown is serialized with
  fresh startup; process ownership is retained until exit is verified. Windows
  cleanup checks pinned process handles as well as empty Job accounting.
- Session diagnostics report lifecycle and transport evidence without claiming a
  fresh login check. Async account health uses the same strict cookie loader and
  path resolution as startup. Lock I/O errors are no longer reported as contention.
- Cookie import accepts cookies-only storage-state envelopes, rejects duplicate
  JSON keys, conflicting expiry and unsupported partition metadata, and saves
  normalized arrays atomically with rollback. Serialized size is checked before
  replacement, and malformed config errors cannot echo inline credentials.
- Queued browser actions retain their queue and action IDs in the durable ledger
  before execution. Recovery repairs queue history after interruption without
  automatically resending; cancellation and journal errors preserve recovery
  metadata. Queue pacing rechecks account state and duplicate work before execution.
- Draft approval uses explicit confirmed-duplicate evidence instead of guessing
  success from words in an error message.
- Inbox menus are dismissed after supported failures without hiding the original
  error. Disabled or ambiguous notification controls are rejected, and an already
  applied mute/unmute state is reported without another click.
- Selenium closes partially initialized browsers, verifies the X cookie origin,
  and avoids logging driver errors that can echo cookies. Publishing rejects
  incomplete media preparation and stale or unrelated success evidence.
- Legacy signed-in profile detection parses exact HTTPS X/Twitter hosts and a
  valid handle path. Deceptive domains, embedded URLs and query text cannot
  corrupt the identity used for own-post avoidance.
- Runtime diagnostics report configured async/Selenium workflow support and
  effective unlock policy without reading account journals or starting a browser.
- Inbox controls recognize the current Conversation info route and its bound
  More popover, preserve numeric conversation references through draft approval,
  wait for participant headers to hydrate, and close the info sheet after
  inspection or notification changes. Unsupported modern deletion is reported
  explicitly. A reviewed live mute/unmute cycle restored the original state.
- Bookmarks now recognize the observed `/i/history` redirect and verify the
  selected Bookmarks tab throughout collection. Likes/history cannot be silently
  substituted for the requested feed.
- Draft approval advertises destructive behavior for post edits/deletions and
  conversation deletions. Stale reviewed text and mismatched identities stop
  before final submission; unconfirmed writes remain uncertain.
- Conversation identity parsing no longer concatenates inline button text into
  a username. Request acceptance can confirm a move to the main inbox only when
  the observed conversation ID and participants remain unchanged.

- Media-only post reads, delayed target hydration and profile connection cells
  containing other handles in their biographies now preserve exact identity.
- Missing public engagement counters remain unknown instead of becoming zero;
  inline cookie health uses strict content validation.
- Explicitly rejected campaign drafts release cross-campaign reservations;
  missing or uncertain draft outcomes remain blocked.
- Concurrent stdio servers sharing one data home fail before loading cached
  draft/queue state; operating-system ownership releases on process exit.
- Shared README links resolve correctly from PyPI, package metadata includes
  project URLs, and capability claims distinguish defaults and execution paths.
- README branding uses permanent public image URLs; a repository-hosted star
  history snapshot and current-star badge replace the unavailable chart embed.
- The protocol audit canonicalizes its own macOS temporary directory without
  relaxing private-state link checks. Idle lifecycle fixtures use elapsed-time
  deadlines and explicitly reproduce coarse Windows timer behavior.
- Cancellation tests arm their deadline after the intended execution phase is
  observed, so slow initial storage cannot be mistaken for cancellation after
  a confirmed send. This changes CI fixtures only.
- The PIN privacy test uses deterministic unique fixture IDs, preventing random
  identifier collisions with its synthetic PIN from reporting a false leak.
- The subprocess ownership test allows 30 seconds for cold interpreter startup
  on busy Windows development hosts; its lock and release assertions are unchanged.

## [3.0.0] - 2026-10-09

### Added

- V3 Outreach: 70 MCP tools, seven workflow prompts, and seven
  bundled agent skills, with a Claude Code plugin and local marketplace.
- A dedicated `x-use-inbox` skill for contextual messages, unread/request
  triage, structured notifications and uncertain-delivery recovery.
- Structured inbox, conversation, notification, profile, thread, and media
  reads. Inbox filters expose unread evidence and request folders; analytics
  availability reports subscription gates explicitly.
- Local outreach leads, campaigns, suppression, and delivery tracking, plus
  reviewed multi-post threads and replies with durable segment progress.
- An async Patchright runtime with isolated account contexts, proxy routing,
  bounded session capacity, account locks, and owned-process cleanup.
- One-command uv setup, a universal dependency lock, stable `X_USE_HOME`
  configuration, and expanded installation diagnostics.
- CI for Windows, Linux, and macOS on Python 3.10–3.14, installed-wheel browser
  fixtures, dependency advisory checks, container checks, and release gates.
- Explicit MCP tool annotations and Glama metadata for capability discovery.

### Changed

- Supported same-page actions reuse verified browser state. Chat transitions
  wait for the selected conversation's header and messages before returning.
- MCP failures set protocol error status; startup reserves stdout for the
  transport, and local diagnostics and campaign results are bounded.
- Root and packaged setup skills document installation and client registration;
  the existing deferred SDK import keeps startup work limited.
- Containers separate credential-free introspection from the browser runtime.
- Fresh interactive setup offers a Patchright settings preset and an inactive
  reviewed-outreach account. Existing configurations remain the default to keep;
  working Selenium batch presets are explicitly labelled and retain their purpose.
- Contribution, setup, skill, configuration and runtime documentation describe
  the current execution paths. Tracked data contains dummy input examples; the
  obsolete account-metrics snapshot was removed.

### Fixed

- Fresh PyPI installations include starter setup templates. Source preset
  discovery is independent of `X_USE_HOME`, and setup creates private
  configuration files while preserving existing files unless replaced explicitly.
- Interrupted drafts, queued writes, and uncertain thread segments no longer
  become automatic resend candidates. State is persisted before being exposed.
- Private state permissions, cookie validation, reviewed attachment snapshots,
  media download isolation, and legacy repost deduplication are enforced.
- Inbox reload loops, stale conversation reads, timestamp-contaminated message
  bodies, and pending-message confirmation during UI hydration have regression
  coverage. Unknown read or reply state remains explicit.
- Cold-start cancellation on older supported Python versions drains the pending
  session before returning. Browser timeouts preserve the reserved action ID
  needed to inspect uncertain writes. Repeated cancellation retains the account
  lock until bookkeeping settles and preserves confirmed delivery outcomes.
- Cross-platform tests isolate default state, cookie fallbacks and proxy counters
  from local account files. Installed-package smoke checks resolve native macOS
  temporary-directory paths before applying private-state checks. Browser
  ownership capture accepts macOS process timestamps padded by `ps` while
  retaining strict date and process-identity validation.

### Migration from 2.x

- The default MCP backend is Patchright. Install its matching Chromium with
  `python -m patchright install chromium`, or use the one-command setup script.
  Existing Selenium batch workflows remain available with explicit legacy presets.
- Use an absolute `X_USE_HOME` for stable private state. Import valid X cookies;
  sample credentials are placeholders and cannot authenticate an account.
- Interrupted approved drafts become uncertain, and interrupted queue writes
  stop for inspection. Reconcile their outcomes before attempting another write.
- MCP structured errors now also set `isError=true`; clients should inspect both
  protocol status and the returned recovery metadata.

Validation scope and remaining limitations are recorded in
[the resilience audit](docs/RESILIENCE_AUDIT.md) and
[the tool validation matrix](docs/TOOL_VALIDATION.md).

---

## [2.4.1], 2026-07-25

### Fixed

- **Every shipped `SKILL.md` had invalid YAML frontmatter.** 2.4.0 removed em
  dashes from the skills pack and replaced several with colons, which landed
  inside unquoted `description` values. A colon followed by a space makes YAML
  read the rest of the line as a nested mapping, so all eleven files failed to
  parse with "mapping values are not allowed in this context" and no skill
  consumer could load them.

  The descriptions are rewritten to carry no colon at all.
  `tests/test_skills_pack.py` now parses the frontmatter as real YAML instead of
  matching line prefixes, which is why the original slipped through, and also
  checks the Agent Skills spec limits (name charset and length, description
  length, no XML tags, name matches its directory). The em-dash rule is pinned
  in the same file so fixing one cannot break the other again. Adds `pyyaml` as
  a dev dependency.

---

## [2.4.0], 2026-07-25

### Fixed

- **`src/xuse/__init__.py` reported version 2.0.0.** It had been stale since the
  v2.0 release because nothing inside the package read it. External scanners do:
  the LobeHub directory listed x-use as 2.0.0 next to a 2.3.1 release. The version
  now lives in exactly one place and `pyproject.toml` derives its own from it via
  setuptools' dynamic-version attr, so a second literal cannot reintroduce the
  drift. `tests/test_version_integrity.py` pins `__init__.py`, `pyproject.toml`,
  `server.json`, `CHANGELOG.md`, and the MCP handshake to one another.

- **The MCP handshake advertised the SDK's version as x-use's.** `FastMCP` takes
  no `version` argument, so the wrapped low-level server's stayed `None` and every
  client was told x-use was "1.28.1". `create_server` now sets it explicitly.

### Added

- **MCP prompts.** Five workflow prompts (`research_niche`, `draft_replies`,
  `review_and_publish`, `daily_check`, `setup_account`) in
  `src/xuse/mcp/prompts.py`. The bundled `SKILL.md` pack only works in clients
  that implement Agent Skills; prompts are the protocol-native equivalent and
  work anywhere, including Claude Desktop, Cursor, and Windsurf. `draft_replies`
  is lane-aware: drafts and queued items live in separate stores with no bridge,
  so it names one lane's tools and never both.

- **MCP resources.** Four read-only context surfaces in
  `src/xuse/mcp/resources.py`: `xuse://accounts`, `xuse://accounts/{account_id}`,
  `xuse://accounts/{account_id}/persona`, and `xuse://drafts/pending`. None start
  a browser, and all run the same masking as the tools. The persona one is the
  point: it is exactly the context a drafting turn needs, and attaching it costs
  no turn.

- **`SKILL.md` at the repository root**, generated by `scripts/sync_skills.py`
  from the canonical `x-use` router skill plus an install footer. Agents that
  clone or index the repo look for a root skill file. `tests/test_skills_sync.py`
  fails on drift, so it stays a mirror rather than a fourth hand-edited copy.

- LobeHub badge in the README, which is how a listing is claimed by its owner.

- **`search_profile`, a read-only MCP tool for reading one profile's recent posts.**
  32 → 33 tools. The scraper could already read profile timelines, but the only way
  to reach that was `run_cycle`, which is the one tool with no draft gate in front
  of it. Watching a competitor should not require the ungated batch path.

  `profile` accepts a handle (`@nasa` or `nasa`), a profile URL, or a tweet URL,
  which resolves to its author. The handle is validated against X's charset and a
  canonical `https://x.com/<handle>` is rebuilt from it, so query strings,
  fragments, and extra path segments are discarded rather than navigated. Foreign
  hosts and x.com app routes (`/home`, `/i`, `/search`) error before a browser
  starts.

  It also closes a gap in performance tracking: nothing reported how a published
  post did, and re-reading your own timeline is the answer.

---

## [2.3.1], 2026-07-25

Packaging, documentation, and release plumbing. No changes to `src/`, so behaviour is
identical to 2.3.0. The reason this exists as a release rather than a docs commit: the
official MCP Registry verifies PyPI ownership by reading the `mcp-name` marker out of the
package description, PyPI descriptions are immutable once uploaded, and 2.3.0 shipped
before the marker existed. Registration needs a version that carries it.

### Added

- `server.json` at the repo root, the manifest for the official MCP Registry.
- An `mcp-name` ownership marker in the README, which flows into the PyPI description
  because `pyproject.toml` sets `readme = "README.md"`.
- An `mcp-registry` job in `publish.yml` that publishes to the registry after PyPI on every
  release. It authenticates with GitHub OIDC so no secret is stored, rewrites the
  `server.json` version from the release tag so the manifest cannot drift, and refuses to
  publish unless the released PyPI description actually carries the marker.

### Changed

- `BEST_PRACTICES.md` moved to `docs/BEST_PRACTICES.md` and was rewritten for 2.3. It had
  drifted badly: it referenced `src/main.py` and pre-src-layout module paths, described the
  gemini/openai/azure provider stack that 2.2 replaced with a single OpenAI-compatible
  client, said LLM keys could not come from the environment when `.env` now takes precedence
  over `settings.json`, and listed draft mode and `x-use doctor` as planned when both had
  shipped. Now covers the queue gate, the proxy MCP tools, cookie expiry checks, and the
  percent-encoding rule for proxy credentials.
- GitHub Actions bumped off the deprecated Node 20 runtime: `checkout` v4 to v7,
  `setup-python` v5 to v7, `upload-artifact` v4 to v7, `download-artifact` v4 to v8.
- Em dashes removed throughout the user-facing documentation.

---

## [2.3.0], 2026-07-25

Agent-native media, personas, composite draft staging, and proxy pool management, followed
by a hardening wave driven by live testing against a real X account. **25 → 32 MCP tools.**

### Added

- **`get_tweet(account, tweet_url, include_images=true)`**, read-only fetch of a single
  tweet: text, author, like/retweet/reply/view counts, typed media, and the account persona.
- **Typed media on scraped tweets**, `ScrapedTweet.media` carries photos with alt text
  (`tweetPhoto`) and video posters (`videoPlayer`), deduped by URL, with avatars excluded.
- **Image pipeline**, photos are returned to vision-capable clients as MCP `ImageContent`
  alongside the JSON envelope. Fetches are restricted to `*.twimg.com`, capped at 8 MB with
  a 5 s timeout, and re-encoded with Pillow to JPEG ≤1024 px. Any failure degrades to
  URL-only and never errors the tool. Adds Pillow as a dependency.
- **`include_images` on `search_tweets` and `prepare_reply`**, opt-in on search (first photo
  of up to 5 tweets), on by default for single-tweet reads.
- **Freeform `persona` per account**, set through `add_account` / `update_account`, readable
  via `get_account`, and prepended to reply and post prompts when present.
- **Composite draft-only tools**, `research_and_stage(account, keywords, max_items)` runs
  per-keyword search, dedupes by tweet id, applies a keyless relevance heuristic, sorts by
  like count, and stages persona-aware reply drafts; `draft_post_variations(account, topic,
  count)` stages N persona-aware post drafts. Both refuse paused accounts.
- **Proxy pool management over MCP**, `list_proxies`, `add_proxy`, `remove_proxy`,
  `test_proxy`. Members are masked in every response, and `settings.json` writes are
  validated, backed up, and replaced atomically.
- **Bundled agent skills pack**, 5 `SKILL.md` files shipped in the wheel as package data,
  installed by `x-use skills install [--force]` (never overwrites without `--force`) and
  offered at the end of `x-use init`. `x-use skills list` enumerates them.
- **Claude plugin marketplace**, `plugins/x-use/`, kept byte-identical to the shipped skills
  pack by `scripts/sync_skills.py` and a CI drift guard.
- **Persona starter presets** under `presets/personas/`.
- **Documentation**, `docs/MCP_GUIDE.md` (full 32-tool reference) and
  `docs/SETUP_PROMPT.md` (one-prompt setup).
- **`get_account_health`** now surfaces corrupt-on-disk `settings.json` / `accounts.json`
  parse errors instead of silently reporting healthy.

### Changed

- Default LLM `max_tokens` raised to **1200**. Reasoning models were spending the entire
  budget on reasoning tokens and returning empty replies.
- An empty completion with `finish_reason="length"` is now retried once at
  `max(2 × max_tokens, 1200)` instead of failing.
- Preset `max_tokens` pins raised to match.
- The cookie handshake no longer performs a post-cookie refresh, it was redundant, and
  dropping it removes one full page load from every cold start.

### Fixed

**Security**

- Mask the **entire** URL userinfo everywhere. The previous `user:***@` shape leaked
  usernames and, for token-style URLs (`scheme://TOKEN@host`), the whole credential.
- **Mask userinfo containing `/`, whitespace, or a second `@`.** The regex introduced with
  the masking work above could not match those characters, so `http://user:pa/ss@host` was
  emitted **completely unmasked** and `http://user:p@ss@host` leaked its tail, reachable
  through `list_proxies`, `get_account`, and any proxy error message, because
  `validate_proxy_url` accepts all three forms. Masking now scans the URL authority directly
  rather than pattern-matching it. The same regex had been copied into three modules, so
  fixing one left two leaking; `xuse.utils.sanitize.mask_url_userinfo` is now the single
  implementation and `proxy_manager.mask_proxy_url` / `proxy_tools.mask_proxy` delegate to it.
- `sanitize_text` now masks credentials embedded in free-form error prose, not only in
  strings that are entirely a URL.
- Sanitize the queue's `last_error` before it is persisted or reported.
- Mask credentials in all proxy tool error text.
- Restrict image fetches to an explicit `*.twimg.com` allowlist.

**Queue**

- A cancellation issued while the drain is sleeping between actions is now honored.
- Items stuck in `processing` after a crash are recovered to `pending` on load.
- Draining across all accounts now skips paused accounts.
- Dedup keys include media and community, so materially different posts no longer collide.

**Sessions and browser lifecycle**

- Cold start and close are cancel-safe.
- An unresponsive driver is force-quit rather than leaked.
- Cookie files are shape-validated before use.
- Fixed the proxy pool import that silently disabled `pool:<name>` resolution.

**Config writes**

- Backup failures are wrapped as `ConfigWriteError` and block the write, preserving the
  "backup before replace" guarantee.
- Proxy validation is shared between the MCP proxy tools and the accounts write gate.
- Orphaned cookie copies are cleaned up when a mutation fails.
- **A failed `add_account`/`update_account` no longer deletes the account's live cookie
  file.** Importing a `cookie_file` overwrites `config/<id>_cookies.json`, and the
  orphan-cleanup above then unlinked that path on a failed config write, so
  `update_account(cookie_file=…, proxy="bad-url")` returned `ok:false` *and* destroyed a
  working login that is backed up nowhere, while `accounts.json` still referenced it. The
  import now stashes any pre-existing cookie file and restores it on rollback, deleting only
  files the import actually created.
- A corrupt config file surfaces as an error instead of being treated as empty.

**Pacing and metrics**

- Pacing is applied on failed actions, not only successful ones.
- Added a per-account pacing lock.
- Dedup survives across day boundaries.
- Metrics writes are atomic, and write ordering is hardened.

**LLM, doctor, wizard, media**

- Cookie expiry is checked, not just cookie presence.
- Placeholder API keys are detected and reported as unconfigured.
- Prompt echo is stripped from completions.
- JSON scanning is more tolerant of surrounding prose.
- Pixel and stream gates added to the media path.
- Safety fixes in the init wizard.

**Engine truthfulness**

- No action reports success without confirmation.
- Navigation failures are respected instead of being swallowed.
- Fixed community targeting, and URL, encoding, and user-agent handling.

**Other**

- `test_proxy` fails cleanly on dead proxies: no egress IP is a probe failure rather than
  `ok: true` with a null IP, and the page-load wait is capped at 25 s.
- `images_for_tweet` filters images before applying the limit, so the cap is not consumed by
  entries that are later discarded.

### Notes

The two most severe fixes in this release, the cookie-file deletion and the userinfo
masking gap, were regressions introduced *within* this release cycle by the hardening
commits themselves (`3d0c608` and `b150c5e`). Neither ever reached a published version;
2.2.0 is unaffected. Both are now covered by regression tests
(`tests/mcp/test_cookie_import_rollback.py`, `tests/utils/test_sanitize_userinfo.py`).

Test suite: **599 passing**, up from 551, with no network or browser required.

---

## [2.2.0], 2026-07-24

### Changed

- **Single OpenAI-compatible LLM client** replaces the gemini/openai/azure provider stack.
  Configure one `llm` block (`api_key`, `base_url`, `model`); the service returns `None`
  when unconfigured rather than failing.
- Interactive MCP use can now run keyless, the calling agent writes the text via the
  `prepare_reply` context tool. The server-side LLM is only needed for `"auto"` text and
  background automation.

### Fixed

- Six bugs found in live testing against a real X account.

---

## [2.1.0], 2026-07-24

Released by version bump; not tagged.

### Added

- **Account management tools**, `add_account`, `update_account`, `set_account_active`,
  `remove_account`, with validated, backed-up, atomic writes to `accounts.json`.
- **Persistent scheduled-action queue**, `queue_post`, `queue_engagement`,
  `cancel_queued_action`, `process_queue`, plus an opt-in `auto_drain` worker, with
  `not_before` scheduling, jittered pacing, per-action daily caps, and crash recovery.
- **Support tools**, `list_drafts`, `get_draft`, `reject_draft`, `get_run_status`,
  `get_account_health`.
- Full 24-tool contract test.

### Fixed

- Paused accounts are respected on enqueue and on drain-all.
- Seven correctness bugs from the v2.1 audit.

---

## [2.0.0], 2026-07-24

The **`twitter-automation-ai` → `x-use`** relaunch. Breaking: the package moves to a
src-layout at `src/xuse/`, imports change, and the primary entry point becomes the `x-use`
CLI.

### Added

- `pyproject.toml` and a src-layout package (`xuse/core`, `xuse/features`, `xuse/utils`,
  `xuse/models`). Published to PyPI as **`x-use-mcp`**.
- **CLI (Typer)**, `x-use init` (interactive wizard), `x-use run`, `x-use mcp`,
  `x-use doctor`.
- **MCP server over stdio** on the official MCP Python SDK, with `list_accounts`,
  `post_tweet`, `generate_and_post`, `search_tweets`, `reply_to_tweet`, `engage`,
  `run_cycle`, and `get_metrics`.
- **Draft / approval mode**, on by default: write tools return a draft; `approve_draft`
  executes it. Nothing goes live without explicit approval unless deliberately opted out.
- Lazy per-account browser session pool with idle timeout.
- `config/accounts.example.json`, tightened `.gitignore` around cookies and `.env`.
- Public `ARCHITECTURE.md` and `BEST_PRACTICES.md`.

### Changed

- Python floor raised to 3.10+.

### Deprecated

- `python src/main.py` still works, with a warning pointing to `x-use run`.

[Unreleased]: https://github.com/ihuzaifashoukat/x-use/compare/v3.4.0...HEAD
[3.4.0]: https://github.com/ihuzaifashoukat/x-use/compare/v3.3.0...v3.4.0
[3.3.0]: https://github.com/ihuzaifashoukat/x-use/compare/v3.2.0...v3.3.0
[3.2.0]: https://github.com/ihuzaifashoukat/x-use/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/ihuzaifashoukat/x-use/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/ihuzaifashoukat/x-use/compare/v2.4.1...v3.0.0
[2.4.1]: https://github.com/ihuzaifashoukat/x-use/compare/v2.4.0...v2.4.1
[2.4.0]: https://github.com/ihuzaifashoukat/x-use/compare/v2.3.1...v2.4.0
[2.3.1]: https://github.com/ihuzaifashoukat/x-use/compare/v2.3.0...v2.3.1
[2.3.0]: https://github.com/ihuzaifashoukat/x-use/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/ihuzaifashoukat/x-use/compare/v2.0.0...v2.2.0
[2.1.0]: https://github.com/ihuzaifashoukat/x-use/compare/v2.0.0...v2.2.0
[2.0.0]: https://github.com/ihuzaifashoukat/x-use/releases/tag/v2.0.0
