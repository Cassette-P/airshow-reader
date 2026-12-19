#!/usr/bin/env python3
"""Zero-API transcript timeline realignment.

Why this exists: when Channel B transcribes audio via an inline `read_file` / LLM call, the
text and speakers are good but the per-segment `start_sec` drifts (typically early by up to
~30s near the end of each 300s chunk). This tool re-derives accurate `start_sec` values from
an independent, deterministic timing reference and leaves every other field untouched:

  * `--source tal`  : the official thisamericanlife.org transcript (per-paragraph `begin` codes)
  * `--source asr`  : local faster-whisper word timestamps (scripts/asr_words.py, no cloud API)
  * `--source auto` : tal for shows with scraper_hook == "tal", asr otherwise (default)

Algorithm: tokenize our transcript and the reference, find unique n-gram anchors with a
hierarchical patience-diff (unique n-grams -> LIS -> recursively refine gaps), map each segment's
first word through the piecewise-linear anchor map to a reference word, and use that word's time.
`highlights`, `vocab_notes` and `references` timestamps are remapped through the same monotone
old->new segment mapping so they stay glued to the same transcript content.

Examples:
    python scripts/realign_timeline.py --show tal --episodes 899 898 897 896 895 585
    python scripts/realign_timeline.py --show sinica --episodes "Matt Duss" "Ryan Hass" --source asr
    python scripts/realign_timeline.py --show tal --episodes 899 --dry-run
"""

import argparse
import bisect
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Optional

from bs4 import BeautifulSoup
import requests

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from pipeline.audio import download_audio_file
from pipeline.config import DEFAULT_HEADERS, DOCS_DATA_DIR, PROJECT_ROOT, load_podcasts_config, log
from pipeline.storage import make_safe_guid
from validate_data import run_validation

ASR_DIR = PROJECT_ROOT / ".cache" / "asr"
TAL_TRANSCRIPT_URL = "https://www.thisamericanlife.org/{ep_num}/transcript"
TAL_MAX_WORDS_PER_SEC_FLOOR = 1.8  # used to cap interpolated paragraph duration (music gaps)
MIN_ANCHORS_PER_100_WORDS = 5.0

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


# --------------------------------------------------------------------------- tokenization & anchors


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric word tokens (apostrophes kept inside words)."""
    t = str(text or "").lower().replace("\u2019", "'").replace("\u2018", "'")
    return _TOKEN_RE.findall(t)


def _lis(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Longest strictly-increasing subsequence on the second element (pairs sorted by first)."""
    tail_vals: list[int] = []
    tail_idx: list[int] = []
    prev = [-1] * len(pairs)
    for i, (_, r) in enumerate(pairs):
        pos = bisect.bisect_left(tail_vals, r)
        if pos == len(tail_vals):
            tail_vals.append(r)
            tail_idx.append(i)
        else:
            tail_vals[pos] = r
            tail_idx[pos] = i
        prev[i] = tail_idx[pos - 1] if pos > 0 else -1
    out: list[tuple[int, int]] = []
    k = tail_idx[-1] if tail_idx else -1
    while k != -1:
        out.append(pairs[k])
        k = prev[k]
    return out[::-1]


def _unique_gram_anchors(
    ours: list[str], refs: list[str], o_lo: int, o_hi: int, r_lo: int, r_hi: int, n: int
) -> list[tuple[int, int]]:
    og: dict[tuple, list[int]] = {}
    for i in range(o_lo, o_hi - n + 1):
        og.setdefault(tuple(ours[i : i + n]), []).append(i)
    rg: dict[tuple, list[int]] = {}
    for j in range(r_lo, r_hi - n + 1):
        rg.setdefault(tuple(refs[j : j + n]), []).append(j)
    pairs = [(pos[0], rg[g][0]) for g, pos in og.items() if len(pos) == 1 and len(rg.get(g, ())) == 1]
    pairs.sort()
    return _lis(pairs)


