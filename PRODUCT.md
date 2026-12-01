# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary user:** The site owner (a Chinese-speaking listener doing deep bilingual study and active listening on long-form English podcasts across business, geopolitics, and narrative journalism).
- **Secondary audience (occasional):** Readers receiving direct episode hash-bookmark links (`#<show_id>/<encoded_guid>`) shared by the owner. Because the site is personal-first rather than a public SaaS product, first-run onboarding and marketing copy stay minimal and non-intrusive.

## Product Purpose

Turn long-form English podcasts into an automated, publication-grade bilingual reading and active-listening workspace. An automated GitHub Actions + Gemini dual-channel backend ingests new RSS episodes and publishes structured JSON into `/docs`, while the static web app synchronizes original MP3 audio with Chinese executive summaries, key takeaways, timestamped audio highlights, collapsible knowledge cards (idiomatic expressions and verified multi-source external reference links), and term-aligned bilingual transcripts.

Success means the owner can seamlessly move between desktop deep study and iPhone/iPad PWA commuting sessions—skimming takeaways, jumping directly to any spoken moment, practicing with scratch-off blind listening and single-sentence loops, and picking up right where playback left off—without server maintenance or build-pipeline friction.

## Positioning

A zero-build, single-repo static bilingual podcast reader backed by a schema-validated AI ingestion pipeline (`validate_data.py --strict`) and deterministic anti-hallucination reference linking (`Wikipedia`, `豆瓣`, `Goodreads`, `Apple Podcasts`, official/article sources). Unlike general podcast apps (which lack bilingual transcripts, glossary-aligned translation, scratch-off blind listening, and curated reference verification) or cloud study platforms (which require accounts, subscriptions, and backend databases), every episode is versioned static JSON published straight to GitHub Pages with direct MP3 streaming and zero runtime backend.

## Operating Context

- **Desktop deep study:** Wide-screen browser reading the full single-page editorial layout (masthead acoustic ruler, executive summary, key takeaways, highlights grid, collapsible knowledge accordions, continuous bilingual transcript) driven by keyboard shortcuts (`Space`, `←/→`, `Shift+←/→`, `R`, `L`, `B`, `/`, `Cmd/Ctrl+K`, `?`, `Esc`).
- **iPhone / iPad PWA commuting & active listening:** Installed standalone PWA (`display: standalone`, `viewport-fit=cover`) or mobile Safari using the 3-tab reader (`导读 / 逐字稿 / 笔记`) with horizontal swipe switching, Media Session lock-screen/headphone controls (10s skip, show-specific 512px artwork), breakpoint resume banners, and touch-friendly blind-listening / single-sentence loop tools.
- **Automated ingestion loop:** GitHub Actions polls enabled RSS feeds every 6 hours, runs Channel B (timestamped bilingual transcription) and Channel A (summary, highlights, vocab notes, references) plus deterministic link resolution, validates with `scripts/validate_data.py --strict`, and commits to `docs/data/`.

## Capabilities and Constraints

- **Confirmed core capabilities:**
  - Multi-show switching driven by `docs/data/shows.json`, supporting both `analytical` (industry/current-affairs) and `narrative` (act-guided feature journalism) styles.
  - Three-tier lazy data loading (`shows.json` → `<show_id>/index.json` → `episodes/<safe_guid>.json`) with in-memory caching and race-condition guards (`currentRequestSeq`, `currentLoadingShowId`).
  - Synchronized HTML5 audio engine with $O(\log N)$ binary-search transcript/highlight tracking, interactive masthead acoustic ruler, scrubber chapter markers, playback speed (`1.0x / 1.25x / 1.5x / 2.0x`), auto-scroll follow, and `localStorage` breakpoint resume (`airshow_reader_progress_v1`).
  - Active listening suite: bilingual display modes (`双语 / 中文 / 英文`), 3-tier scratch-off blur listening (`清晰 / 遮中文 / 全盲听`), single-sentence loop with status banner, in-episode keyword search with match highlighting, and `Aa` reader typography/appearance popover (font scale, weight, light/dark theme).
  - Issue archive slide-over drawer (desktop left panel / mobile draggable bottom sheet) with completion/progress tags and URL hash bookmarking.
