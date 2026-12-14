"""TAL official transcript parser, cleaner, sentence-aware splitter, and translation batch builder.

Implements the Transcript-First Mode for This American Life:
1. Parse structured acts, speaker turns (<h4> + role inheritance), and paragraph `begin` timecodes
   from https://www.thisamericanlife.org/<ep_num>/transcript.
2. Strip uppercase stage/sound tags ([MUSIC PLAYING], [LAUGHTER], etc.) and filter commercial promo reads.
3. Split long paragraphs (>55 words) cleanly at sentence boundaries with initial word-proportional times
   (to be refined to exact word-level timestamps by local faster-whisper ASR).
4. Infer conservative First-Name -> Full-Name speaker hints from show notes & glossary.
5. Pack segments into lightweight pure-text translation batches (3-4 batches per 60m episode).
"""

from __future__ import annotations

import argparse
import bisect
import json
from pathlib import Path
import re
from typing import Any, Optional

from bs4 import BeautifulSoup
import requests

from pipeline.config import DEFAULT_HEADERS, log
from pipeline.storage import normalize_speaker

TAL_MAX_WORDS_PER_SEG = 55
TAL_HARD_SPLIT_WORDS = 70
TAL_MAX_WORDS_PER_SEC_FLOOR = 1.8

# Abbreviations whose trailing period must NOT trigger a sentence split
_ABBREV_RE = re.compile(
    r"(?:"
    r"\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|Mt|vs|etc|Inc|Ltd|Co|Corp|Gen|Sen|Rep|Gov|Rev|Sgt|Cpl|Pvt|Lt|Capt|Col|Maj|Adm|No|Vol|Fig|Dept|Est|Approx|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
    r"|\b[A-Z]"
    r"|(?:[A-Za-z]\.){1,3}[A-Za-z]"
    r")\.$"
)

# Uppercase stage / sound-effect bracket tags, e.g. [LAUGHTER], [MUSIC PLAYING], [ PSYCHO THEME MUSIC]
_UPPER_BRACKET_RE = re.compile(r"\[[A-Z0-9\s,'\-:/!?&.+;()]+\]")
_BLEEP_RE = re.compile(r"\[\s*(?:BLEEP|BEEP)\s*\]", re.IGNORECASE)
_MULTI_SPACE_RE = re.compile(r"\s+")

# Commercial sponsor / paid membership trial reads (strictly never matching editorial credits)
_TAL_PROMO_RE = re.compile(
    r"(?:thisamericanlife\.org/lifepartners|"
    r"this american life partners|"
    r"promo code|use code|"
    r"thanks to our sponsors?|"
    r"support for this american life comes from|"
    r"brought to you by|"
    r"squarespace|betterhelp|ziprecruiter|audible\.com|upgrade\.com|plusgrade|flytulsa)",
    re.IGNORECASE,
)

# Full-name extractor (Title Case 2-3 word sequences) for First-Name -> Full-Name hint inference
_FULL_NAME_RE = re.compile(r"\b([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z'\-]{1,24}){1,2})\b")
_NON_PERSON_FIRST_WORDS = {
    "Act", "Prologue", "Epilogue", "Part", "By", "The", "This", "That", "In", "On", "At",
    "For", "From", "With", "About", "After", "Before", "When", "Where", "How", "Why", "What",
    "American", "Public", "Radio", "National", "New", "North", "South", "East", "West",
    "United", "States", "High", "Middle", "Elementary", "University", "College", "City",
    "County", "State", "Department", "Federal", "Supreme", "White", "House", "Speaker",
    "Episode", "Show", "Notes", "Credits", "Staff", "Special", "Thanks", "Sunday", "Monday",
    "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "January", "February", "March",
    "April", "May", "June", "July", "August", "September", "October", "November", "December",
}
_GENERIC_SINGLE_SPEAKERS = {
    "guest", "man", "woman", "boy", "girl", "child", "kid", "narrator", "announcer",
    "host", "reporter", "interviewer", "subject", "voice", "speaker", "caller", "student",
    "teacher", "officer", "doctor", "nurse", "crowd", "audience", "singer", "translator",
    "someone", "person", "everyone", "all",
}


