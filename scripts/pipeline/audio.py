"""Audio handling: four-tier anti-403 downloader, duration probing, and ffmpeg slicing."""

from pathlib import Path
import re
import subprocess

import requests

from pipeline.config import log

SILENCE_NOISE_DB = -35.0
SILENCE_MIN_DURATION_SEC = 0.35
SILENCE_SEARCH_WINDOW_SEC = 20.0
SILENCE_MIN_TAIL_SEC = 45.0

_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9]+(?:\.[0-9]+)?)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9]+(?:\.[0-9]+)?)")


def download_audio_file(audio_url: str, dest_path: Path, show_id: str = "") -> int:
    """[3. DOWNLOAD_AUDIO] 流式下载 MP3 至系统临时目录（四级策略自动降级）."""
    log("DOWNLOAD", f"Downloading audio from {audio_url}...", show_id=show_id)

    def _cleanup_partial() -> None:
        if dest_path.exists():
            try:
                dest_path.unlink()
            except Exception:
                pass

    def _run_strategy_1():
        headers = {
            "User-Agent": "AppleCoreMedia/1.0.0.21F79 (iPhone; U; CPU OS 17_5 like Mac OS X; en_us)",
            "Accept": "*/*",
        }
        with requests.get(audio_url, headers=headers, stream=True, timeout=180) as resp:
            resp.raise_for_status()
            with open(dest_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)

    def _run_strategy_2():
        headers = {
            "User-Agent": "Overcast/3.0 (+http://overcast.fm/; iOS podcast app)",
            "Accept": "*/*",
        }
        with requests.get(audio_url, headers=headers, stream=True, timeout=180) as resp:
            resp.raise_for_status()
            with open(dest_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)

    def _run_strategy_3():
        from curl_cffi import requests as cffi_requests

        resp = cffi_requests.get(
            audio_url,
            impersonate="chrome",
            stream=True,
            timeout=180,
            allow_redirects=True,
        )
        try:
            resp.raise_for_status()
            with open(dest_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
        finally:
            resp.close()

    def _run_strategy_4():
        subprocess.run(
            [
                "curl",
                "-fSL",
                "--max-time",
                "180",
                "-A",
                "AppleCoreMedia/1.0.0.21F79 (iPhone; U; CPU OS 17_5 like Mac OS X; en_us)",
                "-o",
                str(dest_path),
                audio_url,
            ],
            check=True,
        )

    strategies = [
        ("Strategy 1 (requests + Apple Podcasts UA)", _run_strategy_1),
        ("Strategy 2 (requests + Overcast UA)", _run_strategy_2),
        ("Strategy 3 (curl_cffi impersonate chrome)", _run_strategy_3),
        ("Strategy 4 (system curl fallback)", _run_strategy_4),
    ]

    last_exception = None
    for name, runner in strategies:
        _cleanup_partial()
        log("DOWNLOAD", f"Trying download strategy: {name}...", show_id=show_id)
        try:
            runner()
            if dest_path.exists() and dest_path.stat().st_size > 0:
                downloaded = dest_path.stat().st_size
                size_mb = downloaded / (1024 * 1024)
                log(
                    "DOWNLOAD",
                    f"Audio downloaded successfully via {name} ({size_mb:.2f} MB, {downloaded} bytes).",
                    show_id=show_id,
                )
                return downloaded
            else:
                raise RuntimeError(
                    f"{name} completed but output file is missing or empty."
                )
        except Exception as e:
            last_exception = e
            log("DOWNLOAD", f"{name} failed: {e}", show_id=show_id)
            _cleanup_partial()

    log("ERROR", f"Audio download failed across all strategies: {last_exception}", show_id=show_id)
    if last_exception:
        raise last_exception
    raise RuntimeError("Audio download failed across all strategies.")


def get_audio_duration_sec(audio_path: Path, show_id: str = "") -> int:
    """ffprobe 获取 duration_sec (整数秒)."""
    log("DOWNLOAD", "Probing audio duration with ffprobe...", show_id=show_id)
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        val = res.stdout.strip()
        if val and val != "N/A":
            dur = int(round(float(val)))
            log("DOWNLOAD", f"Audio duration via ffprobe: {dur}s ({dur // 60}m {dur % 60}s).", show_id=show_id)
            return dur
    except Exception as e:
        log("ERROR", f"ffprobe format duration check failed: {e}", show_id=show_id)

    # Fallback to stream duration
    cmd_stream = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    res_stream = subprocess.run(cmd_stream, capture_output=True, text=True, check=True)
    val_stream = res_stream.stdout.strip()
    if val_stream and val_stream != "N/A":
        dur = int(round(float(val_stream)))
        log("DOWNLOAD", f"Audio duration via stream ffprobe: {dur}s ({dur // 60}m {dur % 60}s).", show_id=show_id)
        return dur

    raise RuntimeError(f"Unable to probe duration for {audio_path}")


def parse_silencedetect_stderr(stderr_text: str) -> list[tuple[float, float]]:
    """Parse ffmpeg silencedetect stderr output into (start_sec, end_sec) intervals."""
    intervals: list[tuple[float, float]] = []
    pending_start: float | None = None
    for line in (stderr_text or "").splitlines():
        m_start = _SILENCE_START_RE.search(line)
        if m_start:
            try:
                pending_start = float(m_start.group(1))
            except ValueError:
                pending_start = None
            continue
        m_end = _SILENCE_END_RE.search(line)
        if m_end and pending_start is not None:
            try:
                end_val = float(m_end.group(1))
                if end_val > pending_start:
                    intervals.append((pending_start, end_val))
            except ValueError:
                pass
            pending_start = None
    return intervals


def detect_silence_intervals(
    audio_path: Path,
    noise_db: float = SILENCE_NOISE_DB,
    min_silence_sec: float = SILENCE_MIN_DURATION_SEC,
    show_id: str = "",
) -> list[tuple[float, float]]:
    """Scan audio with ffmpeg silencedetect filter and return (start, end) silence intervals."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i", str(audio_path),
        "-vn",
        "-af", f"silencedetect=noise={noise_db:g}dB:d={min_silence_sec:g}",
        "-f", "null",
        "-",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        if res.returncode != 0:
            log(
                "WARN",
                f"ffmpeg silencedetect exited with code {res.returncode}; falling back to fixed-interval slicing.",
                show_id=show_id,
            )
            return []
        intervals = parse_silencedetect_stderr(res.stderr)
        log(
            "FFMPEG",
            f"Silence scan found {len(intervals)} pause(s) (noise={noise_db:g}dB, min_dur={min_silence_sec:g}s).",
            show_id=show_id,
        )
        return intervals
    except Exception as e:
        log(
            "WARN",
            f"ffmpeg silencedetect failed ({e}); falling back to fixed-interval slicing.",
            show_id=show_id,
        )
        return []


def compute_silence_split_points(
    duration_sec: float,
    chunk_sec: int,
    silence_intervals: list[tuple[float, float]],
    search_window_sec: float = SILENCE_SEARCH_WINDOW_SEC,
    min_tail_sec: float = SILENCE_MIN_TAIL_SEC,
) -> tuple[list[float], int]:
    """Compute silence-snapped split timestamps anchored to k * chunk_sec (zero cumulative drift).

    Returns:
        (split_points, snapped_count) where snapped_count is how many cuts landed on a detected pause.
    """
    if duration_sec <= 0 or chunk_sec <= 0:
        return [], 0

    eff_window = min(float(search_window_sec), float(chunk_sec) * 0.25)
    eff_min_tail = min(float(min_tail_sec), float(chunk_sec) * 0.25)

    if duration_sec <= chunk_sec + eff_min_tail:
        return [], 0

    split_points: list[float] = []
    snapped_count = 0
    k = 1
    while True:
        target = float(k * chunk_sec)
        if target + eff_min_tail >= duration_sec:
            break

        prev_cut = split_points[-1] if split_points else 0.0
        win_lo = max(prev_cut + chunk_sec * 0.5, target - eff_window)
        win_hi = min(duration_sec - eff_min_tail, target + eff_window)

        best_cut: float | None = None
        best_score = float("-inf")
        if win_hi >= win_lo:
            for s_start, s_end in silence_intervals:
                if s_end <= win_lo or s_start >= win_hi:
                    continue
                ov_lo = max(s_start, win_lo)
                ov_hi = min(s_end, win_hi)
                if ov_hi <= ov_lo:
                    continue
                cand_mid = (ov_lo + ov_hi) / 2.0
                dur = s_end - s_start
                # Favor clearly longer pauses while staying close to target anchor
                score = dur - 0.015 * abs(cand_mid - target)
                if score > best_score:
                    best_score = score
                    best_cut = cand_mid

        if best_cut is not None:
            split_points.append(round(best_cut, 3))
            snapped_count += 1
        else:
            split_points.append(round(target, 3))
        k += 1

    return split_points, snapped_count


def chunk_audio(
    audio_path: Path,
    output_dir: Path,
    chunk_sec: int,
    show_id: str = "",
    silence_aware: bool = True,
) -> list[Path]:
    """[4. CHUNK_AUDIO] ffmpeg 转为单声道 64k mp3 并按静音就近切点（或固定 --chunk-sec）切片."""
    output_pattern = output_dir / "chunk_%03d.mp3"

    split_points: list[float] = []
    single_chunk_mode = False
    if silence_aware:
        try:
            duration_sec = get_audio_duration_sec(audio_path, show_id=show_id)
            eff_min_tail = min(float(SILENCE_MIN_TAIL_SEC), float(chunk_sec) * 0.25)
            if duration_sec <= chunk_sec + eff_min_tail:
                single_chunk_mode = True
                log(
                    "FFMPEG",
                    f"Audio duration ({duration_sec}s) fits in a single chunk (chunk_sec={chunk_sec}s, tail_absorb={eff_min_tail:.0f}s).",
                    show_id=show_id,
                )
            else:
                intervals = detect_silence_intervals(audio_path, show_id=show_id)
                split_points, snapped = compute_silence_split_points(
                    duration_sec=float(duration_sec),
                    chunk_sec=chunk_sec,
                    silence_intervals=intervals,
                )
                if split_points:
                    log(
                        "FFMPEG",
                        f"Silence-aware slicing: {len(split_points)} cut(s) ({snapped} snapped to speech pauses, "
                        f"{len(split_points) - snapped} exact anchor fallback).",
                        show_id=show_id,
                    )
        except Exception as e:
            log(
                "WARN",
                f"Silence-aware pre-scan skipped ({e}); using fixed segment_time={chunk_sec}s.",
                show_id=show_id,
            )

    if split_points:
        log(
            "FFMPEG",
            f"Transcoding and slicing audio: mono, 64kbps, silence-aligned segment_times ({len(split_points) + 1} chunks)...",
            show_id=show_id,
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-i", str(audio_path),
            "-vn",
            "-c:a", "libmp3lame",
            "-ac", "1",
            "-b:a", "64k",
            "-f", "segment",
            "-segment_times", ",".join(f"{t:.3f}" for t in split_points),
            "-reset_timestamps", "1",
            str(output_pattern),
        ]
    else:
        seg_time = str(chunk_sec * 2) if single_chunk_mode else str(chunk_sec)
        log("FFMPEG", f"Transcoding and slicing audio: mono, 64kbps, segment_time={seg_time}s...", show_id=show_id)
        cmd = [
            "ffmpeg",
            "-y",
            "-i", str(audio_path),
            "-vn",
            "-c:a", "libmp3lame",
            "-ac", "1",
            "-b:a", "64k",
            "-f", "segment",
            "-segment_time", seg_time,
            "-reset_timestamps", "1",
            str(output_pattern),
        ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as e:
        log("ERROR", f"ffmpeg audio slicing failed: {e.stderr}", show_id=show_id)
        raise

    chunks = sorted(output_dir.glob("chunk_*.mp3"))
    log("FFMPEG", f"Audio slicing completed. Generated {len(chunks)} chunk(s).", show_id=show_id)
    return chunks
