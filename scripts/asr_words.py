#!/usr/bin/env python3
"""Standalone local word-timestamp ASR helper (faster-whisper). Zero cloud API.

Runs inside an isolated venv (see scripts/realign_timeline.py --help) so that the main
pipeline environment stays free of heavy ML dependencies. It only needs to produce
approximately-correct words with accurate timestamps; text accuracy is not critical because
the result is only used as a timing reference for fuzzy alignment.

Usage:
    python asr_words.py --audio episode.mp3 --out episode.words.json [--model base.en]
"""

import argparse
import json
import os
import sys
import time


def main() -> None:
    parser = argparse.ArgumentParser(description="Local faster-whisper word-timestamp extractor.")
    parser.add_argument("--audio", required=True, help="Input audio file (mp3/wav/...)")
    parser.add_argument("--out", required=True, help="Output JSON path")
    parser.add_argument("--model", default="base.en", help="faster-whisper model name (default: base.en)")
    parser.add_argument("--device", default="cpu", choices=["cpu", "cuda", "auto"], help="Inference device (default: cpu)")
    parser.add_argument("--compute-type", default="", help="Override compute type (default: int8 on cpu, float16 on cuda)")
    parser.add_argument("--threads", type=int, default=0, help="CPU threads (0 = all cores)")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from faster_whisper import WhisperModel

    device = args.device
    compute_type = args.compute_type or ("float16" if device == "cuda" else "int8")
    threads = args.threads or (os.cpu_count() or 4)
    print(f"[ASR] loading model={args.model} device={device} compute_type={compute_type} threads={threads}", flush=True)
    model = WhisperModel(args.model, device=device, compute_type=compute_type, cpu_threads=threads)

    t0 = time.time()
    segments, info = model.transcribe(
        args.audio,
        language="en",
        word_timestamps=True,
        vad_filter=True,
        beam_size=1,
        condition_on_previous_text=False,
    )
    total = float(info.duration or 0.0)
    print(f"[ASR] audio duration={total:.1f}s; transcribing...", flush=True)

    words = []
    last_report = 0.0
    for seg in segments:
        for w in (seg.words or []):
            token = (w.word or "").strip()
            if token:
                words.append([token, round(float(w.start), 2), round(float(w.end), 2)])
        if seg.end - last_report >= 300:
            last_report = seg.end
            elapsed = time.time() - t0
            speed = (seg.end / elapsed) if elapsed > 0 else 0.0
            print(f"[ASR] {seg.end:7.0f}s / {total:.0f}s done ({speed:.1f}x realtime, {len(words)} words)", flush=True)

    out = {
        "model": args.model,
        "device": device,
        "duration": round(total, 2),
        "elapsed_sec": round(time.time() - t0, 1),
        "words": words,
    }
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(tmp, args.out)
    print(f"[ASR] wrote {len(words)} words to {args.out} in {out['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
