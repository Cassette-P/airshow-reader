---
name: Podcast Bilingual Reader
description: Uncoated Warm Paper editorial reading canvas paired with translucent Liquid Glass controls for bilingual podcast study.
colors:
  aviation-navy: "#0A2540"
  aviation-steel: "#78B2DF"
  editorial-crimson: "#9B2226"
  muted-terracotta: "#DF7A74"
  archive-forest: "#2D6A4F"
  mint-sage: "#74C69D"
  warm-paper: "#FAF8F4"
  warm-paper-elevated: "#F3EFE6"
  warm-paper-subtle: "#F2EDE3"
  warm-paper-active: "#EFE9DC"
  obsidian-page: "#151412"
  obsidian-surface: "#1C1A17"
  obsidian-elevated: "#1E1C19"
  obsidian-subtle: "#24211D"
  obsidian-active: "#28241F"
  ink-primary: "#1C1B18"
  ink-prose-secondary: "#3E3A34"
  ink-secondary: "#4E4A44"
  ink-muted: "#6B655D"
  parchment-primary: "#E4E0D8"
  parchment-prose-secondary: "#C5BFB4"
  parchment-secondary: "#A7A196"
  parchment-muted: "#928C82"
  positive-light: "#16794B"
  positive-dark: "#4CC38A"
  negative-light: "#B91C1C"
  negative-dark: "#E56B6F"
typography:
  display:
    fontFamily: '"Newsreader", "Charter", "Georgia", "PingFang SC", "Noto Sans SC", "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif'
    fontSize: "2rem"
    fontWeight: 500
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  headline:
    fontFamily: '"Newsreader", "Charter", "Georgia", "PingFang SC", "Noto Sans SC", "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif'
    fontSize: "1.25rem"
    fontWeight: 500
    lineHeight: 1.35
    letterSpacing: "0em"
  title:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Noto Sans SC", "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif'
    fontSize: "1rem"
    fontWeight: 500
    lineHeight: 1.45
    letterSpacing: "0em"
  body:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Noto Sans SC", "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif'
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.76
    letterSpacing: "0em"
  body-en:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Noto Sans SC", "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif'
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.66
    letterSpacing: "0em"
  label:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Noto Sans SC", "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif'
    fontSize: "0.8125rem"
    fontWeight: 500
    lineHeight: 1.45
    letterSpacing: "0em"
  mono:
    fontFamily: '"SF Mono", "JetBrains Mono", "Fira Code", "Menlo", monospace'
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.4
    letterSpacing: "0em"
rounded:
  xs: "4px"
  sm: "6px"
  md: "8px"
  lg: "12px"
  xl: "16px"
  panel: "20px"
  pill: "999px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "20px"
  "6": "24px"
  "8": "32px"
  "10": "40px"
components:
  button-primary:
    backgroundColor: "{colors.aviation-navy}"
    textColor: "{colors.warm-paper}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
  button-play-pause:
    backgroundColor: "{colors.aviation-navy}"
    textColor: "{colors.warm-paper}"
    rounded: "{rounded.md}"
    width: "32px"
    height: "32px"
  button-chrome:
    backgroundColor: "{colors.warm-paper-subtle}"
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.md}"
    height: "32px"
    padding: "0 12px"
  chip-timestamp:
    backgroundColor: "{colors.warm-paper-subtle}"
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.xs}"
    padding: "2px 8px"
  chip-timestamp-active:
    backgroundColor: "{colors.aviation-navy}"
    textColor: "{colors.warm-paper}"
    rounded: "{rounded.xs}"
    padding: "2px 8px"
  chip-reference-link:
    backgroundColor: "{colors.warm-paper-subtle}"
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.xs}"
    padding: "2px 8px"
  card-highlight:
    backgroundColor: "{colors.warm-paper-elevated}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.lg}"
    padding: "20px"
  card-vocab:
    backgroundColor: "{colors.warm-paper-elevated}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.md}"
    padding: "16px"
  input-search:
    backgroundColor: "{colors.warm-paper-subtle}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.md}"
    height: "32px"
    padding: "0 28px"
---

# Design System: Podcast Bilingual Reader

## Overview

**Creative North Star: "The Acoustic Folio"**

Podcast Bilingual Reader pairs the calm legibility of uncoated warm editorial paper with floating translucent Liquid Glass instruments. Like an annotated audio folio resting on a sunlit desk—or beside a warm bedside lamp at night—long-form bilingual text holds a single, uninterrupted 760px reading column while navigation, playback, typography preferences, and episode archives hover above it as tactile, lightly frosted glass surfaces.

