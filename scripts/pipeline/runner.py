"""Main episode processing pipeline and incremental enrichment orchestrator."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Optional

from pipeline.audio import (
    chunk_audio,
    download_audio_file,
    get_audio_duration_sec,
)
from pipeline.config import (
    DOCS_DATA_DIR,
    MODEL_USAGE_STATS,
    get_enrich_model_pool,
    get_env_stripped,
    get_tal_asr_device,
    get_tal_asr_enabled,
    get_tal_asr_model,
    get_tal_transcript_first_enabled,
    get_tal_transcript_wait_days,
    log,
)
from pipeline.gemini import (
    create_genai_client,
    generate_structured_with_retry,
    run_channel_a,
    run_channel_b,
    run_channel_b_tal_translate,
)
from pipeline.links import resolve_references_links
from pipeline.models import (
    EnrichmentResponse,
    clamp_and_sort_references,
    clamp_and_sort_vocab_notes,
)
from pipeline.prompts import (
    build_enrich_system_instruction,
    build_enrich_user_prompt,
    load_glossary_for_show,
)
from pipeline.rss import (
    fetch_rss,
    fetch_rss_show_notes_and_links_map,
    fetch_rss_show_notes_map,
    filter_new_episodes,
    get_entry_audio_url,
    get_entry_guid,
    get_entry_pub_date,
    get_entry_show_notes,
)
from pipeline.storage import (
    DuplicateEpisodeContentError,
    atomic_save_episode,
    delete_ch_b_cache,
    find_duplicate_transcript_episode,
    format_sec_to_mmss,
    load_ch_b_cache,
    make_safe_guid,
    save_ch_b_cache,
    save_smoke_preview,
)
from pipeline.tal_transcript import (
    align_tal_segments_with_asr,
    build_tal_segments_from_paragraphs,
    fetch_tal_transcript_html_optional,
    parse_tal_transcript_html,
)


def _compute_episode_age_days(pub_date_str: str) -> Optional[float]:
    """Return episode age in UTC days, or None if pub_date cannot be parsed."""
    if not pub_date_str:
        return None
    try:
        dt = datetime.fromisoformat(pub_date_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
    except Exception:
        return None


def process_episode(entry, args, show: dict, glossary_text: str) -> Optional[str]:
    """Process a single podcast episode through the pipeline.

    Returns 'deferred' if a newly published TAL episode is skipped while waiting
    for its official transcript; returns None otherwise.
    """
    show_id = show["id"]
    guid = get_entry_guid(entry)
    title = entry.get("title", "Untitled Episode")
    pub_date = get_entry_pub_date(entry)
    audio_url = get_entry_audio_url(entry)

    if not audio_url:
        log("ERROR", f"Episode '{title}' ({guid}) has no valid audio URL.", show_id=show_id)
        raise ValueError(f"Episode '{title}' ({guid}) has no valid audio URL.")

    show_notes = get_entry_show_notes(entry, max_chars=3000)
    log("SHOW-NOTES", f"Extracted show notes ({len(show_notes)} chars):\n{show_notes[:500]}...", show_id=show_id)

    speaker_roster = []
    tal_parsed_acts: list[dict] = []
    tal_ep_num: Optional[int] = None
    if show.get("scraper_hook") == "tal":
        from pipeline.hooks_tal import hook_tal_preprocess
        tal_data = hook_tal_preprocess(entry, show)
        if tal_data.get("audio_url"):
            audio_url = tal_data["audio_url"]
        if tal_data.get("show_notes"):
            show_notes = tal_data["show_notes"]
        speaker_roster = tal_data.get("speaker_roster", [])
        tal_parsed_acts = tal_data.get("parsed_acts", [])
        tal_ep_num = tal_data.get("episode_number")
        log("SHOW-NOTES", f"[TAL-HOOK] Injected clean acts show notes ({len(show_notes)} chars).", show_id=show_id)
        if speaker_roster:
            log("TAL-HOOK", f"Injected {len(speaker_roster)} speaker(s) into dynamic context.", show_id=show_id)

    can_use_cache = (
        not getattr(args, "no_cache", False)
        and not args.dry_run
        and args.max_chunks == 0
    )
    cached_data = None
    if can_use_cache:
        cached_data = load_ch_b_cache(show_id, guid, args.chunk_sec)

    temp_dir = None
    try:
        if cached_data:
            log("CACHE", "Hit Channel B cache, skipping download/chunk/CH-B", show_id=show_id)
            transcript = cached_data["transcript"]
            duration_sec = int(cached_data.get("duration_sec", 0))
            if not audio_url and cached_data.get("audio_url"):
                audio_url = cached_data["audio_url"]
            dup_match = find_duplicate_transcript_episode(show_id, guid, transcript)
            if dup_match:
                delete_ch_b_cache(show_id, guid)
                msg = (
                    f"Duplicate transcript detected for '{title}' ({guid}): "
                    f"4-gram containment={dup_match['containment']:.1%} against existing episode "
                    f"'{dup_match['title']}' ({dup_match['guid']}). "
                    f"Cleared poisoned cache and aborted save (likely upstream wrong MP3 upload)."
                )
                log("ERROR", f"[DUPLICATE-GUARD] {msg}", show_id=show_id)
                raise DuplicateEpisodeContentError(msg)
        else:
            # [TAL TRANSCRIPT-FIRST PROBE] Prefer official TAL transcript + ASR alignment before audio chunking
            tal_paragraphs: list[dict] = []
            use_tal_transcript_first = (
                show.get("scraper_hook") == "tal"
                and tal_ep_num is not None
                and args.max_chunks == 0
                and get_tal_transcript_first_enabled()
            )
            if use_tal_transcript_first:
                html_bytes = fetch_tal_transcript_html_optional(tal_ep_num, show_id=show_id)
                if html_bytes:
                    tal_paragraphs = parse_tal_transcript_html(html_bytes, parsed_acts=tal_parsed_acts)
                if not tal_paragraphs:
                    wait_days = get_tal_transcript_wait_days()
                    age_days = _compute_episode_age_days(pub_date)
                    if wait_days > 0 and age_days is not None and age_days < wait_days:
                        log(
                            "TAL-TX",
                            f"Official transcript for TAL #{tal_ep_num} ('{title}') is not published yet "
                            f"(episode age {age_days:.1f}d < wait window {wait_days}d). "
                            "Deferring episode to wait for official transcript on a future scheduled run.",
                            show_id=show_id,
                        )
                        return "deferred"
                    age_desc = f"{age_days:.1f}d" if age_days is not None else "unknown"
                    log(
                        "TAL-TX",
                        f"Official transcript for TAL #{tal_ep_num} still unavailable "
                        f"(episode age {age_desc}, wait window {wait_days}d); "
                        "falling back to audio-chunking Channel B pipeline.",
                        show_id=show_id,
                    )

            temp_dir = Path(tempfile.mkdtemp(prefix=f"{show_id}_"))

            # [3. DOWNLOAD_AUDIO]
            original_audio = temp_dir / "original.mp3"
            download_audio_file(audio_url, original_audio, show_id=show_id)
            duration_sec = get_audio_duration_sec(original_audio, show_id=show_id)

            if tal_paragraphs:
                segments = build_tal_segments_from_paragraphs(
                    tal_paragraphs,
                    duration_sec=duration_sec,
                )
                if not segments:
                    raise RuntimeError(f"TAL #{tal_ep_num} produced 0 segments after official transcript cleaning/splitting.")

                log(
                    "TAL-TX",
                    f"[EPISODE_SUMMARY] TAL Transcript-First active for #{tal_ep_num} '{title}' "
                    f"({duration_sec}s, {len(tal_paragraphs)} paragraphs -> {len(segments)} segments).",
                    show_id=show_id,
                )
                if args.dry_run:
                    log(
                        "TAL-TX",
                        "[DRY-RUN] Dry run enabled. Official transcript verified. Skipping ASR, Gemini translation, and save.",
                        show_id=show_id,
                    )
                    return None

                # [4. CLOUD ASR TIMELINE CALIBRATION]
                if get_tal_asr_enabled():
                    asr_model = get_tal_asr_model()
                    asr_device = get_tal_asr_device()
                    align_tal_segments_with_asr(
                        segments=segments,
                        guid=guid,
                        audio_url=audio_url,
                        duration_sec=duration_sec,
                        local_audio=original_audio,
                        asr_model=asr_model,
                        asr_device=asr_device,
                    )
                else:
                    log(
                        "TAL-TX",
                        "TAL_ASR_ALIGN=false; keeping official transcript begin-interpolated timeline.",
                        show_id=show_id,
                    )

                # [5. CHANNEL_B / PURE-TEXT TRANSLATION]
                log("CH-B", "[TAL-TX] Calling Channel B pure-text translation (zero audio uploaded)...", show_id=show_id)
                transcript = run_channel_b_tal_translate(
                    segments=segments,
                    glossary_text=glossary_text,
                    duration_sec=duration_sec,
                    show_notes=show_notes,
                    show_title=show.get("title", ""),
                    show_subtitle=show.get("subtitle", ""),
                    show_id=show_id,
                )
            else:
                # [4. CHUNK_AUDIO]
                chunks = chunk_audio(original_audio, temp_dir, args.chunk_sec, show_id=show_id)

                for chunk in chunks:
                    size_bytes = chunk.stat().st_size
                    size_mb = size_bytes / (1024 * 1024)
                    log("FFMPEG", f"  - {chunk.name}: {size_mb:.2f} MB ({size_bytes} bytes)", show_id=show_id)

                log("FFMPEG", "[EPISODE_SUMMARY]", show_id=show_id)
                log("FFMPEG", f"  guid: {guid}", show_id=show_id)
                log("FFMPEG", f"  title: {title}", show_id=show_id)
                log("FFMPEG", f"  pub_date: {pub_date}", show_id=show_id)
                log("FFMPEG", f"  duration_sec: {duration_sec}", show_id=show_id)
                log("FFMPEG", f"  audio_url: {audio_url}", show_id=show_id)
                log("FFMPEG", f"  chunks_count: {len(chunks)}", show_id=show_id)

                if args.dry_run:
                    log("FFMPEG", "[DRY-RUN] Dry run enabled. Slicing verified. Skipping Gemini processing and atomic save.", show_id=show_id)
                    return None

                # [5. CHANNEL_B]
                log("CH-B", "Calling Channel B for transcription and translation...", show_id=show_id)
                transcript = run_channel_b(
                    chunks=chunks,
                    glossary_text=glossary_text,
                    duration_sec=duration_sec,
                    max_chunks=args.max_chunks,
                    show_notes=show_notes,
                    show_title=show.get("title", ""),
                    show_subtitle=show.get("subtitle", ""),
                    show_id=show_id,
                    content_style=show.get("content_style", "analytical"),
                    speaker_roster=speaker_roster,
                )

            if not transcript:
                raise RuntimeError(f"Channel B returned empty transcript for episode '{title}' ({guid}).")

            # [5.5 DUPLICATE_CONTENT_GUARD] Abort before Channel A / cache / save if audio duplicates a recent episode
            dup_match = find_duplicate_transcript_episode(show_id, guid, transcript)
            if dup_match:
                delete_ch_b_cache(show_id, guid)
                msg = (
                    f"Duplicate transcript detected for '{title}' ({guid}): "
                    f"4-gram containment={dup_match['containment']:.1%} against existing episode "
                    f"'{dup_match['title']}' ({dup_match['guid']}). "
                    f"Aborted before Channel A and save (likely upstream wrong MP3 upload)."
                )
                log("ERROR", f"[DUPLICATE-GUARD] {msg}", show_id=show_id)
                raise DuplicateEpisodeContentError(msg)

            # Write cache ONLY in formal full mode (--max-chunks == 0 and not --dry-run)
            if not args.dry_run and args.max_chunks == 0:
                save_ch_b_cache(
                    show_id=show_id,
                    guid=guid,
                    chunk_sec=args.chunk_sec,
                    duration_sec=duration_sec,
                    audio_url=audio_url,
                    transcript=transcript,
                )

        # [6. CHANNEL_A]
        log("CH-A", "Calling Channel A for summarization and highlights...", show_id=show_id)
        summary_info = run_channel_a(
            transcript=transcript,
            glossary_text=glossary_text,
            title=title,
            duration_sec=duration_sec,
            show_notes=show_notes,
            show_title=show.get("title", ""),
            show_subtitle=show.get("subtitle", ""),
            show_id=show_id,
            content_style=show.get("content_style", "analytical"),
        )

        # [6.5 RESOLVE_REFERENCE_LINKS]
        resolved_references = resolve_references_links(
            summary_info.get("references", []),
            show_notes=show_notes,
            show_id=show_id,
        )

        episode_record = {
            "guid": guid,
            "title": title,
            "pub_date": pub_date,
            "duration_sec": duration_sec,
            "audio_url": audio_url,
            "summary_zh": summary_info.get("summary_zh", ""),
            "key_takeaways_zh": summary_info.get("key_takeaways_zh", []),
            "highlights": summary_info.get("highlights", []),
            "vocab_notes": summary_info.get("vocab_notes", []),
            "references": resolved_references,
            "transcript": transcript,
        }

        if args.max_chunks > 0:
            save_smoke_preview(show, episode_record)
        else:
            log("SAVE", "Calling atomic save...", show_id=show_id)
            smoke_file = DOCS_DATA_DIR / show_id / "_smoke_preview.json"
            if smoke_file.exists():
                try:
                    smoke_file.unlink()
                    log("SAVE", f"Removed temporary smoke preview file: {smoke_file}", show_id=show_id)
                except Exception:
                    pass
            atomic_save_episode(show, episode_record)
            delete_ch_b_cache(show_id, guid)
            log("SAVE", f"Model usage statistics: {MODEL_USAGE_STATS}", show_id=show_id)

    finally:
        # [8. CLEANUP]
        if temp_dir and temp_dir.exists():
            log("CLEANUP", f"Cleaning up temporary directory: {temp_dir}", show_id=show_id)
            shutil.rmtree(temp_dir, ignore_errors=True)
            log("CLEANUP", "Temporary directory cleaned up successfully.", show_id=show_id)


def run_enrichment_pipeline(args, config: dict) -> None:
    """[ENRICH] Incremental backfill mode for vocab_notes and references using lightweight model pool."""
    all_shows = config.get("shows", [])
    valid_show_ids = {s["id"] for s in all_shows}

    if args.show != "all" and args.show not in valid_show_ids:
        log("ERROR", f"Unknown show_id: '{args.show}'. Valid configured shows: {sorted(list(valid_show_ids))}")
        sys.exit(1)

    if not args.dry_run:
        api_key = get_env_stripped("GEMINI_API_KEY")
        if not api_key:
            log("ERROR", "GEMINI_API_KEY environment variable is required when not in --dry-run mode.")
            sys.exit(1)
        client = create_genai_client(api_key=api_key)
    else:
        client = None

    if args.show == "all":
        target_shows = [s for s in all_shows if s.get("enabled", True)]
    else:
        target_shows = [s for s in all_shows if s["id"] == args.show]

    if not target_shows:
        log("FILTER", "No enabled shows found to process. Exiting cleanly.")
        sys.exit(0)

    # Resolve enrichment model pool and thinking level
    enrich_model_pool = get_enrich_model_pool()
    enrich_thinking_level = get_env_stripped("GEMINI_THINKING_ENRICH", "low")

    log("ENRICH", f"Enrichment model pool: {enrich_model_pool}")
    log("ENRICH", f"Enrichment thinking level: '{enrich_thinking_level}'")
    if args.dry_run:
        log("ENRICH", "[DRY-RUN] Dry run enabled. No Gemini API calls will be made and no files will be written.")

    total_attempted = 0
    total_failed = 0
    total_skipped = 0

    for show in target_shows:
        show_id = show["id"]
        show_dir = DOCS_DATA_DIR / show_id
        index_file = show_dir / "index.json"

        if not index_file.exists():
            log("ENRICH", f"No index.json found at {index_file}. Skipping show.", show_id=show_id)
            continue

        try:
            with open(index_file, "r", encoding="utf-8") as f:
                index_data = json.load(f)
        except Exception as e:
            log("ERROR", f"Failed to read index.json for '{show_id}': {e}", show_id=show_id)
            continue

        raw_episodes = index_data.get("episodes", [])
        sorted_episodes = sorted(raw_episodes, key=lambda x: x.get("pub_date", ""), reverse=True)

        candidates = []
        for ep_meta in sorted_episodes:
            guid = ep_meta.get("guid")
            if not guid:
                continue
            safe_guid = make_safe_guid(guid)
            ep_file_rel = ep_meta.get("file", f"episodes/{safe_guid}.json")
            ep_file = show_dir / ep_file_rel
            if not ep_file.exists():
                log("WARN", f"Episode file {ep_file} referenced in index does not exist. Skipping.", show_id=show_id)
                continue

            try:
                with open(ep_file, "r", encoding="utf-8") as f:
                    ep_data = json.load(f)
            except Exception as e:
                log("ERROR", f"Failed to read {ep_file}: {e}", show_id=show_id)
                continue

            # Idempotency check: both keys must exist to skip
            if "vocab_notes" in ep_data and "references" in ep_data:
                total_skipped += 1
                continue

            candidates.append((ep_meta, ep_file, ep_data))

        log("ENRICH", f"Found {len(candidates)} episode(s) needing enrichment (already enriched/skipped: {total_skipped}).", show_id=show_id)

        if not candidates:
            log("ENRICH", f"No episodes to enrich for show '{show_id}'.", show_id=show_id)
            continue

        if args.limit > 0:
            candidates = candidates[:args.limit]
            log("ENRICH", f"Selected {len(candidates)} episode(s) to enrich per --limit {args.limit}.", show_id=show_id)

        # Fetch show notes from RSS once for this show
        show_notes_map = fetch_rss_show_notes_map(show.get("rss_url", ""), show_id=show_id)
        glossary_text = load_glossary_for_show(show)

        for ep_meta, ep_file, ep_data in candidates:
            total_attempted += 1
            guid = ep_data.get("guid", ep_meta.get("guid", ""))
            title = ep_data.get("title", ep_meta.get("title", "Untitled Episode"))
            duration_sec = int(ep_data.get("duration_sec", ep_meta.get("duration_sec", 0)))
            show_notes = show_notes_map.get(guid, "")
            hit_show_notes = bool(show_notes)

            transcript = ep_data.get("transcript", [])
            transcript_lines = [
                f"[{format_sec_to_mmss(item.get('start_sec', 0))}] {item.get('speaker', 'Unknown')}: {item.get('en', '')}"
                for item in transcript
            ]
            transcript_text = "\n".join(transcript_lines)

            est_chars = len(title) + len(show_notes) + len(glossary_text) + len(transcript_text)

            log("ENRICH", f"--- Candidate: '{title}' ({guid}) ---", show_id=show_id)
            log("ENRICH", f"  File: {ep_file.name}", show_id=show_id)
            log("ENRICH", f"  Hit RSS Show Notes: {hit_show_notes} ({len(show_notes)} chars)", show_id=show_id)
            log("ENRICH", f"  Transcript items: {len(transcript)} (formatted text: {len(transcript_text)} chars)", show_id=show_id)
            log("ENRICH", f"  Estimated prompt text: ~{est_chars} chars", show_id=show_id)
            log("ENRICH", f"  Target model pool: {enrich_model_pool}", show_id=show_id)
            log("ENRICH", f"  Effective thinking level: '{enrich_thinking_level}'", show_id=show_id)

            if args.dry_run:
                log("ENRICH", f"[DRY-RUN] Would call Gemini API and enrich {ep_file.name}. Skipped.", show_id=show_id)
                continue

            # Non-dry-run: execute API call
            try:
                system_instruction = build_enrich_system_instruction(
                    show_title=show.get("title", ""),
                    show_subtitle=show.get("subtitle", ""),
                    glossary_text=glossary_text,
                    show_notes=show_notes,
                    content_style=show.get("content_style", "analytical"),
                )
                user_prompt = build_enrich_user_prompt(
                    title=title,
                    show_title=show.get("title", ""),
                    duration_sec=duration_sec,
                    transcript_text=transcript_text,
                )

                parsed_resp: EnrichmentResponse = generate_structured_with_retry(
                    client=client,
                    model_pool=enrich_model_pool,
                    contents=[user_prompt],
                    system_instruction=system_instruction,
                    response_schema=EnrichmentResponse,
                    stage="ENRICH",
                    thinking_level=enrich_thinking_level,
                    show_id=show_id,
                    client_factory=lambda: create_genai_client(api_key=api_key),
                )

                vocab_notes = clamp_and_sort_vocab_notes(parsed_resp.vocab_notes, duration_sec)
                references = clamp_and_sort_references(parsed_resp.references, duration_sec)
                references = resolve_references_links(
                    references,
                    show_notes=show_notes,
                    show_id=show_id,
                )

                # Merge ONLY vocab_notes and references into ep_data, leaving all existing fields untouched
                ep_data["vocab_notes"] = vocab_notes
                ep_data["references"] = references

                tmp_ep = ep_file.with_suffix(".json.tmp")
                with open(tmp_ep, "w", encoding="utf-8") as f:
                    json.dump(ep_data, f, ensure_ascii=False, indent=2)
                os.replace(tmp_ep, ep_file)

                log("ENRICH", f"Successfully enriched {ep_file.name} (vocab_notes: {len(vocab_notes)}, references: {len(references)}).", show_id=show_id)

            except Exception as e:
                total_failed += 1
                log("ERROR", f"Failed to enrich episode '{title}' ({guid}): {e}", show_id=show_id)

    if client and hasattr(client, "close"):
        try:
            client.close()
        except Exception:
            pass

    if total_attempted > 0 and total_failed == total_attempted and not args.dry_run:
        log("ERROR", f"All {total_attempted} attempted enrichment(s) failed in this run.")
        sys.exit(1)

    log("ENRICH", f"Enrichment process finished. Attempted: {total_attempted}, Failed: {total_failed}, Skipped: {total_skipped}.")


def run_enrich_links_pipeline(args, config: dict) -> None:
    """[ENRICH-LINKS] Deterministic, idempotent reference link backfill without calling Gemini API."""
    all_shows = config.get("shows", [])
    valid_show_ids = {s["id"] for s in all_shows}

    if args.show != "all" and args.show not in valid_show_ids:
        log("ERROR", f"Unknown show_id: '{args.show}'. Valid configured shows: {sorted(list(valid_show_ids))}")
        sys.exit(1)

    if args.show == "all":
        target_shows = [s for s in all_shows if s.get("enabled", True)]
    else:
        target_shows = [s for s in all_shows if s["id"] == args.show]

    if not target_shows:
        log("FILTER", "No enabled shows found to process. Exiting cleanly.")
        sys.exit(0)

    force_links = bool(getattr(args, "force_links", False))
    if args.dry_run:
        log("LINKS", "[DRY-RUN] Dry run enabled. No external link verification requests or file writes will be performed.")

    total_attempted = 0
    total_failed = 0
    total_skipped = 0

    for show in target_shows:
        show_id = show["id"]
        show_dir = DOCS_DATA_DIR / show_id
        index_file = show_dir / "index.json"

        if not index_file.exists():
            log("LINKS", f"No index.json found at {index_file}. Skipping show.", show_id=show_id)
            continue

        try:
            with open(index_file, "r", encoding="utf-8") as f:
                index_data = json.load(f)
        except Exception as e:
            log("ERROR", f"Failed to read index.json for '{show_id}': {e}", show_id=show_id)
            continue

        raw_episodes = index_data.get("episodes", [])
        sorted_episodes = sorted(raw_episodes, key=lambda x: x.get("pub_date", ""), reverse=True)

        candidates = []
        show_skipped = 0
        for ep_meta in sorted_episodes:
            guid = ep_meta.get("guid")
            if not guid:
                continue
            safe_guid = make_safe_guid(guid)
            ep_file_rel = ep_meta.get("file", f"episodes/{safe_guid}.json")
            ep_file = show_dir / ep_file_rel
            if not ep_file.exists():
                log("WARN", f"Episode file {ep_file} referenced in index does not exist. Skipping.", show_id=show_id)
                continue

            try:
                with open(ep_file, "r", encoding="utf-8") as f:
                    ep_data = json.load(f)
            except Exception as e:
                log("ERROR", f"Failed to read {ep_file}: {e}", show_id=show_id)
                continue

            refs = ep_data.get("references")
            if not isinstance(refs, list) or len(refs) == 0:
                show_skipped += 1
                total_skipped += 1
                continue

            if not force_links and all(isinstance(r, dict) and isinstance(r.get("links"), list) for r in refs):
                show_skipped += 1
                total_skipped += 1
                continue

            candidates.append((ep_meta, ep_file, ep_data))

        log(
            "LINKS",
            f"Found {len(candidates)} episode(s) needing reference links (skipped: {show_skipped}, force={force_links}).",
            show_id=show_id,
        )

        if not candidates:
            continue

        if args.limit > 0:
            candidates = candidates[:args.limit]
            log("LINKS", f"Selected {len(candidates)} episode(s) per --limit {args.limit}.", show_id=show_id)

        show_notes_map: dict[str, str] = {}
        entry_links_map: dict[str, str] = {}
        if not args.dry_run:
            if show.get("scraper_hook") == "tal":
                show_notes_map, entry_links_map = fetch_rss_show_notes_and_links_map(
                    show.get("rss_url", ""), show_id=show_id, max_chars=8000
                )
            else:
                show_notes_map = fetch_rss_show_notes_map(show.get("rss_url", ""), show_id=show_id, max_chars=8000)

        for ep_meta, ep_file, ep_data in candidates:
            total_attempted += 1
            guid = ep_data.get("guid", ep_meta.get("guid", ""))
            title = ep_data.get("title", ep_meta.get("title", "Untitled Episode"))
            refs = ep_data.get("references", [])
            show_notes = show_notes_map.get(guid, "")

            log("LINKS", f"--- Candidate: '{title}' ({guid}) ---", show_id=show_id)
            log(
                "LINKS",
                f"  File: {ep_file.name} | References: {len(refs)} | Hit RSS Show Notes: {bool(show_notes)}",
                show_id=show_id,
            )

            if args.dry_run:
                log("LINKS", f"[DRY-RUN] Would resolve links for {len(refs)} reference(s) in {ep_file.name}. Skipped.", show_id=show_id)
                continue

            try:
                if show.get("scraper_hook") == "tal":
                    from pipeline.hooks_tal import fetch_tal_show_notes_by_episode_meta
                    tal_notes = fetch_tal_show_notes_by_episode_meta(
                        ep_data, show_id=show_id, entry_link=entry_links_map.get(guid, "")
                    )
                    if tal_notes:
                        show_notes = f"{tal_notes}\n\n{show_notes}".strip() if show_notes else tal_notes

                resolved_refs = resolve_references_links(
                    refs,
                    show_notes=show_notes,
                    show_id=show_id,
                )

                # Update ONLY the 'links' field in-place on each existing ReferenceItem
                for orig_ref, res_ref in zip(ep_data["references"], resolved_refs):
                    orig_ref["links"] = res_ref.get("links", [])

                tmp_ep = ep_file.with_suffix(".json.tmp")
                with open(tmp_ep, "w", encoding="utf-8") as f:
                    json.dump(ep_data, f, ensure_ascii=False, indent=2)
                os.replace(tmp_ep, ep_file)

                link_count = sum(len(r.get("links", [])) for r in ep_data["references"])
                log("LINKS", f"Saved {ep_file.name} ({len(refs)} references, {link_count} total links).", show_id=show_id)
            except Exception as e:
                total_failed += 1
                log("ERROR", f"Failed to enrich links for episode '{title}' ({guid}): {e}", show_id=show_id)

    if total_attempted > 0 and total_failed == total_attempted and not args.dry_run:
        log("ERROR", f"All {total_attempted} attempted link-enrichment episode(s) failed in this run.")
        sys.exit(1)

    log("LINKS", f"Enrich-links process finished. Attempted: {total_attempted}, Failed: {total_failed}, Skipped: {total_skipped}.")


def _clamp_episode_timestamps(ep_data: dict, duration_sec: int) -> None:
    """Clamp all timestamp fields in an episode record into [0, duration_sec] while preserving ordering."""
    for seg in ep_data.get("transcript", []):
        if isinstance(seg, dict) and isinstance(seg.get("start_sec"), int):
            seg["start_sec"] = max(0, min(seg["start_sec"], duration_sec))
    for key in ("highlights", "vocab_notes"):
        items = ep_data.get(key, [])
        for item in items:
            if isinstance(item, dict) and isinstance(item.get("start_sec"), int):
                item["start_sec"] = max(0, min(item["start_sec"], duration_sec))
        items.sort(key=lambda x: x.get("start_sec", 0) if isinstance(x, dict) else 0)
    refs = ep_data.get("references", [])
    for ref in refs:
        if isinstance(ref, dict) and isinstance(ref.get("start_sec"), int):
            ref["start_sec"] = max(0, min(ref["start_sec"], duration_sec))
    refs.sort(key=lambda x: (x.get("start_sec") is None, x.get("start_sec") or 0) if isinstance(x, dict) else (True, 0))


def _realign_episode_data_with_asr(
    show_id: str,
    ep_data: dict,
    local_audio: Path,
    new_duration_sec: int,
) -> tuple[bool, Optional[dict]]:
    """Run fresh local faster-whisper ASR alignment against a newly downloaded MP3 and mutate ep_data in-place.

    Uses force_asr=True so stale cached .words.json from the previous audio file is never reused.
    Returns (success, stats_or_None).
    """
    import realign_timeline

    asr_args = argparse.Namespace(
        asr_model=get_tal_asr_model(),
        asr_device=get_tal_asr_device(),
        force_asr=True,
    )
    asr_data = realign_timeline.get_asr_words(show_id, ep_data, asr_args, local_audio=local_audio)
    words = asr_data.get("words") or []
    if not words:
        log("WARN", f"[AUDIO-REPAIR] ASR produced 0 words for '{ep_data.get('title', '')}'.", show_id=show_id)
        return False, None

    ref_tokens, ref_times = realign_timeline.reference_from_asr_words(words)
    new_starts, stats = realign_timeline.compute_new_starts(
        ep_data.get("transcript", []),
        ref_tokens,
        ref_times,
        new_duration_sec,
    )
    log(
        "AUDIO-REPAIR",
        f"[asr] {str(ep_data.get('title', ''))[:44]} | seg={stats['segments']} anchors={stats['anchors']} "
        f"({stats['anchors_per_100_words']}/100w) | shift median={stats['median_shift']}s "
        f"p90={stats['p90_shift']}s max={stats['max_shift']}s",
        show_id=show_id,
    )
    if stats["anchors_per_100_words"] < realign_timeline.MIN_ANCHORS_PER_100_WORDS:
        log(
            "ERROR",
            f"[AUDIO-REPAIR] Too few ASR anchors ({stats['anchors_per_100_words']}/100w < "
            f"{realign_timeline.MIN_ANCHORS_PER_100_WORDS}); refusing to apply timeline.",
            show_id=show_id,
        )
        return False, stats

    realign_timeline.apply_new_timeline(ep_data, new_starts)
    return True, stats


def repair_tal_broken_audio_urls(
    show: dict,
    feed_entries: Optional[list] = None,
    dry_run: bool = False,
    limit: int = 0,
    duration_realign_tolerance_sec: int = 5,
) -> tuple[int, int, int]:
    """Audit existing TAL episodes for broken (404/410/HTML) audio_url and auto-repair them.

    For each dead URL:
      1. Resolve the latest live ad-free archive MP3 URL from the official TAL episode page.
      2. Verify the replacement URL responds HTTP 200/206 with non-HTML content.
      3. Download the replacement MP3, measure exact duration_sec via ffprobe, and realign
         transcript/highlights/vocab_notes/references via fresh local ASR (force_asr=True).
      4. Atomically update episodes/<safe_guid>.json, index.json, and shows.json.

    Returns:
        (repaired_count, broken_found, failed_count)
    """
    if show.get("scraper_hook") != "tal":
        return 0, 0, 0

    from pipeline.hooks_tal import (
        extract_tal_episode_number,
        is_audio_url_broken,
        is_audio_url_healthy,
        probe_audio_url_status,
        resolve_live_tal_archive_url,
    )

    show_id = show["id"]
    show_dir = DOCS_DATA_DIR / show_id
    index_file = show_dir / "index.json"
    if not index_file.exists():
        log("AUDIO-REPAIR", f"No index.json found at {index_file}. Skipping audio health check.", show_id=show_id)
        return 0, 0, 0

    try:
        with open(index_file, "r", encoding="utf-8") as f:
            index_data = json.load(f)
    except Exception as e:
        log("ERROR", f"[AUDIO-REPAIR] Failed to read {index_file}: {e}", show_id=show_id)
        return 0, 0, 1

    episodes = index_data.get("episodes", [])
    if not episodes:
        return 0, 0, 0

    log("AUDIO-REPAIR", f"Checking audio URL health for {len(episodes)} existing TAL episode(s)...", show_id=show_id)

    broken_entries: list[tuple[dict, Optional[int], str]] = []
    for ep_meta in episodes:
        audio_url = str(ep_meta.get("audio_url") or "").strip()
        if not audio_url:
            continue
        status, ctype = probe_audio_url_status(audio_url)
        if is_audio_url_broken(status, ctype):
            broken_entries.append((ep_meta, status, ctype))
            log(
                "WARN",
                f"[AUDIO-REPAIR] Broken audio detected for '{ep_meta.get('title', 'Unknown')}': "
                f"HTTP {status} ({ctype or 'unknown'}) at {audio_url}",
                show_id=show_id,
            )
        elif status is None:
            log(
                "WARN",
                f"[AUDIO-REPAIR] Network error probing '{ep_meta.get('title', 'Unknown')}' ({audio_url}); skipping.",
                show_id=show_id,
            )
        elif not is_audio_url_healthy(status, ctype):
            log(
                "WARN",
                f"[AUDIO-REPAIR] Transient HTTP {status} probing '{ep_meta.get('title', 'Unknown')}' ({audio_url}); skipping.",
                show_id=show_id,
            )

    broken_found = len(broken_entries)
    if broken_found == 0:
        log("AUDIO-REPAIR", f"All {len(episodes)} TAL episode audio URL(s) passed health check.", show_id=show_id)
        return 0, 0, 0

    # Lazy-build RSS slug link lookup maps only when at least one broken URL is found
    rss_links_by_guid: dict[str, str] = {}
    rss_links_by_ep_num: dict[int, str] = {}
    entries_for_map = feed_entries
    if entries_for_map is None and show.get("rss_url"):
        try:
            feed = fetch_rss(show["rss_url"], show_id=show_id)
            entries_for_map = feed.entries
        except Exception as e:
            log("WARN", f"[AUDIO-REPAIR] Could not fetch RSS for slug lookup ({e}); will use transcript fallback.", show_id=show_id)
            entries_for_map = []

    for entry in entries_for_map or []:
        link = str(entry.get("link") or "").strip()
        if not link.startswith(("http://", "https://")):
            continue
        eguid = get_entry_guid(entry)
        if eguid:
            rss_links_by_guid[eguid] = link
        ep_num = extract_tal_episode_number(title=str(entry.get("title") or ""), link=link)
        if ep_num is not None and ep_num not in rss_links_by_ep_num:
            rss_links_by_ep_num[ep_num] = link

    target_broken = broken_entries[:limit] if limit > 0 else broken_entries
    repaired_count = 0
    failed_count = 0

    for ep_meta, old_status, _ in target_broken:
        guid = str(ep_meta.get("guid") or "").strip()
        title = str(ep_meta.get("title") or "Untitled Episode").strip()
        old_url = str(ep_meta.get("audio_url") or "").strip()
        safe_guid = make_safe_guid(guid)
        ep_file_rel = ep_meta.get("file") or f"episodes/{safe_guid}.json"
        ep_file = show_dir / ep_file_rel

        if not ep_file.exists():
            log("ERROR", f"[AUDIO-REPAIR] Episode file missing at {ep_file}; cannot repair '{title}'.", show_id=show_id)
            failed_count += 1
            continue

        new_url = resolve_live_tal_archive_url(
            ep_meta,
            rss_links_by_guid=rss_links_by_guid,
            rss_links_by_ep_num=rss_links_by_ep_num,
            show_id=show_id,
        )
        if not new_url:
            log("ERROR", f"[AUDIO-REPAIR] Could not resolve live archive URL for '{title}' ({guid}).", show_id=show_id)
            failed_count += 1
            continue
        if new_url == old_url:
            log("WARN", f"[AUDIO-REPAIR] Official page still points to dead URL {new_url} for '{title}'; skipping.", show_id=show_id)
            failed_count += 1
            continue

        new_status, new_ctype = probe_audio_url_status(new_url)
        if not is_audio_url_healthy(new_status, new_ctype):
            log(
                "ERROR",
                f"[AUDIO-REPAIR] Replacement URL for '{title}' is not healthy "
                f"(HTTP {new_status}, {new_ctype or 'unknown'}): {new_url}",
                show_id=show_id,
            )
            failed_count += 1
            continue

        log(
            "AUDIO-REPAIR",
            f"Found healthy replacement for '{title}' (was HTTP {old_status}): {old_url} -> {new_url}",
            show_id=show_id,
        )
        if dry_run:
            log("AUDIO-REPAIR", f"[DRY-RUN] Would download, probe duration, realign, and save '{title}'.", show_id=show_id)
            continue

        temp_dir = None
        try:
            with open(ep_file, "r", encoding="utf-8") as f:
                ep_data = json.load(f)

            old_duration_sec = int(ep_data.get("duration_sec") or 0)
            temp_dir = Path(tempfile.mkdtemp(prefix=f"{show_id}_repair_"))
            local_audio = temp_dir / "repaired.mp3"
            download_audio_file(new_url, local_audio, show_id=show_id)
            new_duration_sec = get_audio_duration_sec(local_audio, show_id=show_id)
            dur_delta = new_duration_sec - old_duration_sec

            log(
                "AUDIO-REPAIR",
                f"Probed replacement audio for '{title}': duration {old_duration_sec}s -> {new_duration_sec}s "
                f"(delta={dur_delta:+d}s).",
                show_id=show_id,
            )

            ep_data["audio_url"] = new_url
            ep_data["duration_sec"] = new_duration_sec

            aligned = False
            if get_tal_asr_enabled() and ep_data.get("transcript"):
                try:
                    aligned, _ = _realign_episode_data_with_asr(
                        show_id=show_id,
                        ep_data=ep_data,
                        local_audio=local_audio,
                        new_duration_sec=new_duration_sec,
                    )
                except Exception as asr_err:
                    log("WARN", f"[AUDIO-REPAIR] ASR timeline realignment failed for '{title}': {asr_err}", show_id=show_id)
                    aligned = False

            if not aligned:
                if abs(dur_delta) > duration_realign_tolerance_sec:
                    log(
                        "ERROR",
                        f"[AUDIO-REPAIR] Refusing to save '{title}': audio duration changed by {dur_delta:+d}s "
                        f"(> {duration_realign_tolerance_sec}s) and ASR timeline realignment did not succeed.",
                        show_id=show_id,
                    )
                    failed_count += 1
                    continue
                _clamp_episode_timestamps(ep_data, new_duration_sec)
                log(
                    "AUDIO-REPAIR",
                    f"Duration delta ({dur_delta:+d}s) within tolerance; updated audio_url and clamped timestamps for '{title}'.",
                    show_id=show_id,
                )

            atomic_save_episode(show, ep_data)
            repaired_count += 1
            log(
                "AUDIO-REPAIR",
                f"Successfully repaired '{title}' ({guid}) -> {new_url} (duration={new_duration_sec}s, asr_realigned={aligned}).",
                show_id=show_id,
            )
        except Exception as e:
            failed_count += 1
            log("ERROR", f"[AUDIO-REPAIR] Failed repairing '{title}' ({guid}): {e}", show_id=show_id)
        finally:
            if temp_dir and temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)

    log(
        "AUDIO-REPAIR",
        f"TAL audio repair summary: broken={broken_found}, repaired={repaired_count}, failed={failed_count}.",
        show_id=show_id,
    )
    return repaired_count, broken_found, failed_count


def run_repair_audio_pipeline(args, config: dict) -> None:
    """[REPAIR-AUDIO] Zero-API standalone audio URL audit & self-healing for TAL episodes."""
    all_shows = config.get("shows", [])
    valid_show_ids = {s["id"] for s in all_shows}

    if args.show != "all" and args.show not in valid_show_ids:
        log("ERROR", f"Unknown show_id: '{args.show}'. Valid configured shows: {sorted(list(valid_show_ids))}")
        sys.exit(1)

    if args.show == "all":
        target_shows = [s for s in all_shows if s.get("enabled", True)]
    else:
        target_shows = [s for s in all_shows if s["id"] == args.show]

    tal_shows = [s for s in target_shows if s.get("scraper_hook") == "tal"]
    if not tal_shows:
        log("AUDIO-REPAIR", "No TAL-hooked shows selected for audio repair. Exiting cleanly.")
        return

    total_repaired = 0
    total_broken = 0
    total_failed = 0
    repair_limit = args.limit if getattr(args, "limit", 0) and args.limit > 0 else 0

    for show in tal_shows:
        repaired, broken, failed = repair_tal_broken_audio_urls(
            show=show,
            feed_entries=None,
            dry_run=bool(getattr(args, "dry_run", False)),
            limit=repair_limit,
        )
        total_repaired += repaired
        total_broken += broken
        total_failed += failed

    log(
        "AUDIO-REPAIR",
        f"Standalone audio repair finished. Broken: {total_broken}, Repaired: {total_repaired}, Failed: {total_failed}.",
    )
    if total_broken > 0 and total_failed == total_broken and not getattr(args, "dry_run", False):
        log("ERROR", f"All {total_failed} broken audio repair attempt(s) failed.")
        sys.exit(1)


def run_main_pipeline(args, config: dict, target_shows: list[dict]) -> tuple[int, int]:
    """Execute main episode fetching and processing loop across target shows."""
    total_episodes_attempted = 0
    total_episodes_failed = 0

    for show in target_shows:
        show_id = show["id"]
        log("RSS", f"Processing show '{show.get('title')}' ({show_id})...", show_id=show_id)

        try:
            glossary_text = load_glossary_for_show(show)
            feed = fetch_rss(show["rss_url"], show_id=show_id)

            if show.get("scraper_hook") == "tal":
                try:
                    repair_tal_broken_audio_urls(
                        show=show,
                        feed_entries=feed.entries,
                        dry_run=bool(getattr(args, "dry_run", False)),
                    )
                except Exception as repair_err:
                    log(
                        "WARN",
                        f"[AUDIO-REPAIR] Non-fatal error during TAL audio health check: {repair_err}",
                        show_id=show_id,
                    )

            episodes_to_process = filter_new_episodes(
                feed.entries,
                show=show,
                limit=args.limit,
                max_age_days=args.max_age_days,
            )
        except Exception as e:
            total_episodes_attempted += 1
            total_episodes_failed += 1
            log("ERROR", f"Show '{show.get('title')}' ({show_id}) failed during RSS/filter stage: {e}", show_id=show_id)
            continue

        if not episodes_to_process:
            log("FILTER", f"No new episodes to process for '{show.get('title')}'.", show_id=show_id)
            continue

        log("FILTER", f"Loaded glossary for '{show_id}' ({len(glossary_text)} characters).", show_id=show_id)

        for entry in episodes_to_process:
            total_episodes_attempted += 1
            try:
                status = process_episode(entry, args, show, glossary_text)
                if status == "deferred":
                    total_episodes_attempted -= 1
            except Exception as e:
                total_episodes_failed += 1
                log("ERROR", f"Episode '{entry.get('title', 'Unknown')}' processing failed: {e}", show_id=show_id)

    return total_episodes_attempted, total_episodes_failed