def find_anchors(ours: list[str], refs: list[str]) -> list[tuple[int, int]]:
    """Hierarchical patience-diff anchors [(our_token_idx, ref_token_idx)], strictly monotone."""
    if not ours or not refs:
        return []
    anchors = _unique_gram_anchors(ours, refs, 0, len(ours), 0, len(refs), 4)
    for n in (3, 2):
        bounds = [(-1, -1)] + anchors + [(len(ours), len(refs))]
        merged: list[tuple[int, int]] = []
        for k in range(len(bounds) - 1):
            (po, pr), (no, nr) = bounds[k], bounds[k + 1]
            if k > 0:
                merged.append(bounds[k])
            o_lo, o_hi, r_lo, r_hi = po + 1, no, pr + 1, nr
            if o_hi - o_lo >= 8 and r_hi - r_lo >= 8:
                merged.extend(_unique_gram_anchors(ours, refs, o_lo, o_hi, r_lo, r_hi, n))
        anchors = sorted(set(merged))
        # re-assert strict monotonicity defensively
        clean: list[tuple[int, int]] = []
        for o, r in anchors:
            if not clean or (o > clean[-1][0] and r > clean[-1][1]):
                clean.append((o, r))
        anchors = clean
    return anchors


def map_our_to_ref_index(anchors: list[tuple[int, int]], our_idx: int, ref_len: int) -> float:
    """Piecewise-linear map of an index in our token stream to the reference token stream."""
    if not anchors:
        return float(min(max(our_idx, 0), ref_len - 1))
    o_list = [a[0] for a in anchors]
    pos = bisect.bisect_right(o_list, our_idx)
    if pos == 0:
        o0, r0 = anchors[0]
        return float(max(0, r0 - (o0 - our_idx)))
    if pos == len(anchors):
        o1, r1 = anchors[-1]
        return float(min(ref_len - 1, r1 + (our_idx - o1)))
    (oa, ra), (ob, rb) = anchors[pos - 1], anchors[pos]
    if ob == oa:
        return float(ra)
    return ra + (rb - ra) * (our_idx - oa) / (ob - oa)


# --------------------------------------------------------------------------- reference builders


def reference_from_asr_words(words: list) -> tuple[list[str], list[float]]:
    tokens: list[str] = []
    times: list[float] = []
    for w in words:
        for tok in tokenize(w[0]):
            tokens.append(tok)
            times.append(float(w[1]))
    return tokens, times


def reference_from_timed_paragraphs(
    paragraphs: list[tuple[float, str]], duration_sec: float
) -> tuple[list[str], list[float]]:
    """Official paragraphs (begin_sec, text) -> per-word interpolated times."""
    tokens: list[str] = []
    times: list[float] = []
    paragraphs = sorted(paragraphs, key=lambda x: x[0])
    for i, (begin, text) in enumerate(paragraphs):
        toks = tokenize(text)
        if not toks:
            continue
        next_begin = paragraphs[i + 1][0] if i + 1 < len(paragraphs) else float(duration_sec)
        span = max(0.0, next_begin - begin)
        span = min(span, len(toks) / TAL_MAX_WORDS_PER_SEC_FLOOR)
        for j, tok in enumerate(toks):
            tokens.append(tok)
            times.append(begin + span * (j / len(toks)))
    return tokens, times


def parse_clock(value: str) -> float:
    parts = str(value).strip().split(":")
    secs = 0.0
    for p in parts:
        secs = secs * 60 + float(p)
    return secs


def fetch_tal_official_paragraphs(ep_num: int) -> list[tuple[float, str]]:
    resp = requests.get(TAL_TRANSCRIPT_URL.format(ep_num=ep_num), headers=DEFAULT_HEADERS, timeout=25)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "html.parser")
    out: list[tuple[float, str]] = []
    for el in soup.find_all(True):
        begin = el.get("begin") or el.get("data-begin")
        if not begin:
            continue
        text = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
        if text:
            try:
                out.append((parse_clock(begin), text))
            except ValueError:
                continue
    # nested duplicates (container + child both carrying `begin`) -> keep the smallest elements only
    dedup: list[tuple[float, str]] = []
    seen: set[tuple[float, str]] = set()
    for item in out:
        if item not in seen:
            seen.add(item)
            dedup.append(item)
    return dedup