The interface balances editorial poise with gentle card layering and responsive control feedback. Warm paper surfaces step subtly in tone for takeaways, pull-quote highlights, and collapsible knowledge notes, while translucent chrome bars, slide-over drawers, and popovers carry soft ambient shadows and specular rim highlights that stay crisp without sealing off the underlying page or iOS Safari's progressive blur status bar.

Visual identity shifts cleanly by podcast show—Aviation Navy/Steel for *The Air Show*, Editorial Crimson/Terracotta for *Sinica Podcast*, and Archive Forest/Mint Sage for *This American Life*—without cross-show color bleed or loud third-party badges. Confirmed visual guardrails strictly exclude pure white glare in dark mode, high-saturation rainbow platform pills on external links, legacy serif fallbacks (`Songti SC` / `SimSun`) that fracture CJK typography, and opaque header/footer hosts that paint solid bars behind mobile status bars.

**Key Characteristics:**
- Uncoated Warm Paper (light) and Warm Obsidian (dark) dual-mode reading surfaces tuned for long-session comfort.
- Translucent Liquid Glass floating chrome (header, mobile split islands, audio player, archive drawer, `Aa` typography popover) with specular inset rim highlights.
- Hybrid editorial typography pairing `Newsreader` Latin serifs with clean sans-serif Chinese prose and tabular monospace timecodes.
- Tactile, gently elevated cards and controls with soft shadow depth, subtle press feedback, and zero heavy chrome clutter.
- Dynamic per-show brand accenting and subdued stamp-ink speaker dots that keep multi-speaker transcripts immediately scannable.

## Colors

A warm paper-and-obsidian neutral foundation anchored by three restrained, show-switched editorial ink accents and subdued speaker stamp dots.

### Primary
- **Aviation Navy** (`aviation-navy`, Light) / **Aviation Steel** (`aviation-steel`, Dark): Default dynamic show accent (`--accent-primary`) for *The Air Show* and fallback brand state. Used on the brand monogram, primary play/pause and retry buttons, active timestamp pills, standfirst left rules, live acoustic ruler progress/playhead, active transcript borders, and focus rings. Dynamic tint (`10%` light / `15%` dark alpha) and subtle (`5%` light / `7%` dark alpha) fills are derived at runtime per show.

### Secondary
- **Editorial Crimson** (`editorial-crimson`, Light) / **Muted Terracotta** (`muted-terracotta`, Dark): Active show accent when viewing *Sinica Podcast*. Replaces the primary accent across brand favicon, playhead, active states, search marks, and link pill hover states while preserving dark-mode de-fluoresced saturation.

### Tertiary
- **Archive Forest** (`archive-forest`, Light) / **Mint Sage** (`mint-sage`, Dark): Active show accent when viewing *This American Life*. Paired with Ira Glass's matching speaker dot ink for cohesive narrative-journalism identity.

### Neutral
- **Uncoated Warm Paper** (`warm-paper`, Light) / **Warm Obsidian** (`obsidian-page`, Dark): Root page canvas (`--bg-page`), chosen over stark `#FFFFFF` or `#000000` to eliminate halation during extended reading.
- **Warm Paper Elevated** (`warm-paper-elevated`, Light) / **Obsidian Elevated** (`obsidian-elevated`, Dark): Tonal surface for elevated reading containers—key takeaways, highlight cards, knowledge accordions, vocab/reference cards, empty states, and tooltips.
- **Warm Paper Subtle** (`warm-paper-subtle`, Light) / **Obsidian Subtle** (`obsidian-subtle`, Dark): Resting chip/pill fill (`timestamp-badge`, `ref-link-pill`) and hover surface for transcript rows and cards.
- **Warm Paper Active** (`warm-paper-active`, Light) / **Obsidian Active** (`obsidian-active`, Dark): Synchronized playback row highlight for the active transcript segment, active highlight card, and single-sentence loop target.
- **Obsidian Surface** (`obsidian-surface`, Dark): Solid fallback surface for drawers, open accordions, and browsers without `backdrop-filter`.
- **Editorial Ink Ramp (Light):** Primary Ink (`ink-primary`) for headlines and primary Chinese prose; Prose Secondary (`ink-prose-secondary`) for English transcript and card body copy; UI Secondary (`ink-secondary`) for controls and metadata; Muted Ink (`ink-muted`) for timestamps, counts, and placeholders.
- **Warm Parchment Ramp (Dark):** Primary Parchment (`parchment-primary`), Prose Secondary (`parchment-prose-secondary`), UI Secondary (`parchment-secondary`), and Muted Parchment (`parchment-muted`), calibrated for comfortable low-glare night reading.
- **Semantic & Stamp Accents:** Toned Positive (`positive-light` / `positive-dark`) exclusively for completed-episode progress badges; Toned Negative (`negative-light` / `negative-dark`) exclusively for load-error titles. Subdued Stamp Inks identify 5 regular hosts (`Jon #244268/#8CB0D6`, `Brian #235940/#86BE9C`, `Brett #853E1A/#DF9E7C`, `Kaiser #852226/#DF7A74`, `Ira #2D6A4F/#74C69D`) plus an 8-color deterministic hash palette for rotating guests rendered as 6px inline dots.

