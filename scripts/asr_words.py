#!/usr/bin/env python3
"""Standalone local word-timestamp ASR helper (faster-whisper). Zero cloud API.

Runs inside an isolated venv (see scripts/realign_timeline.py --help) so that the main
pipeline environment stays free of heavy ML dependencies. It only needs to produce
approximately-correct words with accurate timestamps; text accuracy is not critical because
the result is only used as a timing reference for fuzzy alignment.

Usage:
    python asr_words.py --audio episode.mp3 --out episode.words.json [--model base.en] [--device auto]
"""

import argparse
import json
import os
import site
import sys
import time

_DLL_DIR_HANDLES = []


def _register_windows_cuda_dlls() -> None:
    """Expose pip-installed nvidia-cublas-cu12 / nvidia-cudnn-cu12 DLLs to ctranslate2 on Windows."""
    if os.name != "nt":
        return
    roots = list(site.getsitepackages())
    prefix_sp = os.path.join(sys.prefix, "Lib", "site-packages")
    if prefix_sp not in roots:
        roots.append(prefix_sp)
    seen = set()
    path_parts = os.environ.get("PATH", "").split(os.pathsep)
    added_paths = []
    for sp in roots:
        nv_root = os.path.join(sp, "nvidia")
        if not os.path.isdir(nv_root):
            continue
        for sub in sorted(os.listdir(nv_root)):
            bin_dir = os.path.join(nv_root, sub, "bin")
            norm = os.path.normcase(os.path.abspath(bin_dir))
            if os.path.isdir(bin_dir) and norm not in seen:
                seen.add(norm)
                if hasattr(os, "add_dll_directory"):
                    _DLL_DIR_HANDLES.append(os.add_dll_directory(bin_dir))
                if bin_dir not in path_parts:
                    added_paths.append(bin_dir)
    if added_paths:
        os.environ["PATH"] = os.pathsep.join(added_paths + path_parts)


def _transcribe_once(
    model_path: str,
    audio_path: str,
    device: str,
    compute_type: str,
    threads: int,
    batch_size: int,
):
    from faster_whisper import BatchedInferencePipeline, WhisperModel

    print(
        f"[ASR] loading model={model_path} device={device} compute_type={compute_type} "
        f"batch_size={batch_size} threads={threads}",
        flush=True,
    )
    model = WhisperModel(model_path, device=device, compute_type=compute_type, cpu_threads=threads)

    t0 = time.time()
    if batch_size > 0:
        pipeline = BatchedInferencePipeline(model=model)
        segments, info = pipeline.transcribe(
            audio_path,
            batch_size=batch_size,
            language="en",
            word_timestamps=True,
            vad_filter=True,
            beam_size=1,
            condition_on_previous_text=False,
        )
    else:
        segments, info = model.transcribe(
            audio_path,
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

    elapsed = round(time.time() - t0, 1)
    return words, round(total, 2), elapsed


def main() -> None:
    parser = argparse.ArgumentParser(description="Local faster-whisper word-timestamp extractor.")
    parser.add_argument("--audio", required=True, help="Input audio file (mp3/wav/...)")
    parser.add_argument("--out", required=True, help="Output JSON path")
    parser.add_argument("--model", default="base.en", help="faster-whisper model name or local dir (default: base.en)")
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"], help="Inference device (default: auto)")
    parser.add_argument("--compute-type", default="", help="Override compute type (default: float16 on cuda, int8 on cpu)")
    parser.add_argument("--batch-size", type=int, default=-1, help="BatchedInferencePipeline size (-1=auto: 8 on cuda, 0 on cpu)")
    parser.add_argument("--threads", type=int, default=0, help="CPU threads (0 = all cores)")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    _register_windows_cuda_dlls()

    import ctranslate2

    threads = args.threads or (os.cpu_count() or 4)
    has_cuda = False
    try:
        has_cuda = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        has_cuda = False

    if args.device == "auto" and has_cuda:
        device = "cuda"
        compute_type = args.compute_type or "float16"
        batch_size = 8 if args.batch_size < 0 else args.batch_size
        try:
            words, total, elapsed = _transcribe_once(args.model, args.audio, device, compute_type, threads, batch_size)
        except Exception as e:
            print(f"[ASR][WARN] CUDA transcription failed ({e}); falling back to CPU int8...", flush=True)
            device = "cpu"
            compute_type = "int8"
            batch_size = 0
            words, total, elapsed = _transcribe_once(args.model, args.audio, device, compute_type, threads, batch_size)
    else:
        device = "cpu" if args.device == "auto" else args.device
        compute_type = args.compute_type or ("float16" if device == "cuda" else "int8")
        batch_size = (8 if device == "cuda" else 0) if args.batch_size < 0 else args.batch_size
        words, total, elapsed = _transcribe_once(args.model, args.audio, device, compute_type, threads, batch_size)

    speed = (total / elapsed) if elapsed > 0 else 0.0
    out = {
        "model": args.model,
        "device": device,
        "compute_type": compute_type,
        "batch_size": batch_size,
        "duration": total,
        "elapsed_sec": elapsed,
        "words": words,
    }
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(tmp, args.out)
    print(f"[ASR] wrote {len(words)} words to {args.out} in {elapsed}s ({speed:.1f}x realtime, device={device})", flush=True)


if __name__ == "__main__":
    main()