def resolve_asr_python() -> Path:
    env = os.environ.get("ASR_PYTHON", "").strip()
    candidates = [Path(env)] if env else []
    candidates += [
        PROJECT_ROOT / ".cache" / "asr_venv" / "Scripts" / "python.exe",
        PROJECT_ROOT / ".cache" / "asr_venv" / "bin" / "python",
    ]
    for c in candidates:
        if c.exists():
            return c
    if importlib.util.find_spec("faster_whisper") is not None:
        return Path(sys.executable)
    raise RuntimeError(
        "ASR python not found. Create it once:\n"
        "  python3.9+ -m venv .cache/asr_venv && .cache/asr_venv/Scripts/python -m pip install faster-whisper\n"
        "or install faster-whisper in the current interpreter, or set ASR_PYTHON."
    )


def ensure_local_model(model_name: str) -> str:
    """Return a local faster-whisper model directory, downloading it with the main interpreter's `requests`.

    The isolated ASR venv may run an older Python whose SSL stack cannot talk to some corporate proxies,
    so model files are fetched here (plain HTTPS GET) and passed to faster-whisper as a local path.
    A path that already exists is returned untouched.
    """
    if Path(model_name).exists():
        return str(Path(model_name))
    repo = f"Systran/faster-whisper-{model_name}"
    target = PROJECT_ROOT / ".cache" / "asr_models" / model_name
    marker = target / ".complete"
    if marker.exists():
        return str(target)
    target.mkdir(parents=True, exist_ok=True)
    info = requests.get(f"https://huggingface.co/api/models/{repo}", timeout=30)
    info.raise_for_status()
    files = [s["rfilename"] for s in info.json().get("siblings", []) if s["rfilename"] not in (".gitattributes", "README.md")]
    if not files:
        raise RuntimeError(f"No model files listed for {repo}")
    for name in files:
        dest = target / name
        if dest.exists() and dest.stat().st_size > 0:
            continue
        log("ASR", f"Downloading model file {repo}/{name} ...")
        tmp = dest.with_name(dest.name + ".part")
        with requests.get(f"https://huggingface.co/{repo}/resolve/main/{name}", stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1024 * 1024):
                    if chunk:
                        f.write(chunk)
        os.replace(tmp, dest)
    marker.write_text("ok", encoding="utf-8")
    return str(target)