### Named Rules
**The Dynamic Single-Show Accent Rule.** Exactly one show accent is active on screen at a time, and `--accent-tint` / `--accent-subtle` are derived from it dynamically; never mix two shows' brand accents or introduce third-party brand-colored pills on reference links.

**The Anti-Glare Dark Paper Rule.** Never use pure `#FFFFFF` text or pure `#000000` canvas in dark mode; pair Warm Obsidian surfaces with Warm Parchment ink and de-fluoresced accents.

## Typography

**Display Font:** `Newsreader` (with `Charter`, `Georgia`, `PingFang SC`, `Noto Sans SC`, `HarmonyOS Sans SC`, `Microsoft YaHei`, `sans-serif` fallback)
**Body Font:** System Sans-Serif (`-apple-system`, `BlinkMacSystemFont`, `Segoe UI`, `Roboto`, `PingFang SC`, `Noto Sans SC`, `HarmonyOS Sans SC`, `Microsoft YaHei`, `sans-serif`)
**Label/Mono Font:** `SF Mono` (with `JetBrains Mono`, `Fira Code`, `Menlo`, `monospace` fallback)

**Character:** A bilingual editorial pairing that lets `Newsreader` carry Western magazine authority on mastheads, section headings, pull quotes, and English vocabulary headwords while neutral system sans-serif delivers crisp, fatigue-free Chinese/English reading streams and monospace tabular numerals lock every timecode into place.

### Hierarchy
- **Display** (`500` desktop / `600` compact, `2rem` desktop / `1.5rem` compact / `1.25rem` landscape phone, `1.2` line-height, `-0.02em` tracking): Episode masthead title (`h1.article-title`).
- **Headline** (`500` desktop / `600` compact, `1.25rem` / `1rem` on `<= 420px`, `1.35` line-height): Dual-ruled section headers and archive drawer title.
- **Title** (`500` desktop / `600` compact, scalable `1rem` desktop / `1.0625rem` mobile × `--read-scale`, `1.45` line-height): Highlight card titles, vocabulary headwords (in `Newsreader`), reference titles, and archive episode titles.
- **Body (Chinese Primary)** (`400` standard / `500` crisp & compact default, scalable `1rem` desktop / `1.0625rem` mobile × `--read-scale`, `1.76–1.78` line-height): Standfirst executive summary and Chinese transcript paragraphs within the `760px` column.
- **Body (English & Secondary Prose)** (`400` standard / `450` crisp & compact default, scalable `0.875rem` desktop / `0.96875rem` mobile × `--read-scale`, `1.66–1.68` line-height): English transcript lines (promoted to primary size and ink in English-only mode), key takeaways, highlight summaries, and editorial quotes.
- **Label & Compact Prose** (`400–500`, `0.8125rem` UI / scalable `0.90625rem` mobile prose, `1.45–1.62` line-height): Navigation tabs, drawer metadata, vocabulary/reference explanatory notes, and popover labels.
- **Mono / Timecode** (`400–500`, `0.75rem`, `1.4` line-height, `tabular-nums`): Acoustic ruler ticks, player current/total time, timestamps, episode counts, category badges, and keyboard keycaps.

### Named Rules
**The Decoupled Reading Scale Rule.** User `Aa` font-scale (`standard: 1`, `large: 1.1`, `xlarge: 1.22`) and font-weight (`standard` / `crisp`) preferences scale only reading prose (`--read-*`); navigation chrome, buttons, and player dimensions remain geometrically locked.

