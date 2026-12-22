Configuration Reference

Version 3.1.0 adds a process-scoped development unlock allowance. Set
`XUSE_ENV=development` and `XUSE_DEV_UNLOCK_DAILY_CAP=20` on that server only.
The accepted override range is 1–50; it cannot enable an explicitly disabled
unlock action. Existing attempt counts, pauses and pacing still apply. See
[development inbox testing](../CONTRIBUTING.md#development-inbox-unlocking).
`get_account_safety` exposes remaining budgets and the next UTC reset timestamp.

Overview

- Summarizes key fields in `config/settings.json` and `config/accounts.json`.
- The app is tolerant of optional fields. Unknown keys are ignored by Pydantic models unless explicitly used.
- The MCP server defaults to Patchright. `browser_settings` driver and stealth options describe the legacy Selenium CLI/backend; use the `mcp` fields below for the new runtime. See [BROWSER_RUNTIME.md](BROWSER_RUNTIME.md) for recovery and supported operations.

settings.json

- llm
  - api_key, base_url, model, the single OpenAI-compatible LLM client. Every major provider (OpenAI, OpenRouter, Azure's OpenAI-compatible endpoint, Gemini's OpenAI-compatible endpoint, local vLLM/Ollama) speaks this API; base_url selects which one you are talking to.
  - Environment override: `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`, from the process environment or a `.env` file at the project root (see `.env.example`), take precedence over the values here: **env > settings.json**.
  - Placeholder values (e.g. `YOUR_OPENAI_API_KEY`) are rejected from BOTH sources; with no valid key the client is simply not initialized and server-side generation is disabled (interactive MCP use does not need it, the calling agent writes the text). Key values are never logged, logs state only which source supplied a key.
  - Only used by `"auto"` text generation, structured analysis, the composite MCP tools (`research_and_stage`, `draft_post_variations`), and background automation (run_cycle, pipelines). All other interactive MCP tools accept explicit text and work keyless.
- api_keys (legacy)
  - openai_api_key is honored as a last-resort fallback for the llm client key (after env and llm.api_key).
  - gemini_api_key, azure_openai_api_key, azure_openai_endpoint, azure_openai_deployment, azure_api_version: ignored with a one-time warning, move to the `llm` block.
- twitter_automation
  - response_interval_seconds: Base delay between actions.
  - media_directory: Folder for downloaded media.
  - processed_tweets_file: CSV for processed action keys.

Community Engagement (in `twitter_automation.action_config` or per-account override)
- enable_community_engagement: Enable engaging with posts from the configured `community_id` timeline.
- enable_community_likes: Toggle liking community posts.
- enable_community_retweets: Toggle retweeting community posts (quotes collapsed to retweet).
- max_community_engagements_per_run: Cap on total community actions per run (like/retweet/quote/reply).
- enable_community_replies: Enable generating and posting replies in the community.
- max_community_replies_per_run: Cap for community replies per run.
- community_reply_only_recent_tweets_hours: Optional age limit (in hours) for replying to community posts.

Notes
- Community engagement uses the same relevance and action decision heuristics configured in `engagement_decision` and the per-account `ActionConfig` thresholds. When the decision output is `repost`, the orchestrator maps it to a retweet for community posts.
  - For cookie-based login, ensure JSON contains valid `auth_token` and `ct0` for the same domain as `cookie_domain_url`. If cookies are invalid/expired, set `browser_settings.login_wait_seconds` (e.g., 60–120) and complete manual login; the run will continue once signed-in is detected.
  - analysis_config
    - enable_relevance_filter: { competitor_reposts, likes, keyword_replies }
    - thresholds: { competitor_reposts_min, likes_min, keyword_replies_min? }
  - engagement_decision
    - enabled, use_sentiment
    - thresholds: { quote_min, retweet_min, repost_min }
  - action_config
    - min_delay_between_actions_seconds, max_delay_between_actions_seconds
    - enable_competitor_reposts, max_posts_per_competitor_run, repost_only_tweets_with_media,
      min_likes_for_repost_candidate, min_retweets_for_repost_candidate,
      competitor_post_interaction_type, prompt_for_quote_tweet_from_competitor
    - enable_keyword_replies, max_replies_per_keyword_run, reply_only_to_recent_tweets_hours, avoid_replying_to_own_tweets
    - enable_keyword_retweets, max_retweets_per_keyword_run
    - enable_content_curation_posts, max_curated_posts_per_run
    - enable_liking_tweets, max_likes_per_run, like_tweets_from_keywords, like_tweets_from_feed
    - enable_thread_analysis
    - llm_settings_for_post, llm_settings_for_reply, llm_settings_for_thread_analysis
- logging: level, format, (optional file/console handlers)
- browser_settings
  - type: chrome|firefox, headless, user_agent_generation, custom_user_agent
  - proxy: global proxy URL (overridden by a non-empty account route). Missing/empty account routes inherit it. Invalid URLs, unresolved environment variables and missing/empty configured pools fail before launch; they never select a direct route.
  - proxy_pools: { name: [ "http://user:${ENV}@host:port", ... ] }
  - proxy_pool_strategy: hash|round_robin
  - proxy_pool_state_file: path for round-robin counters
  - Async backends support HTTP/HTTPS with optional credentials and unauthenticated SOCKS5. Legacy Chrome supports unauthenticated HTTP/HTTPS/SOCKS4/SOCKS5; Firefox supports unauthenticated HTTP/SOCKS4/SOCKS5. Unsupported authentication, transport or conflicting browser routing flags are rejected. `round_robin` is legacy-only; async account pools use stable hashing.
  - Pool management surface: the `list_proxies`, `add_proxy`, `remove_proxy`, and `test_proxy` MCP tools manage these pools. Pools remain editable by hand; MCP writes are validated, backed up in a `backups/` directory beside the selected settings file, and atomic. Credentials are masked (`scheme://***@host:port`) in tool responses.
  - window_size, driver_options, timeouts
  - use_undetected_chromedriver: bool (Chrome only)
  - enable_stealth: bool (Chrome only)
  - cookie_domain_url: base URL for cookie domain navigation (e.g., https://x.com)
  - login_wait_seconds: Optional. If > 0, after applying cookies the browser opens X home and waits up to this many seconds for a signed-in state. Use this to complete manual login once when cookies are missing/expired.
  - chrome_driver_path / gecko_driver_path (optional): use a specific local driver binary. The app prefers local drivers if found.
- mcp (settings for the `x-use mcp` server)
  - browser_backend: `patchright` (default), `playwright` for optional driver compatibility, or `selenium` for explicit legacy compatibility. The Playwright option requires installing the `playwright` extra. The old `run_cycle` batch tool requires Selenium; community audience writes are not verified on either async backend.
  - browser_headless: bool, default `true`.
  - browser_channel: `null` for the matching bundled Chromium (or installed Chrome, then Edge, when that build is missing), `chrome`/`msedge` for installed browsers, or `chromium` for bundled full Chromium. Run `python -m patchright install chromium` for the default bundled browser (`python -m playwright install chromium` for that optional backend). `x-use doctor` checks the driver and executable selected by these settings.
  - max_browser_sessions: integer 1-16, default `4`; limits warm isolated contexts within one server process.
  - draft_mode: bool, default `true`. When on, write tools (`post_tweet`, `generate_and_post`, `reply_to_tweet`, `engage`) build the full payload, store a draft, and change nothing until `approve_draft(draft_id)` is called. Messages and follows always require individual approval, even when this setting is `false`.
  - session_idle_timeout_seconds: idle timeout before unused account contexts are reaped. Default `600`. Once all contexts are gone, the async pool also retires the idle browser/driver; later work can launch a fresh runtime after verified cleanup. Active calls and startup are protected from idle retirement.
  - cold_start_timeout_seconds: max wait for a browser session to cold-start before the tool call fails with a structured error. Default `180`.
  - tool_timeout_seconds: finite positive overall browser-operation timeout, default `180`. Cancellation cleanup completes before returning; an interrupted write may have an uncertain outcome and must be inspected by action ID.
  - messaging_timeout_seconds: finite positive wait for inbox or passcode UI to render, default `60`. Known login, passcode, and rate-limit gates still return early.
  - read_cache_seconds: finite nonnegative seconds that an identical public read (profiles, posts, threads, searches, the home feed and bookmarks) is answered from memory, default `30`. A repeated read contacts X zero times and uses no action budget. Any write, a session change or `resume_account_actions` clears the account's remembered reads. Inbox, conversation, notification and analytics reads are never remembered. `0` turns this off.
  - drafts_file: path of the persistent draft store (JSONL). Default `data/drafts.jsonl` under the project root.
  - safety_file: SQLite policy/attempt ledger path, default `data/action_safety.sqlite3`. Share this file and consistent account IDs across local clients; different databases/hosts do not share budgets.
  - outreach_file: account-scoped leads, suppression and campaigns SQLite path, default `data/outreach.sqlite3`.
  - safety.read_interval_seconds / safety.write_interval_seconds: finite nonnegative minimum attempt spacing, defaults `2` / `90`.
  - safety.max_actions_per_minute: positive integer shared attempt cap, default `6`.
  - safety.daily_caps: nonnegative integer UTC-day caps for known actions, default `{read: 300, post: 5, reply: 15, like: 30, retweet: 10, message: 10, follow: 10, unlock: 5, bookmark: 30, inbox: 20}` in the development tree. The last two budgets cover the new reviewed controls. Edits/deletions share `post`; reversal actions share their original action budget. Zero disables the action. Failed attempts count, and account pauses survive restarts.
  - Safety caps are operator policy, not X-published limits or a guarantee against account restrictions. They apply to both async browser drivers through granular tools, draft approval and queue executors.
  - The owner inbox PIN is supplied through a server environment variable (`XUSE_INBOX_PIN` by default), then consumed once by `unlock_inbox`. Never place it in settings, cookie exports, drafts or tool arguments.

- queue (settings for the scheduled-action queue MCP tools: `queue_post`, `queue_engagement`, `process_queue`)
  - store_file: JSONL persistence for queued actions (repo-relative or absolute). Default `data/engagement_queue.jsonl`.
  - max_actions_per_run: hard budget per `process_queue` call, per account. Default `5`.
  - min_delay_seconds / max_delay_seconds: uniform jitter range between executed actions. Defaults `90` / `240`.
  - max_attempts: attempts before an item is marked `failed`; failures requeue with linear backoff (`min_delay * attempts`). Default `2`.
  - daily_caps: per-account, per-action daily ceilings (UTC day), counted from the queue store itself. Default `{post: 5, reply: 15, like: 30, retweet: 10}`.
  - auto_drain.enabled: opt-in background worker inside the MCP server. Default `false`.
  - auto_drain.interval_seconds: seconds between auto-drain ticks. Default `900`.
  - auto_drain.max_actions_per_account: per-account budget per tick. Default `3`.
  - Queued items execute only via an explicit `process_queue` call or the auto-drain worker. Queue caps/pacing apply on both paths, and the async browser safety ledger also applies. A queued uncertain write cannot automatically bypass the action ledger's duplicate guard.

MCP media behavior (`get_tweet`, `prepare_reply`, `search_tweets`, `search_profile`, `get_thread`)

- include_images: `true` by default for `get_tweet` and `prepare_reply`; opt-in for search, profile and thread reads. Images attach as MCP content for vision-capable clients.
- Bounds: up to four photos per individual post, or the first photo of up to five posts per search/profile result. Thread reads attempt up to five eligible photos/video posters with concurrency three and return source mappings and coverage. A poster is not the video's content; audio/video transcription is unavailable.
- Re-encode: downloaded images become JPEG, at most 1024px on the long edge and 200KB. Downloads have an 8MB byte cap, a 40-million-pixel decode cap and bounded timeouts. Failed images retain their URL metadata without failing the read.
- Transport: public HTTPS image hosts are restricted, redirects are disabled, and no account cookies or ambient authentication are sent. HTTP/HTTPS account proxies carry the media request; SOCKS accounts retain URLs without downloading. An invalid route never falls back to direct access.
- Fallback: the structured result preserves media URLs, available alt text and media type when image blocks are unavailable. Clients without image support cannot analyze the pixels from metadata alone.

accounts.json (per account)

- account_id: string
- is_active: bool
- cookies: [ cookie objects ] (optional)
- cookie_file_path: string (recommended)
- proxy: URL, `${VAR}` interpolation, or "pool:<pool_name>". Async backends use the account value first, then `browser_settings.proxy` when absent. Pools require a stable `hash` strategy; `round_robin` is a legacy Selenium option. Invalid configured routes never fall back to direct access. HTTP/HTTPS and unauthenticated SOCKS5 are supported by the async runtime; authenticated SOCKS5 and SOCKS4 are rejected there.
- post_to_community: bool, community_id: string?, community_name: string?
- target_keywords or target_keywords_override: [strings]
- persona: string (optional, max 4000 chars), freeform markdown describing the account's voice/engagement style; returned by `get_tweet`/`prepare_reply` and prepended to server-side LLM prompts. Starter presets in `presets/personas/`.
- competitor_profiles or competitor_profiles_override: [profile URLs] (required for rewrite-based posting)
- news_sites(_override): [URLs] (optional)
- research_paper_sites(_override): [URLs] (optional)
- llm_settings_override: { model_name_override, max_tokens, temperature } (service_preference is deprecated and ignored, single OpenAI-compatible client)
- action_config_override: ActionConfig subset to override defaults, including:
  - enable_competitor_reposts, max_posts_per_competitor_run, repost_only_tweets_with_media,
    min_likes_for_repost_candidate, min_retweets_for_repost_candidate
  - enable_keyword_replies, max_replies_per_keyword_run, reply_only_to_recent_tweets_hours, avoid_replying_to_own_tweets
  - enable_content_curation_posts, max_curated_posts_per_run
  - enable_liking_tweets, max_likes_per_run
  - enable_thread_analysis
  - Relevance filters: enable_relevance_filter_(competitor_reposts|likes|keyword_replies) and relevance_threshold_*
  - Decision logic: enable_engagement_decision, use_sentiment_in_decision,
    decision_quote_min, decision_retweet_min, decision_repost_min
  - LLM action settings: llm_settings_for_post / reply / thread_analysis (service_preference deprecated; model_name_override overrides the configured llm.model)
  - Keyword engagement: enable_keyword_retweets, max_retweets_per_keyword_run

Notes

- Unknown fields are generally ignored; keep to the provided keys for predictable behavior.
- `${VAR}` interpolation remains the mechanism for proxy strings only (e.g. `"http://user:${RESI_PASS}@host:port"` in `proxy_pools`); it reads the process environment and does not apply to any other config field. The LLM key uses the env-var override described under `llm` above.
- For pools with env vars, ensure your shell exports them before running (`export RESI_PASS=...`).
- Legacy Selenium cookies must match `cookie_domain_url`. Both async drivers import only secure X-domain authentication cookies and always use `https://x.com`; they reject ambiguous or expired imports.
- Community posting on the legacy Selenium backend: the app opens the “Choose audience” menu and selects by `community_id` (preferred) or visible `community_name`. It scrolls virtualized lists and uses JS-click fallbacks when needed.
  - If selection still fails, confirm the account is a member of the community and that it appears under “My Communities”.
  - UI can change; open an issue with a DOM snapshot if selectors need tuning.