def get_asr_words(show_id: str, ep: dict, args, local_audio: Optional[Path] = None) -> dict:
    """Return ASR words for an episode, reusing cache; optionally reuse an already-downloaded local audio file."""
    ASR_DIR.mkdir(parents=True, exist_ok=True)
    key = f"{show_id}__{make_safe_guid(ep['guid'])}"
    words_path = ASR_DIR / f"{key}.words.json"
    if words_path.exists() and not getattr(args, "force_asr", False):
        log("ASR", f"Reusing cached ASR words {words_path.name}", show_id=show_id)
        return json.loads(words_path.read_text(encoding="utf-8"))

    if local_audio is not None and Path(local_audio).exists():
        audio_path = Path(local_audio)
        owns_audio = False
    else:
        audio_path = ASR_DIR / f"{key}.mp3"
        download_audio_file(ep["audio_url"], audio_path, show_id=show_id)
        owns_audio = True
    model_arg = ensure_local_model(args.asr_model)
    cmd = [
        str(resolve_asr_python()),
        str(_SCRIPTS_DIR / "asr_words.py"),
        "--audio", str(audio_path),
        "--out", str(words_path),
        "--model", model_arg,
        "--device", args.asr_device,
    ]
    log("ASR", f"Running local ASR: {args.asr_model} on {args.asr_device} ...", show_id=show_id)
    try:
        subprocess.run(cmd, check=True)
    finally:
        if owns_audio:
            audio_path.unlink(missing_ok=True)
    return json.loads(words_path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- alignment core


def compute_new_starts(
    transcript: list[dict], ref_tokens: list[str], ref_times: list[float], duration_sec: int
) -> tuple[list[int], dict]:
    our_tokens: list[str] = []
    first_idx: list[int] = []
    for seg in transcript:
        first_idx.append(len(our_tokens))
        our_tokens.extend(tokenize(seg.get("en", "")))

    anchors = find_anchors(our_tokens, ref_tokens)
    per100 = (len(anchors) * 100.0 / len(our_tokens)) if our_tokens else 0.0
    new_starts: list[int] = []
    prev = 0
    for idx in first_idx:
        r = map_our_to_ref_index(anchors, idx, len(ref_tokens))
        t = ref_times[min(max(int(round(r)), 0), len(ref_times) - 1)]
        s = int(max(prev, min(int(t), duration_sec)))
        prev = s
        new_starts.append(s)

    shifts = sorted(abs(n - o["start_sec"]) for n, o in zip(new_starts, transcript))
    stats = {
        "segments": len(transcript),
        "our_words": len(our_tokens),
        "ref_words": len(ref_tokens),
        "anchors": len(anchors),
        "anchors_per_100_words": round(per100, 1),
        "median_shift": shifts[len(shifts) // 2] if shifts else 0,
        "p90_shift": shifts[int(len(shifts) * 0.9)] if shifts else 0,
        "max_shift": shifts[-1] if shifts else 0,
    }
    return new_starts, stats


def make_time_mapper(old_starts: list[int], new_starts: list[int], duration_sec: int):
    """Monotone piecewise-linear old->new time map built from segment knots."""
    knots: list[tuple[float, float]] = []
    for o, n in sorted(zip(old_starts, new_starts)):
        if not knots or o > knots[-1][0]:
            knots.append((float(o), float(n)))
    if not knots:
        return lambda t: t
    xs = [k[0] for k in knots]

    def mapper(t: float) -> int:
        if t <= xs[0]:
            v = t + (knots[0][1] - knots[0][0])
        elif t >= xs[-1]:
            v = t + (knots[-1][1] - knots[-1][0])
        else:
            pos = bisect.bisect_right(xs, t)
            (xa, ya), (xb, yb) = knots[pos - 1], knots[pos]
            v = ya + (yb - ya) * (t - xa) / (xb - xa)
        return int(max(0, min(round(v), duration_sec)))

    return mapper


def apply_new_timeline(ep_data: dict, new_starts: list[int]) -> None:
    transcript = ep_data["transcript"]
    duration = int(ep_data["duration_sec"])
    mapper = make_time_mapper([s["start_sec"] for s in transcript], new_starts, duration)

    for item in ep_data.get("highlights", []):
        item["start_sec"] = mapper(item["start_sec"])
    for item in ep_data.get("vocab_notes", []):
        item["start_sec"] = mapper(item["start_sec"])
    for item in ep_data.get("references", []):
        if item.get("start_sec") is not None:
            item["start_sec"] = mapper(item["start_sec"])
    for seg, ns in zip(transcript, new_starts):
        seg["start_sec"] = ns

    # keep list orderings contractually sorted (monotone map preserves; this guards ties/rounding)
    ep_data.get("highlights", []).sort(key=lambda x: x["start_sec"])
    ep_data.get("vocab_notes", []).sort(key=lambda x: x["start_sec"])
    refs = ep_data.get("references", [])
    refs.sort(key=lambda x: (x.get("start_sec") is None, x.get("start_sec") or 0))


# --------------------------------------------------------------------------- CLI plumbing


def resolve_episodes(show_id: str, queries: list[str]) -> list[dict]:
    index_file = DOCS_DATA_DIR / show_id / "index.json"
    episodes = json.loads(index_file.read_text(encoding="utf-8")).get("episodes", [])
    picked: list[dict] = []
    for q in queries:
        ql = q.lower().strip()
        matches = []
        for ep in episodes:
            title = ep.get("title", "")
            guid = ep.get("guid", "")
            if (
                ql == guid.lower()
                or ql == make_safe_guid(guid).lower()
                or re.match(rf"^\s*{re.escape(ql)}\s*:", title.lower())
                or ql in title.lower()
                or ql in guid.lower()
            ):
                matches.append(ep)
        if len(matches) != 1:
            raise SystemExit(f"[{show_id}] query '{q}' matched {len(matches)} episodes; be more specific.")
        if matches[0] not in picked:
            picked.append(matches[0])
    return picked


def realign_one(show: dict, ep_meta: dict, args, local_audio: Optional[Path] = None) -> bool:
    show_id = show["id"]
    ep_path = DOCS_DATA_DIR / show_id / ep_meta["file"]
    ep = json.loads(ep_path.read_text(encoding="utf-8"))
    duration = int(ep["duration_sec"])
    source = args.source
    if source == "auto":
        source = "tal" if show.get("scraper_hook") == "tal" else "asr"

    if source == "tal":
        m = re.match(r"^\s*(\d+)\s*:", ep["title"])
        if not m:
            log("WARN", f"Cannot determine TAL episode number from '{ep['title']}'; skipping.", show_id=show_id)
            return False
        paras = fetch_tal_official_paragraphs(int(m.group(1)))
        if not paras:
            log("WARN", f"No timed paragraphs found on official transcript for '{ep['title']}'.", show_id=show_id)
            return False
        ref_tokens, ref_times = reference_from_timed_paragraphs(paras, duration)
    else:
        data = get_asr_words(show_id, ep, args, local_audio=local_audio)
        asr_dur = float(data.get("duration", 0))
        if asr_dur and abs(asr_dur - duration) > 3:
            log("WARN", f"ASR audio duration {asr_dur:.1f}s differs from stored {duration}s (DAI?).", show_id=show_id)
        ref_tokens, ref_times = reference_from_asr_words(data["words"])

    new_starts, st = compute_new_starts(ep["transcript"], ref_tokens, ref_times, duration)
    log(
        "REALIGN",
        f"[{source}] {ep['title'][:44]} | seg={st['segments']} anchors={st['anchors']} "
        f"({st['anchors_per_100_words']}/100w) | shift median={st['median_shift']}s p90={st['p90_shift']}s max={st['max_shift']}s",
        show_id=show_id,
    )
    if st["anchors_per_100_words"] < MIN_ANCHORS_PER_100_WORDS:
        log("ERROR", f"Too few anchors ({st['anchors_per_100_words']}/100w); refusing to rewrite '{ep['title']}'.", show_id=show_id)
        return False
    if args.dry_run:
        return True

    apply_new_timeline(ep, new_starts)
    tmp = ep_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ep, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ep_path)
    return True


def realign_saved_episode(
    show: dict, guid: str, safe_guid: str, local_audio: Optional[Path] = None, source: str = "auto",
    asr_model: str = "base.en", asr_device: Optional[str] = None, force_asr: bool = False,
) -> bool:
    """Programmatic entry point used by agent_prep.finalize and audio repair. Never raises on missing optional tooling."""
    args = argparse.Namespace(
        source=source, asr_model=asr_model, asr_device=asr_device or os.environ.get("ASR_DEVICE", "auto"),
        force_asr=force_asr, dry_run=False, skip_validate=True,
    )
    ep_meta = {"guid": guid, "file": f"episodes/{safe_guid}.json"}
    try:
        return realign_one(show, ep_meta, args, local_audio=local_audio)
    except Exception as e:  # network / missing ASR venv must not break ingestion
        log("WARN", f"Timeline realign skipped for '{guid}': {e}", show_id=show["id"])
        return False


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Zero-API transcript timeline realignment.")
    p.add_argument("--show", required=True, help="Show ID (airshow | sinica | tal)")
    p.add_argument("--episodes", nargs="+", required=True, help="Episode selectors: TAL number, GUID, or unique title substring")
    p.add_argument("--source", choices=["auto", "tal", "asr"], default="auto")
    p.add_argument("--asr-model", default="base.en", help="faster-whisper model (default: base.en)")
    p.add_argument("--asr-device", default=os.environ.get("ASR_DEVICE", "auto"), choices=["cpu", "cuda", "auto"])
    p.add_argument("--force-asr", action="store_true", help="Ignore cached ASR words and re-run ASR")
    p.add_argument("--dry-run", action="store_true", help="Compute and print stats, do not write files")
    p.add_argument("--skip-validate", action="store_true", help="Skip the final validate_data.py --strict gate")
    return p


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args()
    config = load_podcasts_config()
    show = next((s for s in config.get("shows", []) if s.get("id") == args.show), None)
    if not show:
        raise SystemExit(f"Unknown show '{args.show}'")

    eps = resolve_episodes(args.show, args.episodes)
    ok = 0
    for ep_meta in eps:
        if realign_one(show, ep_meta, args):
            ok += 1
    log("REALIGN", f"Done: {ok}/{len(eps)} episode(s) {'analyzed (dry-run)' if args.dry_run else 'rewritten'}.", show_id=args.show)
    if ok != len(eps):
        sys.exit(1)
    if not args.dry_run and not args.skip_validate:
        sys.exit(run_validation(target_show=args.show, strict=True))


if __name__ == "__main__":
    main()