**The No-Songti Fallback Rule.** Never fall back to `Songti SC` or `SimSun` in `--font-editorial`; keep CJK headings on crisp gothic sans-serif (`PingFang SC` / `Noto Sans SC`) so English serif and Chinese characters sit in visual harmony.

**The Tabular Timecode Rule.** Every timestamp, duration, episode count, and progress percentage applies `font-variant-numeric: tabular-nums` (`.tnum`) to prevent horizontal jitter during playback.

## Layout

A single-column editorial reading canvas (`max-width: 760px`) centered inside a full-bleed warm surface, framed by a wide floating navigation header (`max-width: 1320px`, `52px` desktop / `42px` compact / `36px` landscape touch) and a floating bottom audio player (`max-width: 1020px` at `>= 1024px`, `760px` mid-width, full-bleed inset on mobile). All padding, gaps, and control heights follow a strict `4px` spatial grid (`4 / 8 / 12 / 16 / 20 / 24 / 32 / 40px`).

- **Desktop Wide (`>= 1261px`):** Full single-page magazine layout displaying all sections in vertical sequence (Masthead + Live Acoustic Ruler → Executive Summary & Key Takeaways → 2-column Audio Highlights Grid → Collapsible Knowledge Accordions → Continuous Bilingual Transcript). Single unified floating glass header bar with brand name, show tabs, centered archive trigger, bilingual segmented control, inline search input, `Aa` button, and theme toggle.
- **Mid-Width Desktop & Landscape Tablet (`961px–1260px`):** Brand text hides to protect right-edge controls; show tabs scroll horizontally with an edge overflow mask; between `961px` and `1180px`, the player episode title hides to keep the scrubber spacious.
- **Tablet & Compact Bridge (`769px–960px`):** Inline search collapses behind the icon trigger into a fixed floating search bar (`height: 44px`, `16px` input text to prevent iOS Safari zoom); player metadata hides; show tab counts hide.
- **Compact & Mobile 3-Tab Reader (`<= 768px`, plus landscape touch devices `max-height: 500px` and `pointer: coarse`):** The full-width header dissolves into split floating Liquid Glass pill islands (left: logo + fused show/episode catalog trigger; right: search + `Aa`; center tab island added at `560px–768px` and landscape touch). Content reorganizes into 3 swipeable panels (`导读 / 逐字稿 / 笔记`) without DOM destruction, redundant section headers hide, knowledge accordions flatten open automatically in the Notes tab, and the masthead ruler hides so the bottom player owns scrubbing.
- **Mobile Portrait (`<= 640px` and `min-height: 501px`):** Highlights and vocab grids collapse to 1 column; the bottom audio player shifts to a slim 2-row floating glass bar (`~58px` height: full-width scrubber on row 1, speed / transport / auto-scroll on row 2); the archive drawer transforms from a `420px` left slide-over panel into an `82dvh` draggable bottom sheet. Keyboard shortcut UI hides on coarse-pointer/no-hover devices.
- **PWA Standalone Safe Areas (`display-mode: standalone` & `html.is-pwa`):** Adds `--pwa-top-extra: 24px` to the transparent sticky header and all `scroll-margin-top` anchors so floating glass islands clear iOS's top progressive-blur status band; bottom player reserves `env(safe-area-inset-bottom)` outside the glass capsule.

## Elevation & Depth

A soft layered-card and optical-glass depth model: resting paper prose sits on the base warm canvas while structural content blocks (takeaways, pull-quote highlights, knowledge accordions, vocabulary and reference cards) step gently upward through tonal elevation (`--bg-surface-elevated`) and fine hairline borders, and interactive floating instruments (header bars, audio player, resume/loop banners, `Aa` popover, archive drawer, shortcuts modal) float above the canvas on frosted Liquid Glass planes with diffused ambient shadows and delicate specular top/bottom rim highlights. Controls respond to interaction with tactile state transitions—subtle background lifts, crisp rim highlights, and gentle press compression (`scale(0.97)` on playback transport buttons).