- **Binding technical & architectural constraints:**
  - **Zero-build static site under `/docs`:** Native HTML (`docs/index.html`), 3 layered CSS files (`tokens.css`, `layout.css`, `components.css` — no `@import`), and 10 native ES Modules (`docs/js/`). No npm runtime, no bundler, no framework build step.
  - **Client-only persistence:** All user state (playback progress, theme, language mode, blur mode, typography scale/weight) lives exclusively in `localStorage`. No backend server, no database, and no user account system.
  - **Dual first-class device targets:** Desktop deep study and iPhone/iPad PWA mobile listening hold equal first-class priority; changes must preserve both workflows and iOS Safari/PWA safe-area behavior.
  - **Strict Schema v3.0 (+ v3.1 / v3.2 extensions) contract:** Frontend consumes locked `snake_case` fields validated by `scripts/validate_data.py --strict`; missing optional fields (`vocab_notes`, `references`, `links`) must degrade cleanly with zero console errors.
  - **PWA Service Worker (`docs/sw.js`):** `./data/**` and audio media requests must remain strictly Network-Only so newly ingested episodes appear immediately; static shell cache version (`CACHE_NAME`, currently `airshow-reader-v10`) must be bumped whenever shell HTML/CSS/JS changes.
- **Undecided product facts (do not assume):**
  - Formal multi-language UI internationalization (i18n) beyond the current Chinese UI + English/Chinese bilingual episode content is undecided.
  - Future backlog items noted in `ITERATION.md` (cross-episode global search across all `index.json`, sentence clipping/annotation export to Obsidian/Notion) are optional and unscheduled.

## Brand Commitments

- **Unified external display name:** **播客双语精读 / Podcast Bilingual Reader**.
- **Repository & PWA short name:** `AirShow Reader` / `AirShow` is reserved strictly for repository identity and compact PWA home-screen short naming (`manifest.json`, `apple-mobile-web-app-title`), not as the overarching multi-podcast brand title.
- **Signature brand assets:** "Acoustic Folio"（「声波书页」）vector mark (`docs/favicon.svg` + inline header SVG with dynamic show-accent favicon syncing) and per-show 512px covers (`docs/artwork-airshow-512.png`, `docs/artwork-sinica-512.png`, `docs/artwork-tal-512.png`).
- **Binding visual constraint (user-confirmed):** Maintain the Liquid Glass-inspired translucent design language at the current stage（「在现阶段维持类 Liquid Glass 的通透设计语言」).
- **Voice & tone:** Quiet, editorial, publication-grade Chinese labels with concise English section subtitles; strictly zero commercial/sponsor copy leakage into knowledge cards or references.

## Evidence on Hand

- **Live deployment:** `https://cassette-p.github.io/airshow-reader/` (GitHub Pages serving `/docs`).
- **Real catalog data (`docs/data/shows.json`, updated 2026-11-30):** 3 active shows totaling 36 real processed episodes:
  - *The Air Show* (`airshow`, 15 episodes)
  - *Sinica Podcast* (`sinica`, 10 episodes)
  - *This American Life* (`tal`, 11 episodes)
- **Real visual & PWA assets:** `docs/favicon.svg`, `docs/icons/icon-192.png`, `docs/icons/icon-512.png`, `docs/artwork-airshow-512.png`, `docs/artwork-sinica-512.png`, `docs/artwork-tal-512.png`.
- **Specifications & verification suites:** `SPEC.md`, `ITERATION.md`, `README.md`, `podcasts.json`, `glossaries/*.md`, `scripts/validate_data.py`, and `tests/`.
- **Explicit absences (never fabricate):** No user testimonials, public subscriber counts, analytics claims, pricing tiers, or third-party press quotes exist.

## Product Principles

1. **Reading and listening first, chrome second:** Controls should stay compact, unobtrusive, and immediately reachable while leaving maximum quiet canvas for bilingual prose and audio synchronization.
2. **Desktop depth and mobile PWA fluency are equal citizens:** Never sacrifice keyboard-driven study precision for mobile simplification, nor bolt desktop clutter onto narrow touch viewports.
3. **Zero-build permanence and strict schema fidelity:** Keep the frontend dependency-free under `/docs` and treat the v3.0/v3.1/v3.2 JSON contract as an unbreakable boundary with graceful empty-state fallbacks.
4. **Active comprehension over passive playback:** Prioritize mechanisms that turn listening into study—timestamped highlights, verified external references, scratch-off blind listening, and effortless single-sentence looping.
5. **Show identity without cross-show bleed:** Each podcast carries its own editorial scope, glossary, artwork, and accent identity while sharing one coherent reading instrument.

## Accessibility & Inclusion

- **Existing implemented baseline:** High-contrast light/dark text roles (`SPEC.md` targets >= 4.5:1 body contrast), global `:focus-visible` outlines, user-adjustable reading scale (`标准 / 偏大 / 大号`) and font weight (`标准 / 清晰`) via the `Aa` popover, full desktop keyboard navigation/shortcuts, and explicit ARIA labels on interactive controls and external reference pills.
- **Open decision:** Formal WCAG 2.1 AA compliance certification (including a dedicated `prefers-reduced-motion` strategy and universal 44px touch-target enforcement across compact controls) has not yet been locked as a mandatory product policy.
