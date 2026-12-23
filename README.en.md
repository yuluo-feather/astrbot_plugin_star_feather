<p align="center">
  <img src="https://raw.githubusercontent.com/yuluo-feather/astrbot_plugin_star_feather/main/logo_small.png" width="110" height="110" align="middle"/> <font size="6"><b>Star Feather 🪶</b></font>
</p>

<p align="center">
  "The name is mine, and so is the reading. Hmph, not bad, right?" — Yuluo
</p>

<p align="center">
  <a href="https://github.com/yuluo-feather/astrbot_plugin_star_feather/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-AGPL%20v3-ffb3d9" alt="License: AGPL v3"/></a>
  <a href="https://astrbot.app"><img src="https://img.shields.io/badge/AstrBot-Plugin-ff9ecb" alt="AstrBot Plugin"/></a>
<img src="https://img.shields.io/badge/version-v0.13.0-f8a5c2" alt="v0.13.0"/>
</p>

<p align="center">🪶 ✨ 🌸 💫 🃏</p>

> [简体中文](https://github.com/yuluo-feather/astrbot_plugin_star_feather/blob/main/README.md) | [English](https://github.com/yuluo-feather/astrbot_plugin_star_feather/blob/main/README.en.md)

---

## 📖 Table of Contents

- 🌸 [Features](#-features)
- 🪶 [Pair it with Feather Memory](#-pair-it-with-feather-memory)
- 🃏 [Commands](#-commands)
- 🪶 [Spreads](#-spreads)
- ⚙️ [How It Works](#️-how-it-works)
- 🎛️ [Configuration](#️-configuration)
- 📦 [Installation](#-installation)
- 🤍 [Technical Details](docs/technical.en.md)
- 📜 [Changelog](#-changelog)
- 🌙 [Notes](#-notes)
- ⭐ [Support & Thanks](#-support--thanks)

---

🎀 An AstrBot tarot reading plugin, written by me. All 78 cards built in, card art from the 幻星集 set, AI deep interpretation with local meanings as fallback (when the image renders, only the card's keywords; when rendering fails or in text-only mode, the full per-card meanings), no external image resources needed. Ask the deck if you have a question.

## 🌸 Features

- 🔮 **All 78 cards, built in**: 22 Major Arcana and 56 Minor Arcana (Wands, Cups, Swords and Pentacles). Every card has a Chinese and an English name and a layered meaning: upright readings give keywords, what's unfolding and what to do about it; reversed readings give keywords, the state you're in, where the energy sticks and how to turn it around.
- 🃏 **Four spreads**: Feather Sign, Feather Hour Three, Feather Mirror and Lovers' Feather Cross. The classic names work just as well — Single Question, Time Flow, Three-Card Timeline, Three-Card Spread, Lovers' Cross.
- 🧠 **It picks the spread for you**: Star Feather reads the keywords in your question and draws on the spread that fits. One less decision to make.
- 🤖 **AI deep reading**: the draw goes to an LLM (pin a dedicated model with `ai.ai_provider`) and comes back as one paragraph per card plus a summary. If the call fails, the built-in meanings take over: when the image renders, only the card's keywords; when rendering fails or in text-only mode, the full per-card meanings. The reading never stalls halfway.
- 🗣️ **A spirit with a personality**: the reading is spoken by the deck's spirit in one of three voices — tsundere, gentle or mystic (`ai.persona`; `off` restores the neutral tone). Each voice comes with its own tone rules and a sample of its signature style, which also shapes the spirit's opening line (`ai.spirit_line` can turn it off). `random` locks one voice per reading. Tone only: content and structure stay as they are.
- 💬 **Ask in plain words**: "帮我算一卦" or "看看我今天的运势" is enough to start a reading (natural-language entry, on when `llm_tool_enabled` is set). Nothing to memorise.
- 🗓️ **One fixed reading a day**: `/今日牌运` (aliases `/运势`, `/每日一签`) and requests carrying fortune words (运势 / 运气 / 牌运 …) return the same card and the same reading for the same person, until midnight resets it. Asking again won't reroll it. `/单抽` is separate: every call draws a fresh Feather Sign with a freshly generated reading, no cache.
- 🎴 **Card art**: all 78 faces and the card back ship inside `assets/` (WebP; a same-name .png takes precedence when present). A white border keeps the look consistent, and a reversed card rotates only the artwork — the frame and the info bar stay upright. Cards that look good are half the reading.
- 🛡️ **Two layers of fallback**: if the AI fails, the built-in meanings take over (when the image renders, only the card's keywords; when rendering fails or in text-only mode, the full per-card meanings); if rendering fails, plain text does. Whichever part misbehaves, I won't let you go home empty-handed.

## 🪶 Pair it with Feather Memory

> The remembering is handled by my companion, Feather Memory: the things you mention in passing, it keeps for you.

[Feather Memory](https://github.com/yuluo-feather/astrbot_plugin_feather_memory) is my lightweight memory extension for Star Feather. It is a separate, optional plugin: the readings work fine without it. It remembers your preferences and recurring topics (never raw messages), keeps group memory isolated per group, and adds a daily-fortune tag that expires at midnight; keep the `memory.*` defaults on and use `/羽忆 关闭` to opt out at any time. Feather Memory 0.2+ requires AstrBot 4.30.4+ and Star Feather 0.12+; install Star Feather first, then Feather Memory.

> If it works well for you, a ⭐ on the [Feather Memory repo](https://github.com/yuluo-feather/astrbot_plugin_feather_memory) is appreciated.

## 🃏 Commands

| Feature | Command | Description |
|---------|---------|-------------|
| 🎴 Reading | `/占卜 [question]` | Reads the question, picks the spread, draws the cards and sends the art. Fortune words (运势 / 运气 …) route to the fixed daily reading instead — except event-attribution asks such as "is it because my luck is bad?", which get a free draw. |
| 🃏 Quick draw | `/单抽 [question]` | Draws one Feather Sign card, **fresh every time** — not fixed per day, and the reading is generated live with no cache. |
| 🗓️ Daily fortune | `/今日牌运 [topic]` | Today's fixed card and reading, reset at midnight; asking again the same day changes nothing. Aliases: `/运势`, `/每日一签`. Renders the poster card (art, date, the spirit's line, sign-off). |
| ❓ Help | `/占卜 帮助` / `/单抽 帮助` / `/今日牌运 帮助` | Show usage (`help` works too). |

> 💡 **How to trigger it**: in private chat, `占卜 问题` is enough (`/占卜 问题` works as well). In a group, @ the bot. Set a wake word under WebUI → Settings → Wake Words and `wake-word 占卜 问题` will do it. In a group, bare text with neither a wake word nor an @ stays quiet — the framework owns the gate; reading the cards is my job.

### 🧩 Multiple bots

Group messages reach every bot in the group, and each bot decides for itself whether to answer. If you run more than one (several accounts or instances), plan for it:

- **One divination bot per group**: leave Star Feather off the others, or turn off `tool.llm_tool_enabled` (the natural-language entry) on them — otherwise a single "占卜" can get several answers at once.
- **Give each bot its own wake word**: bot A on 「羽毛」, bot B on 「星羽」 — never share one.
- **In groups, @ is the safest trigger**: only the bot you @ answers.
- **Don't register "占卜" itself as a wake word**: the framework strips the wake word first, so what's left no longer matches the command — and several bots may each fall back to the natural-language entry.

Private chat is safe either way: it's point-to-point, so only the bot you're talking to sees the message.

### Example

```
/占卜 How will my relationship develop?
```

What happens: the keyword match picks Lovers' Feather Cross → shuffle hint → four cards with their meanings → AI deep reading.

![Star Feather Tarot in action](https://raw.githubusercontent.com/yuluo-feather/astrbot_plugin_star_feather/main/docs/preview_divine.png)

## 🪶 Spreads

| Spread | Cards | Positions | Trigger |
|--------|-------|-----------|---------|
| Feather Sign | 1 | Your present | Use `/单抽`; or specify explicitly with `/占卜` (羽签 / Single Question) |
| Feather Hour Three | 3 | Past / Present / Future | Default; or keywords like "past / future / timeline / time flow / three-card timeline" |
| Feather Mirror | 3 | Situation / Obstacle / Advice | Keywords like "career / work / interview / study / exam / promotion / three-card spread" |
| Lovers' Feather Cross | 4 | You / Them / Relationship now / Outcome | Keywords like "love / relationship / breakup / reunion / lovers' cross", or "he / she / us / does he love me" |

> 💫 Classic names (Single Question / Time Flow / Three-Card Timeline / Three-Card Spread / Lovers' Cross) are all still recognized — call them whatever you're used to.

## ⚙️ How It Works

Here is what happens between your question and the finished reading. Know the path and troubleshooting gets easy.
> Module names in brackets point to where each step lives (see [Technical Details](docs/technical.en.md)) — this section is the flow, those are the files.

```
User request (any one of three entry points)【main.py orchestration】
   │
   ├─ Command entry: 占卜 [question] or /占卜 [question]
   │     └─ The framework owns the gate (wake word / @ the bot / private chat); the command filter must match first
   │
   └─ Natural-language entry: ask in chat, e.g. "帮我算一卦" (llm_tool, switchable)
         └─ The tool description only fires on an explicit request, so complaints and small talk don't trigger it
   │
   ▼
② Rate-limit gate (one gate, three entries)【services/gating.py · core/limiter.py】
   ├─ Command: per-session throttle (cmd_rate_limit, stops double-taps)
   ├─ Natural language: per-session throttle (llm_tool_cooldown, stops spam)
   └─ Daily quota: per-user counter (daily_count, resets at midnight) → over the limit gets "come back tomorrow"
   │
   ▼
③ Draw routing (ReadingService.prepare)【core/intent.py decides · core/spreads.py holds the spreads · services/daily.py handles the fixed daily draw】
   ├─ Fortune words (运势 / 运气 / 牌运) or /今日牌运 → today's fixed reading
   │     (one person, one day = the same card and the same reading, reset at midnight,
   │      no rerolls. Event-attribution asks — "I pinched my finger, is it because my
   │      luck is bad?" — are not fortune queries and go to a free draw. Time words go
   │      by a positive whitelist: generic ask-forms like "how have I been lately" and
   │      signature phrases like "daily tarot / one card today" stay daily, while
   │      "I keep losing sleep lately" or "is there a meeting this afternoon" do not.)
   └─ Everything else (love, career, event attribution, appointments) → free draw; the
      tool entry may fill the spread from the model's `formation` argument when rules
      have no signal, while command entries always stay on the rules
         ├─ Explicit spread name (/占卜 圣三角 考研如何) > keyword match > content inference
         │     (timeline words plus relationship semantics — "our future", "will she love me" —
         │      pick the relationship spread; pure timeline questions like "my future" don't)
         └─ No match → Feather Hour Three
   │
   ▼
④ Run the reading (ReadingService.run)【core/draw.py draws · services/render.py renders · ai/chain.py + ai/parse.py + ai/hardening.py read】
   ├─ Shuffle hint: a random "✨ 洗牌中……" before multi-card spreads (shuffle_lines can turn it off)
   ├─ The spirit's line (toggle with `ai.spirit_line`): every spread opens with one, generated by the AI in the persona's voice and fitted to this
   │  reading's cards and topic — fixed for the same person, day and card set, renewed the next day. When the AI is
   │  unavailable it falls back to the day's line from the pool. It arrives bare (no "spirit's words:" label, no
   │  quotes). It also runs under a 20-second stage cap (candidate lookup and every attempt share one stage
   │  deadline, so it accumulates rather than doubling per candidate)
   └─ Generate the reading:
   │     ├─ Fixed daily → the day's cached reading (stays put all day)
   │     └─ Free random → the AI reads it live
   │           ├─ Provider chain: pinned model → session model → global default (every loaded provider is only appended when `ai.all_providers_fallback` is on; a per-request timeout, `ai_timeout`, 30s by default; set it to 0 to leave that stage uncapped; per-provider concurrency `ai.max_concurrency`, 2 by default)
   │           ├─ The question is cleaned first: clipped to 200 characters (head and tail kept) + injection phrases stripped (hardening)
   │           ├─ Shares one AI budget with the spirit's line (ai_budget_seconds, 120s by default); the deadline is never reset between stages
   │           └─ All providers failed → built-in meanings (when the image renders, only the card's keywords; when rendering fails or in text-only mode, the full per-card meanings; + a 60s cooldown, so nothing waits in vain)
   ├─ Render the card art (deliberately *after* both AI stages, just before sending): the 幻星集 card art, upright or
   │  reversed (thread pool; one 600s fuse recycles every temp image, and startup recycles stale instance dirs).
   │  A collage background is built from one card picked at random out of *this* reading — cover-fill plus a
   │  deep-navy overlay — and the daily reading get their own poster card (art, date, the day's line from
   │  the pool, sign-off; `output.daily_card` switches it off, and a failure falls back to a plain card image)
   └─ Verify the image before sending (Renderer.ensure_image): if it vanished, re-render once; if that fails too, send
         without an image — the reading still goes out
   │
   ▼
⑤ Send it (Presenter.present)【adapters/deliver.py orchestrates the send · core/settings.py decides what takes effect】
   ├─ Order: card art → the spirit's line → the reading paragraphs → disclaimer (a separate message; its own last node in a merged forward)
   ├─ Split by structure: one paragraph per card plus a summary (the prompt asks for 80–140 characters each;
   │  overlong ones get cut down to `segment_size`)
   ├─ send_mode decides the shape: forward merged message (default) / plain single chain / text_only
   └─ The disclaimer is sent as its own message after the reading (empty means nothing is sent)
   │
   ▼
⑥ Wrap up【ai/prompts.py holds the copy · Presenter sends it directly】
   ├─ Command entry: a closing line goes out on its own after the result (one of the seven in RESULT_EPILOGUE)
   └─ Natural-language entry: the result goes out through event.send, then a closing hint is yielded to the model →
        the model repeats one random line from the same pool, e.g. "✨ 牌灵已把答案交到你手上了，祝好运～"
```

**All three entries share steps ②~⑤**, so draw rules, rate limits, delivery and fallbacks behave the same however the reading started. The differences are the trigger itself and where the closing line comes from: the command entry gets a fixed line sent by the plugin, the natural-language entry has the model repeat one. Same copy pool either way.

## 🎛️ Configuration

I grouped the options by purpose — configure them in the AstrBot plugin management UI:

### [AI Interpretation] Model calls, timeout & fallback

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `ai.enable_ai` | bool | `true` | Enable AI deep interpretation. When off, only built-in meanings are used (when the image renders, only the card's keywords; when rendering fails or in text-only mode, the full per-card meanings; the spirit line also falls back to the pool). |
| `ai.ai_provider` | string | `(empty)` | Provider used for AI interpretation (dropdown). Empty = current session model; when set, the reading prefers this model (falls back to others if unavailable) without affecting the chat model. |
| `ai.spirit_line` | bool | `true` | Spirit-line toggle. When on, every reading opens with one line from the spirit (AI-generated in the chosen persona, falling back to the day's pool line when AI is unavailable); turn it off to skip the line entirely (the sign-off on the `/今日牌运` poster is hidden too) — one less AI call and one less lead-in message. |
| `ai.ai_timeout` | int | `30` | Per-request timeout for AI calls — the spirit line and the deep reading (seconds). On timeout the plugin tries the next available provider; if all fail it falls back to built-in meanings (when the image renders, only the card's keywords; when rendering fails or in text-only mode, the full per-card meanings). Set to `0` to leave a single request uncapped (the total AI budget and the spirit-line stage cap still apply); any other value is floored at 5 seconds. |
| `ai.ai_fail_cooldown` | int | `60` | Cooldown after an AI provider failure (seconds), **per provider**: a dead model only cools itself down, others keep serving; set 0 to disable. |
| `ai.persona` | select | `random` | Spirit persona for AI readings: `off`-neutral (same as before) / `tsundere`-tsundere / `gentle`-gentle / `mystic`-mystic / `random`-one persona fixed per reading (never changes mid-reading; next reading may differ). Tone only — reading content and output structure unchanged. |
| `ai.question_max_len` | int | `200` | Length cap (chars) for the question sent to AI. Over-long questions are head+tail-clipped (opening context and closing intent kept); set 0 to disable clipping. |
| `ai.ai_budget_seconds` | int | `120` | Total AI budget for one reading (seconds): every AI call in that reading — the spirit's line plus the deep reading, including candidate retries and provider fallbacks — shares one deadline. When it runs out the plugin falls back to built-in meanings (same presentation rule) and stops issuing requests. The spirit's line is further capped at 20 seconds (candidate lookup and every attempt share one stage deadline, so it accumulates instead of doubling per candidate). Set 0 to disable the total budget — that removes the ceiling on AI wait time (a warning is logged), but the spirit stage cap still applies. It bounds the AI stage only, not the whole message. |
| `ai.parallel_stages` | bool | `true` | Whether the spirit's line and the deep reading are requested concurrently. On, total time is that of the slower stage; off, the spirit's line is produced first and the reading follows. Turn it off for single-slot local models or strict per-provider rate limits, where two simultaneous requests would queue or get throttled. |
| `ai.max_concurrency` | int | `2` | Maximum concurrent requests to the same provider. Default 2 lets the spirit line and the reading run in parallel without queueing on single-slot local models or strict rate limits; 0 means unlimited, negative values fall back to the default. |
| `ai.all_providers_fallback` | bool | `false` | After the pinned model → session model → global default chain, whether to try every loaded provider as well. Off by default to avoid requests and cost on unexpected models. |
| `ai.structure_check` | select | `loose` | Strength of the reading structure check: `loose`-default, only requires the 【第N张·位置】 sections with count ≥ number of cards; `strict`-numbers 1..N each exactly once, 【总结】 0 or 1 time, position names non-empty; non-conforming candidates are dropped and the next model is tried. |

### [Natural Language Entry] Conversation trigger & throttle

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `tool.llm_tool_enabled` | bool | `true` | Enable the natural-language entry: users can trigger a reading by asking for one in conversation (the tool description only fires on explicit requests, not casual complaints); turn off to keep only `/占卜` / `/单抽` / `/今日牌运` commands. |
| `tool.llm_tool_cooldown` | int | `60` | Throttle between natural-language triggers (seconds per session) to avoid repeated readings; set 0 to disable. |
| `tool.cmd_rate_limit` | int | `10` | Per-session throttle for the `/占卜`, `/单抽` and `/今日牌运` commands (seconds) to stop spam-clicking; set 0 to disable. |

### [Rate limits] Reading frequency control

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `limit.daily_count` | int | `0` | Per-user daily cap on readings across all entries (`/占卜`, `/单抽`, `/今日牌运`, natural language); resets at midnight; set 0 for unlimited. |

### [Output & Splitting] How results are delivered

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `output.send_mode` | string | `forward` | How results are sent (dropdown): `plain` = card image + segmented text packed into one message chain; `forward` = card art + reading packed into one merged forward message (verified on `aiocqhttp` / `satori`; other adapters, including WebChat, fall back to `plain` automatically so the result is never lost); `text_only` = plain text only, no card image — lightest. Legacy `forward_result` / `show_image` configs migrate automatically. |
| `output.segment_size` | int | `300` | Fallback chunk size for unstructured interpretation text (min 50). Structured segments are not affected. |
| `output.daily_fixed` | bool | `true` | Fixed daily reading. When on, `/今日牌运` and fortune-word requests return the same card all day per user (refreshed at midnight); turn off for free random draws (`/单抽` is unaffected — it always draws fresh). |
| `output.daily_card` | bool | `true` | Daily fortune poster card. When on, `/今日牌运` renders a vertical poster (card art + date + the spirit's words + sign-off); turn off to fall back to the normal card image while the spirit's words still follow the reading. |
| `output.shuffle_lines` | bool | `true` | Show shuffle hint messages. Fires only for multi-card spreads (single-card draws like 羽签 stay quiet); disable to skip the extra "shuffling…" line. |
| `output.disclaimer` | string | `✨ 占卜仅供娱乐参考，选择权永远在你手里。` | Disclaimer sent as a separate message after every reading; empty string sends nothing. |

### [Feather Memory] Memory bridge (on by default)

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `memory.transport` | string | `auto` | Transport: `auto` prefers the plugin service and falls back to the legacy file contract for private readings only when no service is detected (a failed context call omits context; a failed publish call drops that event); `service` only uses the plugin service (no memory when unavailable); `file` forces the legacy file contract (private personal memory only). Group memory and the daily-fortune tag are service-only. |
| `memory.feed_enabled` | bool | `true` | Publish reading events to Feather Memory after a delivered spread/single/daily reading; private and group chats both participate (groups are gated by `group_enabled`), and group/daily events are service-only. For private chats, an unauthorized user gets one notice first and is enrolled from the next reading when Feather Memory advertises default enrollment. |
| `memory.context_enabled` | bool | `true` | Read Feather Memory context and inject it as reference material: private readings receive personal context, group readings only receive that group's context (personal memory never enters groups); without usable context the prompt is unchanged. |
| `memory.group_enabled` | bool | `true` | Group memory master switch. When on, group readings are recorded and injected under a group scope (`platform_id + group_id`) and group memory stays inside its group; when off, groups neither publish nor inject. |
| `memory.daily_tag_enabled` | bool | `true` | Daily-fortune memory tag, recorded only for users already enrolled in memory. A delivered daily reading publishes a `kind=daily` event; Feather Memory records a "今日牌运" tag that expires at the next local 00:00 in Star Feather's "today" timezone. Same-day tag only: it never enters long-term topics or explicit memories and never stores the raw question; the daily reading never triggers the enrollment notice. Not available on the legacy file fallback or older hosts. |
| `memory.share_topic_text` | bool | `false` | Reserved: only a fixed topic enum is stored, never the raw question; this key currently does not change event contents. |

## 📦 Installation

> ⚠️ **Runtime requirement**: this plugin requires **Python 3.12+** (matching AstrBot's own minimum) and **AstrBot 4.16+ (<5)**. Environments below these versions cannot load it. The "Star Feather · Lunar Grimoire" view in the WebUI requires **AstrBot 4.24.2+**; on older versions only the chat commands are available and the view is not listed in the panel.

### 🌷 Option 1: From AstrBot Plugin Market (Recommended)

1. Open the AstrBot dashboard → "Plugin Market / Install Plugin"
2. Search for "Star Feather Tarot" and click "Install"
3. Wait for download and automatic dependency install
4. Find "Star Feather Tarot" in "AstrBot Plugins" and click "Reload Plugin"

### 🌷 Option 2: From GitHub Repository URL

1. Open the AstrBot dashboard → "Plugin Market / Install Plugin"
2. Select "Install from GitHub repository URL" and enter:

   `https://github.com/yuluo-feather/astrbot_plugin_star_feather`

3. Click install and wait for download and dependencies
4. Find "Star Feather Tarot" in "AstrBot Plugins" and click "Reload Plugin"

### 🌷 Option 3: Manual Installation

1. Clone or download into AstrBot's `data/plugins/` directory, keeping the folder name `astrbot_plugin_star_feather`:

   ```bash
   cd AstrBot/data/plugins
   git clone https://github.com/yuluo-feather/astrbot_plugin_star_feather.git
   ```

2. Restart AstrBot, the plugin loads automatically
3. Send `/占卜 your question` in chat to begin

**Dependency**: card rendering needs [Pillow](https://pypi.org/project/pillow/) (usually bundled with AstrBot; otherwise `pip install -r requirements.txt`). Glyph-coverage fallback verification needs [fonttools](https://pypi.org/project/fonttools/), also listed in `requirements.txt`; timezone resolution needs [tzdata](https://pypi.org/project/tzdata/) (Windows and slim containers ship no system tz database, and without it `ZoneInfo` cannot even parse UTC — the framework's `timezone` setting then silently does nothing), also in `requirements.txt` — those three, and nothing more.

> The Pillow security floor is `>=13.0.0`: 12.3.0 is covered by several security advisories (including critical decoding issues), and 13.0.0 is the first patched release; 10.x / 11.x still carry known CVEs.

## 📜 Changelog

#### v0.13.0

- Added: the WebUI is redesigned as "Star Feather · Lunar Grimoire" — a deep-space lunar theme, an opening book-flip intro, page entrance motion, and the restored 12.5-second nebula and water hue cycle
- Added: a deck stage in Draw Ritual with shuffling, dealing and revealed phases, plus staggered 3D flips for result cards
- Added: the Card Library now reads from the card knowledge layer — theme, upright/reversed core, reading facets, imagery and arcana context, with name/theme/keyword search, suit filters with counts and upright/reversed switching
- Changed: Spread Patterns now uses a spread selector with a dedicated star map and position guide
- Fixed: more reliable WebUI focus and intro keyboard handling — tab switches hand over focus and make hidden panels inert, and Esc closes the intro early

#### v0.12.0

- Added: Feather Memory plugin-service integration — on AstrBot 4.30.4+ with Feather Memory installed, Star Feather submits readings and reads context through the `feather-memory` service; when no Feather Memory service is detected or on older hosts, private spread/single readings fall back to the legacy file contract, a failed context call omits context and a failed publish call drops that event
- Added: memory on by default and a new `memory.transport` (`auto` / `service` / `file`); group memory stays isolated per group, and for users already enrolled in memory the daily reading writes a same-day tag that expires at midnight
- Added: layered card knowledge for AI readings — all 78 cards gained curated core propositions, with spread positions split into base meaning and spread context
- Fixed: bad numeric config no longer silently disables protections; very long daily questions no longer bloat the cache; dashboard card images no longer block message handling
- Docs: technical details moved to `docs/technical.md` / `docs/technical.en.md`, and the README now includes a Feather Memory recommendation

#### v0.11.1

- Fixed a few known bugs.

#### v0.11.0

- Added: Feather Memory default enrollment — an eligible private reading starts remembering preferences after the one-time notice; disabling or clearing memory keeps old context from being read back
- Added: the observer now supports deep-linked tabs, keyboard switching and screen-reader semantics, with dialog focus and scroll behavior covered
- Added: observer sections can retry in place after failures, and a failed host connection starts with empty data and recovers automatically
- Changed: the tool entry's fixed closing line and the model's follow-up are now two separate messages
- Changed: unified observer visuals, suit filtering in the card gallery, and entrance motion for pages, dialogs and preview
- Fixed: better long-running stability; damaged rate-limit counters are treated as no record; far meteors no longer respawn after stop
- Fixed: observer personas now show in Chinese, dark native controls and scrollbars are styled, and several list/preview interactions were corrected

#### v0.10.1

- Added: the observer view (WebUI) — today's readings, topic interpretations, all 78 cards with their meanings, the four spreads, and a preview workbench (draw locally, request the AI reading only on click; no quota, no cache writes, no messages)
- Added: an observer backdrop with a mirrored live water surface, layered distant meteors, a drifting nebula, snow, stardust and golden embers
- Added: near meteors with a breathing flare, an independent group layer, and a local hue field that returns to cyan-teal once they leave it
- Changed: near meteors now fade point by point as they approach the horizon, so the trail still in the sky keeps its brightness
- Changed: the observer list follows registration order, and preview cards flip in 3D one after another; a new draw or a refresh invalidates responses still in flight
- Fixed: observer details match the daily boundary, rapid user switches no longer show stale detail, and the preview rejects duplicate cards and non-boolean upright flags
- Fixed: the daily index rotates correctly when full, and the list surfaces the most recently active users
- Fixed: readings generated before a prompt update, or with AI turned off, are no longer served; strict structure checking now covers cached readings
- Fixed: negative config values no longer silently disable protections; the overview reads with bounded concurrency and duplicate thumbnail requests for the same card are merged

#### v0.10.0

- Added: `ai.spirit_line` — turn it off to skip the spirit's opening line entirely (the `/今日牌运` poster drops its quote and sign-off too) without touching the deep reading
- Fixed: session cooldowns no longer release early — remaining time rounds up and the stored timestamp keeps sub-second precision, so a cooldown that is not truly over always reports at least one more second
- Fixed: the disclaimer is now its own message in all three send modes, AI-less fallbacks also follow `output.send_mode`, and an empty disclaimer sends nothing
- Fixed: failures in the natural-language entry's front steps (intent parsing, throttling, daily counter) no longer escape to the Agent Loop and instead send the usual failure note
- Refactored: the core is decoupled from the host — logging, events and the provider gateway now sit behind adapters, with no behaviour or config change

> Full per-version details for v0.9.5 and earlier live in [CHANGELOG.md](CHANGELOG.md) and the `changelogs/` directory — this page keeps only the six most recent releases.

---

## 🌙 Notes

- AI reading follows a **provider chain**: pinned model (`ai.ai_provider`) → current session provider → global default (`ai.all_providers_fallback` is off by default; turn it on to enumerate every loaded provider); if all fail or none is configured, built-in meanings are used automatically (when the image renders, only the card's keywords; when rendering fails or in text-only mode, the full per-card meanings) so the reading never stalls
- Readings are for entertainment only — take them with a grain of salt 🍀 The cards point at a direction; the walking is yours. Laying them out clearly is my part.

---

## ⭐ Support & Thanks

- Like it? A ⭐ on [GitHub](https://github.com/yuluo-feather/astrbot_plugin_star_feather) is all the motivation I need
- Found a bug or want a feature? [Issues](https://github.com/yuluo-feather/astrbot_plugin_star_feather/issues) and pull requests are always welcome — I read every one of them.
- **Thanks**: to 幻星集 for the card art, to Pixiv_ むっくー（成長中） for the starry-sky backdrop, to the AstrBot framework, and to everyone who filed an issue or left a star. The spirit remembers you.