### Shadow Vocabulary
- **Liquid Glass Chrome (`--glass-shadow`):** Light `0 4px 20px rgba(28, 27, 24, 0.06), 0 0 0 0.5px rgba(28, 27, 24, 0.08), inset 0 1px 0 rgba(255, 255, 255, 0.85), inset 0 -1px 0 rgba(255, 255, 255, 0.35)` | Dark `0 6px 24px rgba(0, 0, 0, 0.32), inset 0 1px 0 rgba(255, 255, 255, 0.18), inset 0 -1px 0 rgba(255, 255, 255, 0.05)` — Used on floating header, mobile pill islands, floating player, and resume/loop banners.
- **Liquid Glass Drawer & Popover (`--glass-drawer-shadow`):** Light `0 18px 48px rgba(28, 27, 24, 0.14), 0 0 0 0.5px rgba(28, 27, 24, 0.08), inset 0 1px 0 rgba(255, 255, 255, 0.96), inset 0 -1px 0 rgba(255, 255, 255, 0.36)` | Dark `0 20px 54px rgba(0, 0, 0, 0.50), inset 0 1px 0 rgba(255, 255, 255, 0.24), inset 0 -1px 0 rgba(255, 255, 255, 0.06)` — Used on the slide-over Issue Archive drawer and `Aa` typography popover.
- **Specular Control Rim (`--chrome-pill-rim`):** Light `inset 0 1px 0 rgba(255, 255, 255, 0.75)` | Dark `inset 0 1px 0 rgba(255, 255, 255, 0.14)` — Applied to active segmented pills, active show tabs, and focused glass inputs for tactile glass clarity.
- **Soft Card & Tooltip Elevation (`--shadow-md`):** Light `0 4px 16px rgba(28, 27, 24, 0.06)` | Dark `0 4px 16px rgba(0, 0, 0, 0.4)` — Used on acoustic ruler tooltips and scrubber chapter tooltips.
- **Modal Popover Elevation:** `0 12px 32px rgba(28, 27, 24, 0.14)` — Used on the desktop keyboard shortcuts dialog.
- **Primary Play Tactile Drop:** `0 1px 2px rgba(0, 0, 0, 0.12)` — Subtle grounding under the solid-accent play/pause button.

### Named Rules
**The Host-Glass Separation Rule.** Sticky header and fixed player outer hosts remain `background: transparent; pointer-events: none;` with zero `backdrop-filter`, `transform`, or `will-change`; all glass blur, borders, and shadows live strictly on inner `::before` pseudo-elements so iOS Safari's translucent status bar stays unblocked.

**The PWA Opacity Boost Rule.** In standalone PWA mode (`display-mode: standalone` / `html.is-pwa`), floating header glass opacity increases (`0.34 → 0.62` light, `0.38 → 0.68` dark) to preserve label contrast over scrolling content without sacrificing translucency.

## Shapes

A nested concentric radius scale ensures inner interactive controls curve in mathematical proportion to their enclosing containers (`inner radius = outer radius - container padding`):

- **Micro (`4px`, `--radius-xs`):** Timestamps, category tags, reference link pills, keyboard keycaps, search clear buttons, and progress tags.
- **Inner Pill (`6px`, `--radius-sm`):** Active segmented-control items nested inside `8px` tracks with `2px` padding (`8 - 2 = 6`), and the brand SVG monogram.
- **Control (`8px`, `--radius-md`):** Standard chrome buttons, icon toggles, search inputs, segmented tracks, playback buttons, and inner vocab/reference cards (`16 - 8 = 8`).
- **Card (`12px`, `--radius-lg`):** Highlight cards, knowledge accordions, floating resume/loop banners, and archive list cards inside the `20px` drawer (`20 - 8 = 12`).
- **Floating Bar & Modal (`16px`, `--radius-xl`):** Desktop floating header bar, floating audio player bar, `Aa` popover, shortcuts modal, and empty-state card.
- **Drawer Panel (`20px`, `--radius-panel`):** Slide-over archive drawer (desktop) and rounded floating bottom sheet (mobile).
- **Full Capsule (`999px`):** Compact/mobile split glass islands, portrait 3-tab switcher, landscape phone player, and badge counts.
- **Editorial Zero-Radius Rules (`0px`):** Standfirst summary (left `3px` accent rule), takeaways band (top/bottom `1px` hairlines), section headers (dual-rule `2px` top / `1px` bottom), and de-carded transcript stream rows (`1px` bottom hairline + `2px` left active accent bar).

## Components

Precision-restrained editorial controls with soft layered warmth and crisp, tactile hover/active feedback.