def parse_clock_sec(ts: str) -> float:
    """Parse 'HH:MM:SS.xx' or 'MM:SS.xx' clock string into float seconds."""
    parts = [p.strip() for p in str(ts or "").strip().split(":") if p.strip()]
    if not parts:
        return 0.0
    secs = 0.0
    for p in parts:
        secs = secs * 60.0 + float(p)
    return secs


def clean_tal_stage_directions(text: str) -> str:
    """Strip uppercase stage/sound tags ([LAUGHTER], [MUSIC PLAYING], ...) while preserving [bleep]."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    # Temporarily protect [BLEEP]/[BEEP] so profanity bleeps don't break sentence grammar
    sentinel = "__TAL_BLEEP_TOKEN__"
    cleaned = _BLEEP_RE.sub(sentinel, raw)
    cleaned = _UPPER_BRACKET_RE.sub(" ", cleaned)
    cleaned = cleaned.replace(sentinel, "[bleep]")
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    # Strip dangling leading/trailing punctuation left behind after removing a bracket tag
    cleaned = re.sub(r"^\s*[,;:]+\s*", "", cleaned).strip()
    # Must contain at least one alphanumeric character (and not just [bleep])
    alnum_check = cleaned.replace("[bleep]", "").strip()
    if not re.search(r"[A-Za-z0-9]", alnum_check):
        return ""
    return cleaned


def is_tal_promo_segment(text: str) -> bool:
    """Return True only for clear commercial sponsor / paid membership promo reads."""
    return bool(_TAL_PROMO_RE.search(text or ""))


def split_sentences(text: str) -> list[str]:
    """Split English spoken text into natural sentences while respecting abbreviations and quotes."""
    s = _MULTI_SPACE_RE.sub(" ", str(text or "")).strip()
    if not s:
        return []

    sentences: list[str] = []
    start = 0
    n = len(s)
    i = 0
    while i < n:
        ch = s[i]
        if ch in ".?!":
            # Consume consecutive terminal punctuation (e.g. '...', '?!') and closing quotes/parens
            j = i + 1
            while j < n and s[j] in ".?!":
                j += 1
            while j < n and s[j] in "\"'\u201d\u2019)]":
                j += 1

            # Check if followed by end-of-string or whitespace + plausible sentence start
            if j >= n:
                seg = s[start:j].strip()
                if seg:
                    sentences.append(seg)
                start = j
                break

            if s[j].isspace():
                candidate = s[start:j].strip()
                # Look at the raw token ending with the period (without trailing quote) for abbreviation check
                core_before_quote = s[start:i + 1].rstrip()
                is_abbrev = ch == "." and bool(_ABBREV_RE.search(core_before_quote))
                k = j
                while k < n and s[k].isspace():
                    k += 1
                next_starts_sentence = k < n and (s[k].isupper() or s[k] in "\"'\u201c\u2018([0-9")
                if not is_abbrev and next_starts_sentence and candidate:
                    sentences.append(candidate)
                    start = k
                    i = k
                    continue
        i += 1

    tail = s[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def _split_oversized_sentence(sent: str, max_words: int = TAL_MAX_WORDS_PER_SEG) -> list[str]:
    """Gently split a single run-on sentence (>70 words) near a midpoint clause boundary."""
    words = sent.split()
    if len(words) <= TAL_HARD_SPLIT_WORDS:
        return [sent]

    # Prefer splitting after a clause boundary (comma, semicolon, em-dash, --) close to midpoint
    mid = len(words) // 2
    best_idx: Optional[int] = None
    best_dist = 10**9
    for idx in range(max(8, mid - 18), min(len(words) - 8, mid + 19)):
        w = words[idx]
        if w.endswith((",", ";", ":", "--", "\u2014")) or w in ("--", "\u2014"):
            dist = abs(idx - mid)
            if dist < best_dist:
                best_dist = dist
                best_idx = idx + 1
    if best_idx is None:
        best_idx = mid

    left = " ".join(words[:best_idx]).strip()
    right = " ".join(words[best_idx:]).strip()
    out: list[str] = []
    for part in (left, right):
        if len(part.split()) > TAL_HARD_SPLIT_WORDS:
            out.extend(_split_oversized_sentence(part, max_words=max_words))
        elif part:
            out.append(part)
    return out


def split_long_paragraph(
    text: str,
    max_words: int = TAL_MAX_WORDS_PER_SEG,
    max_sentences: int = 3,
) -> list[str]:
    """Split a paragraph into crisp semantic blocks of 1-3 sentences and <= max_words."""
    cleaned = _MULTI_SPACE_RE.sub(" ", str(text or "")).strip()
    if not cleaned:
        return []
    if len(cleaned.split()) <= max_words:
        sents = split_sentences(cleaned)
        if len(sents) <= max_sentences + 1:
            return [cleaned]

    raw_sents = split_sentences(cleaned)
    sents: list[str] = []
    for s in raw_sents:
        sents.extend(_split_oversized_sentence(s, max_words=max_words))

    blocks: list[str] = []
    cur_sents: list[str] = []
    cur_words = 0

    for sent in sents:
        w_cnt = len(sent.split())
        if cur_sents and (cur_words + w_cnt > max_words or len(cur_sents) >= max_sentences):
            blocks.append(" ".join(cur_sents).strip())
            cur_sents = [sent]
            cur_words = w_cnt
        else:
            cur_sents.append(sent)
            cur_words += w_cnt

    if cur_sents:
        # Avoid leaving a tiny orphan tail (<= 5 words) if merging stays within hard limit
        tail_block = " ".join(cur_sents).strip()
        if blocks and cur_words <= 5 and len(blocks[-1].split()) + cur_words <= TAL_HARD_SPLIT_WORDS:
            blocks[-1] = f"{blocks[-1]} {tail_block}".strip()
        else:
            blocks.append(tail_block)

    return blocks


def _div_role(div_el) -> str:
    classes = [str(c).lower() for c in (div_el.get("class") or [])]
    for role in ("host", "interviewer", "subject"):
        if role in classes:
            return role
    return "other"


def _match_act_default_host(act_heading: str, act_index: int, parsed_acts: list[dict] | None) -> str:
    """Resolve fallback host/reporter name for an act when an early div.host omits <h4>."""
    heading_low = (act_heading or "").lower()
    if "prologue" in heading_low:
        return "Ira Glass"
    if parsed_acts:
        for act in parsed_acts:
            label = str(act.get("label") or "").lower()
            title = str(act.get("title") or "").lower()
            reps = act.get("reporters") or []
            if reps and ((label and label in heading_low) or (title and title in heading_low)):
                return normalize_speaker(reps[0])
        if 0 <= act_index < len(parsed_acts):
            reps = parsed_acts[act_index].get("reporters") or []
            if reps:
                return normalize_speaker(reps[0])
    return "Ira Glass"


def parse_tal_transcript_html(
    html_bytes: bytes,
    parsed_acts: list[dict] | None = None,
) -> list[dict[str, Any]]:
    """Parse official TAL transcript HTML into cleaned paragraph-level records.

    Each returned item contains:
        {"act": str, "role": str, "speaker": str, "begin_sec": float, "text": str}
    """
    soup = BeautifulSoup(html_bytes, "html.parser")
    act_els = soup.select("div.act")
    if not act_els:
        root = soup.select_one("article.node-transcript, .transcript-content, #transcript, main, article")
        act_els = [root] if root else []

    paragraphs: list[dict[str, Any]] = []
    for act_idx, act_el in enumerate(act_els):
        h3 = act_el.find("h3")
        act_heading = _MULTI_SPACE_RE.sub(" ", h3.get_text(" ", strip=True)).strip() if h3 else ""
        if "subscribe" in act_heading.lower():
            continue

        default_host = _match_act_default_host(act_heading, act_idx, parsed_acts)
        last_role_speaker: dict[str, str] = {}
        last_any_speaker = ""

        turn_divs = act_el.select("div.act-inner > div")
        if not turn_divs:
            turn_divs = [d for d in act_el.find_all("div", recursive=False) if d.find("p")]

        for div in turn_divs:
            ps = div.find_all("p")
            if not ps:
                continue
            role = _div_role(div)
            h4 = div.find("h4")
            raw_spk = _MULTI_SPACE_RE.sub(" ", h4.get_text(" ", strip=True)).strip() if h4 else ""

            if raw_spk:
                speaker = normalize_speaker(raw_spk)
                last_role_speaker[role] = speaker
                last_any_speaker = speaker
            else:
                if role in last_role_speaker:
                    speaker = last_role_speaker[role]
                elif role == "host":
                    speaker = default_host
                    last_role_speaker["host"] = speaker
                elif last_any_speaker:
                    speaker = last_any_speaker
                else:
                    speaker = default_host or "Guest"

            for p in ps:
                raw_text = p.get_text(" ", strip=True)
                cleaned = clean_tal_stage_directions(raw_text)
                if not cleaned:
                    continue
                if is_tal_promo_segment(cleaned):
                    continue
                begin_attr = p.get("begin") or p.get("data-begin") or ""
                try:
                    begin_sec = parse_clock_sec(begin_attr) if begin_attr else -1.0
                except ValueError:
                    begin_sec = -1.0
                paragraphs.append({
                    "act": act_heading,
                    "role": role,
                    "speaker": speaker,
                    "begin_sec": begin_sec,
                    "text": cleaned,
                })

    return paragraphs


def build_tal_segments_from_paragraphs(
    paragraphs: list[dict[str, Any]],
    duration_sec: int = 0,
    max_words: int = TAL_MAX_WORDS_PER_SEG,
) -> list[dict[str, Any]]:
    """Split parsed TAL paragraphs into <= max_words segments with monotone initial start_sec."""
    if not paragraphs:
        return []

    # Backfill missing begin_sec (-1.0) with previous known timestamp
    resolved_begins: list[float] = []
    last_t = 0.0
    for p in paragraphs:
        t = float(p.get("begin_sec", -1.0))
        if t < 0:
            t = last_t
        else:
            last_t = t
        resolved_begins.append(t)

    segments: list[dict[str, Any]] = []
    prev_sec = 0
    n_p = len(paragraphs)

    for idx, p in enumerate(paragraphs):
        t0 = resolved_begins[idx]
        t_next = resolved_begins[idx + 1] if idx + 1 < n_p else (float(duration_sec) if duration_sec > t0 else t0 + 30.0)
        blocks = split_long_paragraph(p["text"], max_words=max_words)
        if not blocks:
            continue

        total_words = sum(max(1, len(b.split())) for b in blocks)
        raw_span = max(0.0, t_next - t0)
        # Cap span so silent/music gaps between paragraphs don't stretch sub-segment start_sec
        capped_span = min(raw_span, total_words / TAL_MAX_WORDS_PER_SEC_FLOOR)

        acc_words = 0
        for b in blocks:
            frac = acc_words / total_words if total_words > 0 else 0.0
            est_sec = int(round(t0 + capped_span * frac))
            if duration_sec > 0:
                est_sec = min(est_sec, duration_sec)
            est_sec = max(prev_sec, max(0, est_sec))
            prev_sec = est_sec

            segments.append({
                "id": len(segments) + 1,
                "start_sec": est_sec,
                "speaker": p["speaker"],
                "en": b,
                "act": p.get("act", ""),
            })
            acc_words += max(1, len(b.split()))

    return segments


def infer_speaker_name_hints(
    speakers: list[str],
    show_notes: str = "",
    glossary_text: str = "",
    transcript_text: str = "",
) -> list[tuple[str, str]]:
    """Infer conservative First-Name -> Full-Name hints from show notes, glossary, and transcript text.

    Only emits a hint when a single-word speaker name uniquely matches exactly ONE
    multi-word person name with that first name in the episode context.
    """
    # Prioritize curated metadata (show_notes + glossary) before falling back to full transcript mentions
    meta_corpus = f"{show_notes}\n{glossary_text}"
    full_corpus = f"{meta_corpus}\n{transcript_text}"

    def _collect_full_names(text: str) -> dict[str, set[str]]:
        mapping: dict[str, set[str]] = {}
        for m in _FULL_NAME_RE.finditer(text):
            cand = m.group(1).strip()
            parts = cand.split()
            if len(parts) < 2 or parts[0] in _NON_PERSON_FIRST_WORDS:
                continue
            if any(w in _NON_PERSON_FIRST_WORDS for w in parts[1:]):
                continue
            # Prefer 2-word names ("First Last") to avoid pulling a trailing capitalized word into 3-word false matches
            canonical = " ".join(parts[:2])
            mapping.setdefault(parts[0].lower(), set()).add(canonical)
        return mapping

    meta_names = _collect_full_names(meta_corpus)
    all_names = _collect_full_names(full_corpus) if transcript_text else meta_names

    hints: list[tuple[str, str]] = []
    seen_short: set[str] = set()
    for spk in speakers:
        clean_spk = normalize_speaker(spk)
        if not clean_spk or " " in clean_spk or "'" in clean_spk:
            continue
        low = clean_spk.lower()
        if low in _GENERIC_SINGLE_SPEAKERS or low in seen_short:
            continue
        matches = meta_names.get(low, set())
        if len(matches) != 1 and transcript_text:
            matches = all_names.get(low, set())
        if len(matches) == 1:
            seen_short.add(low)
            hints.append((clean_spk, next(iter(matches))))
    return hints


def build_tal_translate_batches(
    segments: list[dict[str, Any]],
    target_words_per_batch: int = 3000,
    max_batches: int = 5,
) -> list[list[dict[str, Any]]]:
    """Partition segments into 1..max_batches balanced pure-text batches for parallel translation."""
    if not segments:
        return []
    total_words = sum(len(str(s.get("en", "")).split()) for s in segments)
    n_batches = max(1, min(max_batches, round(total_words / max(1, target_words_per_batch)) or 1))
    if total_words > target_words_per_batch * 1.25 and n_batches == 1:
        n_batches = 2
    per_batch_target = total_words / n_batches

    batches: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    cur_words = 0

    for seg in segments:
        w = len(str(seg.get("en", "")).split())
        if cur and len(batches) < n_batches - 1 and cur_words >= per_batch_target:
            batches.append(cur)
            cur = []
            cur_words = 0
        cur.append({
            "id": int(seg["id"]),
            "speaker": str(seg["speaker"]),
            "en": str(seg["en"]),
        })
        cur_words += w

    if cur:
        batches.append(cur)
    return batches


def build_tal_translate_system_prompt(
    show_title: str,
    show_subtitle: str,
    glossary_text: str,
    show_notes: str = "",
    speaker_hints: list[tuple[str, str]] | None = None,
) -> str:
    """Build lean, translation-only system prompt for TAL Transcript-First Channel B workers."""
    lines = [
        f"You are an expert narrative journalism translator for '{show_title}' ({show_subtitle}).",
        "Your ONLY job is to translate pre-segmented, pre-timed official English transcript items into natural, idiomatic Chinese and normalize short speaker names to full names when unambiguous.",
        "",
        "CRITICAL REDLINE #1 — NEVER TRANSLITERATE ENGLISH PERSON NAMES IN 'zh':",
        "- Keep ALL English person names in their original English spelling inside the Chinese translation 'zh'!",
        "- GOOD: '这里是 WBEZ Chicago 的《This American Life》。Ira Glass 本周休假，我是 Sean Cole。'",
        "- GOOD: 'Kirk 在酒吧翻开了 Edwin Rist 偷来的羽毛活页夹，想起 Wallace 和 Charles Darwin。'",
        "- BAD (FORBIDDEN): '艾拉·格拉斯', '肖恩·科尔', '柯克', '柯克·约翰逊', '埃德温·里斯特', '华莱士', '达尔文', '龙'.",
        "- Only translate place names (US states, countries, major cities like 蒙大拿州, 新墨西哥州, 奥斯陆, 伦敦) into standard Chinese; NEVER invent extra place names not spoken in 'en'.",
        "- Keep fixed act labels ('Prologue', 'Act One', 'Act Two', etc.) and station IDs ('WBEZ Chicago', 'NPR', 'PRI', 'PRX') in original English.",
        "",
        "Strict Output Contract:",
        '1. Output valid UTF-8 JSON matching: {"items": [{"id": <int>, "speaker": "<str>", "zh": "<str>"}]}',
        "2. Do NOT repeat or include the English 'en' field in your output JSON (the merge script already holds the authoritative English text and exact timestamps).",
        "3. Preserve EVERY input 'id' 1-to-1 in ascending order: never skip, merge, split, or fabricate any item.",
        "4. Translation style (zh):",
        "   - Natural, lively, idiomatic Chinese spoken narrative (like The New Yorker / high-craft documentary subtitles), capturing humor, irony, wordplay, hesitation, and emotional rhythm.",
        "   - Re-verify CRITICAL REDLINE #1 on every sentence: English person names stay in English; US states/cities/countries use standard Chinese (never half-English hybrids like 'Montana州').",
        "   - Render '[bleep]' naturally in Chinese context (e.g., '（消音）').",
        "5. Speaker normalization (speaker):",
        "   - Keep the exact input speaker spelling unless a first-name-only speaker clearly resolves to a full name in the hints or Show Notes below (e.g., 'Devon' -> 'Devon Taylor').",
        "   - Strip titles like Dr./Mr./Ms. and never translate speaker names into Chinese.",
        "",
    ]
    if speaker_hints:
        lines.append("Auto-Detected First-Name -> Full-Name Speaker Hints (apply consistently across all items):")
        for short_name, full_name in speaker_hints:
            lines.append(f"- {short_name} -> {full_name}")
        lines.append("")
    if show_notes:
        lines.append("Episode Show Notes & Act Structure (context & full names reference):")
        lines.append(show_notes)
        lines.append("")
    if glossary_text:
        lines.append("Glossary & Translation Rules:")
        lines.append(glossary_text)
    return "\n".join(lines).strip() + "\n"


def fetch_tal_transcript_html_optional(episode_number: int, show_id: str = "tal") -> Optional[bytes]:
    """Fetch official TAL transcript HTML; return None cleanly when unpublished (404/non-200/error)."""
    transcript_url = f"https://www.thisamericanlife.org/{episode_number}/transcript"
    log("TAL-TX", f"Checking official transcript HTML at {transcript_url}...", show_id=show_id)
    try:
        resp = requests.get(transcript_url, headers=DEFAULT_HEADERS, timeout=25)
    except Exception as e:
        log("WARN", f"[TAL-TX] Failed to fetch official transcript HTML ({e}).", show_id=show_id)
        return None
    if resp.status_code != 200:
        log("TAL-TX", f"Official transcript not published yet (HTTP {resp.status_code} at {transcript_url}).", show_id=show_id)
        return None
    return resp.content


def build_tal_translate_batch_user_prompt(
    batch_items: list[dict[str, Any]],
    batch_index: int,
    total_batches: int,
    prev_context_items: Optional[list[dict[str, Any]]] = None,
) -> str:
    """Build per-batch pure-text translation user prompt with optional read-only previous context."""
    lines: list[str] = [
        f"Translate Batch {batch_index + 1} of {max(total_batches, batch_index + 1)} into natural, idiomatic Chinese.",
        "Return valid JSON strictly matching {\"items\": [{\"id\": <int>, \"speaker\": \"<str>\", \"zh\": \"<str>\"}]}.",
        "Preserve EVERY input id 1-to-1 in ascending order. Do NOT include any id from the read-only context below.",
    ]

    valid_prev = [
        it for it in (prev_context_items or [])
        if isinstance(it, dict) and str(it.get("en") or "").strip()
    ]
    if batch_index > 0 and valid_prev:
        lines.append("")
        lines.append("Previous Batch Context (READ-ONLY — for topic, pronoun, and terminology continuity; DO NOT translate or output these ids):")
        for it in valid_prev[-5:]:
            spk = str(it.get("speaker") or "Guest").strip()
            en_txt = str(it.get("en") or "").strip()
            zh_txt = str(it.get("zh") or "").strip()
            if len(en_txt) > 320:
                en_txt = "..." + en_txt[-320:]
            if len(zh_txt) > 240:
                zh_txt = "……" + zh_txt[-240:]
            lines.append(f"  * [{spk}] EN: {en_txt}")
            if zh_txt:
                lines.append(f"    ZH: {zh_txt}")

    lines.append("")
    lines.append("Input Batch JSON to translate:")
    lines.append(json.dumps({"batch_index": batch_index, "items": batch_items}, ensure_ascii=False, indent=2))
    return "\n".join(lines)


def align_tal_segments_with_asr(
    segments: list[dict[str, Any]],
    guid: str,
    audio_url: str,
    duration_sec: int,
    local_audio: Path,
    asr_model: str = "base.en",
    asr_device: str = "auto",
    force_asr: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """Calibrate split TAL segment timestamps against faster-whisper word-level ASR (with VAD guard).

    Mutates segments[i]['start_sec'] in-place on success. On any ASR error or low anchor density,
    keeps the official begin-interpolated timestamps intact and returns (False, 'tal_official_interp', ...).
    """
    from realign_timeline import (
        MIN_ANCHORS_PER_100_WORDS,
        compute_new_starts,
        find_anchors,
        get_asr_words,
        reference_from_asr_words,
        tokenize as rt_tokenize,
    )

    asr_args = argparse.Namespace(
        asr_model=asr_model,
        asr_device=asr_device,
        force_asr=force_asr,
    )
    ep_stub = {"guid": guid, "audio_url": audio_url}
    try:
        asr_data = get_asr_words("tal", ep_stub, asr_args, local_audio=local_audio)
        ref_tokens, ref_times = reference_from_asr_words(asr_data.get("words", []))
        if not ref_tokens:
            log("WARN", "[TAL-TX] ASR produced 0 words; keeping official begin-interpolated timeline.", show_id="tal")
            return False, "tal_official_interp", {}

        new_starts, stats = compute_new_starts(segments, ref_tokens, ref_times, duration_sec)
        if stats["anchors_per_100_words"] < MIN_ANCHORS_PER_100_WORDS:
            log(
                "WARN",
                f"[TAL-TX] ASR anchor density too low ({stats['anchors_per_100_words']}/100w); "
                "keeping official begin-interpolated timeline.",
                show_id="tal",
            )
            return False, "tal_official_interp", stats

        # Guard against local VAD dropouts (e.g. heavy Prologue music bed) where a segment sits
        # far away from the nearest ASR anchor (>15 tokens): preserve official begin-interpolated
        # timing (shifted by median ASR-vs-official offset) instead of extrapolating to 0s.
        our_tokens: list[str] = []
        first_idx: list[int] = []
        for seg in segments:
            first_idx.append(len(our_tokens))
            our_tokens.extend(rt_tokenize(seg.get("en", "")))
        anchors = find_anchors(our_tokens, ref_tokens)
        anchor_our_pos = [a[0] for a in anchors]

        anchored_diffs: list[int] = []
        seg_has_near_anchor: list[bool] = []
        for seg, idx, ns in zip(segments, first_idx, new_starts):
            pos = bisect.bisect_left(anchor_our_pos, idx)
            dist = 10**9
            if pos < len(anchor_our_pos):
                dist = min(dist, abs(anchor_our_pos[pos] - idx))
            if pos > 0:
                dist = min(dist, abs(idx - anchor_our_pos[pos - 1]))
            near = dist <= 15
            seg_has_near_anchor.append(near)
            if near:
                anchored_diffs.append(ns - int(seg["start_sec"]))

        median_offset = sorted(anchored_diffs)[len(anchored_diffs) // 2] if anchored_diffs else 0
        fallback_count = 0
        prev_st = 0
        final_starts: list[int] = []
        for seg, ns, near in zip(segments, new_starts, seg_has_near_anchor):
            if near:
                cand = ns
            else:
                cand = int(seg["start_sec"]) + median_offset
                fallback_count += 1
            cand = max(prev_st, min(max(0, cand), duration_sec))
            prev_st = cand
            final_starts.append(cand)

        shifts = sorted(abs(n - int(o["start_sec"])) for n, o in zip(final_starts, segments))
        stats["median_shift"] = shifts[len(shifts) // 2] if shifts else 0
        stats["p90_shift"] = shifts[int(len(shifts) * 0.9)] if shifts else 0
        stats["max_shift"] = shifts[-1] if shifts else 0
        stats["vad_fallback_segments"] = fallback_count

        log(
            "TAL-ASR",
            f"Calibrated {stats['segments']} segments via faster-whisper ({asr_model}/{asr_data.get('device', asr_device)}): "
            f"anchors={stats['anchors']} ({stats['anchors_per_100_words']}/100w, vad_guard={fallback_count}) | "
            f"shift median={stats['median_shift']}s p90={stats['p90_shift']}s max={stats['max_shift']}s",
            show_id="tal",
        )

        for seg, ns in zip(segments, final_starts):
            seg["start_sec"] = ns
        return True, "asr", stats
    except Exception as e:
        log(
            "WARN",
            f"[TAL-TX] ASR timeline calibration skipped ({e}); keeping official begin-interpolated timeline.",
            show_id="tal",
        )
        return False, "tal_official_interp", {}