### Buttons
- **Shape:** Standard chrome controls use `8px` radius (`--radius-md`) at `32px` height (header) or `28px` height (player extra buttons); compact mobile island icons switch to full capsules (`999px`) with expanded `::after` touch hit areas (`inset: -5px` to `-6px`).
- **Primary (Play/Pause & Retry):** Solid dynamic show accent (`--accent-primary`) with paper/obsidian contrast ink (`--accent-contrast`), subtle drop shadow (`0 1px 2px rgba(0, 0, 0, 0.12)`), `opacity: 0.90–0.92` on hover, and `transform: scale(0.97)` tactile press feedback on transport buttons.
- **Chrome Secondary / Ghost:** Translucent glass fill (`--chrome-pill-bg`) with `1px` hairline border (`--chrome-pill-border`), lifting to `--chrome-pill-hover` on hover and switching to `--accent-tint` fill + `--accent-primary` border/text + specular inset rim when toggled active (`Aa`, auto-scroll, shortcuts, mobile search).
- **Segmented Controls:** `32px` outer glass track (`8px` radius, `2px` padding) housing `26px` segments (`6px` radius); active segment elevates with `--chrome-pill-active`, `--chrome-pill-border`, and `--chrome-pill-rim`. Used for bilingual modes (`双语 / 中文 / 英文`), blind listening (`清晰 / 遮中文 / 全盲听`), and `Aa` popover controls.
- **Focus:** Global `2px solid var(--accent-primary)` outline with `2px` offset on `:focus-visible`.

### Chips
- **Timestamps (`.timestamp-badge`):** `4px` radius, `2px 8px` padding, monospace `12px` tabular numerals with `12px` play triangle; rests on `--bg-subtle` with `1px` border, highlights border/text to `--accent-primary` on hover, and fills solid `--accent-primary` when actively playing.
- **Reference Link Pills (`.ref-link-pill`):** Same quiet paper-and-border geometry as timestamps (`4px` radius, `2px 8px` padding, `12px` sans medium) plus an `11px` diagonal-up-right arrow SVG that nudges `translate(1px, -1px)` on hover while tinting with the active show accent. Never uses third-party brand fill colors.
- **Category & Progress Tags:** Monospace `12px` micro-badges (`4px` radius); category tags use `--accent-tint` / `--accent-primary`; archive progress tags use semantic `--color-positive` (completed) or `--accent-primary` (in-progress percentage).

### Cards / Containers
- **Highlight Cards (`.highlight-card`):** Soft elevated paper (`--bg-surface-elevated`), `12px` radius, `1px` hairline border, `20px` padding (`16px` mobile), `gap: 8px`. Active playback adds a `3px` left accent border and shifts background to `--bg-active-row`. Contains timestamp badge, title, Chinese summary, `Newsreader` left-bordered English pull quote, and mobile-only jump-to-transcript button.
- **Knowledge Accordions & Sub-Cards:** Native `<details>` containers (`12px` radius, `--bg-surface-elevated`) expanding to reveal `8px`-radius `.vocab-card` (2-column grid desktop / 1-column mobile) and `.ref-item` rows (`16px` padding). On compact/mobile `notes` tab, outer accordion chrome strips away completely to prevent card-inside-card nesting.
- **Standfirst & Takeaways:** Editorial non-card rhythm—transparent standfirst with `3px` left accent bar (`margin-bottom: 20px`) paired with a flat top/bottom hairlined takeaways strip (`--bg-surface-elevated`, `20px` padding).

### Inputs / Fields
- **Desktop Search Input:** `132px × 32px` glass pill (`8px` radius), `1px` `--chrome-pill-border`, left search icon, right `/` monospace keycap hint (auto-hides on focus or value), and `24×24` clear button. Focus shifts to `--chrome-pill-active` with `--border-active` and specular rim.
- **Compact Expanded Search Bar:** Fixed `44px` Liquid Glass bar (`12px` radius) positioned directly below the header; forces `16px` font size on touch/narrow viewports to prevent iOS Safari auto-zoom, with border shifting to `--accent-primary` on `:focus-within`.
- **Range Scrubber (`.scrub-slider`):** `4px` (`3px` mobile) hairline track with a `12px` circular accent thumb bordered by `2px solid var(--bg-surface)` that scales `1.12×` on hover, overlaid with interactive `4×8px` chapter markers and floating hover tooltips.

### Navigation
- **Desktop Floating Header:** Single `52px` Liquid Glass capsule (`16px` radius) divided into left (brand monogram + show tabs with mono counts), center (flex-growing episode archive trigger button showing current title and episode count), and right (bilingual segmented control, search, `Aa`, theme toggle).
- **Mobile Split Glass Islands:** Left `999px` capsule fuses logo and unified show/episode catalog trigger; right `999px` capsule houses search and `Aa`. Portrait shows an in-flow `999px` 3-tab bar (`导读 / 逐字稿 / 笔记`) with search-match count badges; `560px–768px` and landscape touch promote the 3-tab bar into a mathematically centered third header island (`1fr auto 1fr` grid).
- **Issue Archive Drawer:** `420px` frosted Liquid Glass left slide-over panel on desktop (`20px` radius, `320ms` `--ease-out` glide) and `82dvh` draggable bottom sheet with grabber handle on `<= 640px` mobile. Displays unified show switcher (compact mode) and concentric `12px` episode cards with hairline dividers, issue numbers, metadata, progress tags, and left `3px` active indicator bar.

### Live Acoustic Micro-Tick Ruler
Signature desktop masthead instrument directly below `h1.article-title`: a full-width click-to-seek hairline track flanked by 21 evenly distributed vertical micro-ticks (every 5th tick doubled in height), interactive `4×12px` show-accent chapter ticks with hover/focus tooltips, a live-scaling progress bar + `2×18px` vertical playhead, and a 5-point tabular monospace timecode scale (`0% / 25% / 50% / 75% / 100%`).

### De-Carded Bilingual Transcript Stream & Scratch-Off Blur
Continuous paper stream with zero card boxes or rounded corners—each segment separates via a `1px` subtle bottom hairline, highlights active playback with `--bg-active-row` and a `2px` left accent border, and pairs a quiet `6px` speaker ink dot + plain name + ghost mono timestamp + progressive-disclosure single-sentence loop button (`opacity: 0` at rest on desktop, revealed on hover/focus/active; subtle ghost button with expanded touch target on touch devices). Under blind-listening modes (`zh` / `both`), target text applies `filter: blur(5px)` (`2.5px` hover peek) and scratches off cleanly per paragraph on tap without interrupting audio.

## Do's and Don'ts

### Do:
- **Do** preserve the Liquid Glass host-separation architecture: keep `.app-header` and `.audio-player-bar` transparent with `pointer-events: none` and render `backdrop-filter`, borders, and shadows solely on inner `::before` pseudo-elements (plus solid `@supports not (backdrop-filter)` fallbacks).
- **Do** enforce the concentric radius math (`20px` panel → `12px` card, `16px` chrome → `8px` control, `8px` track → `6px` active segment) and strict `4px` spacing rhythm across all new components.
- **Do** derive show-specific accent tints (`--accent-tint`, `--accent-subtle`) dynamically from the active show's light/dark accent pair so Air Show, Sinica, and TAL never bleed colors across views.
- **Do** keep reading typography bound to `calc(var(--read-*) * var(--read-scale))` and `--zh-body-weight` / `--en-body-weight` so user `Aa` preferences work uniformly without breaking chrome layout.
- **Do** limit transitions to discrete GPU-friendly or color properties (`color`, `background-color`, `border-color`, `opacity`, `transform`) using `--dur-fast: 150ms`, `--dur-mid: 200ms`, `--dur-slow: 320ms` and `--ease-out: cubic-bezier(0.22, 1, 0.36, 1)`.
- **Do** style external reference link pills with the quiet paper-and-hairline token set and a subtle show-accent hover state.

### Don't:
- **Don't** apply `backdrop-filter`, `transform`, `will-change`, or opaque background fills to `.app-header` or `.audio-player-bar` hosts, or add `overflow: hidden` to `body` (which breaks iOS Safari's translucent status bar after rotation).
- **Don't** introduce pure `#FFFFFF` text or `#000000` backgrounds in dark mode, or saturated third-party platform colors (green Douban, yellow Goodreads, purple Apple Podcasts) on reference pills.
- **Don't** add `Songti SC`, `SimSun`, or decorative script fonts into `--font-editorial` or `--font-sans`.
- **Don't** wrap transcript paragraphs in bordered/shadowed cards or allow card-inside-card borders in the mobile Notes tab.
- **Don't** use `transition: all` or add `@import` inside CSS stylesheets (preserve zero-build sequential `<link>` loading).
- **Don't** let search or form inputs render below `16px` on touch/compact viewports, which triggers unwanted iOS Safari auto-zoom.
