"""Pipeline configuration, constants, environment variables, model routing, and logging."""

import json
import os
from pathlib import Path
import shutil
import sys
from typing import Optional

# Project root and core configuration paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
PODCASTS_CONFIG_FILE = PROJECT_ROOT / "podcasts.json"
GLOSSARIES_DIR = PROJECT_ROOT / "glossaries"
LEGACY_GLOSSARY_FILE = PROJECT_ROOT / "GLOSSARY.md"

DOCS_DATA_DIR = PROJECT_ROOT / "docs" / "data"
SHOWS_MANIFEST_FILE = DOCS_DATA_DIR / "shows.json"

# Legacy v2 paths (for migration)
LEGACY_V2_INDEX_FILE = DOCS_DATA_DIR / "index.json"
LEGACY_V2_EPISODES_DIR = DOCS_DATA_DIR / "episodes"

# Legacy v1 paths (for migration)
LEGACY_DATA_DIR = PROJECT_ROOT / "data"
LEGACY_EPISODES_FILE = LEGACY_DATA_DIR / "episodes.json"
LEGACY_DOCS_EPISODES_FILE = DOCS_DATA_DIR / "episodes.json"

MODEL_USAGE_STATS: dict[str, dict[str, int]] = {
    "CH-B": {},
    "CH-A": {},
    "ENRICH": {},
}

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36"
    )
}

# Default model pools
DEFAULT_CH_B_POOL = ["gemini-4-hydrogen", "gemini-helium", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
DEFAULT_CH_B_FREE_CASCADE_MODELS = ["gemini-4-hydrogen", "gemini-helium"]
DEFAULT_CH_A_POOL = ["gemini-4-neon", "gemini-4-carbon", "gemini-3.8-flash"]
DEFAULT_ENRICH_POOL = ["gemini-3.8-flash", "gemini-4-hydrogen", "gemini-3.5-flash-lite"]

# Channel B Free Tier & chunking defaults
DEFAULT_CH_B_CHUNK_SEC = 300
DEFAULT_CH_B_FREE_RPM = 5
DEFAULT_CH_B_FREE_RPD = 20

# TAL Cloud Transcript-First & ASR defaults
DEFAULT_TAL_TRANSCRIPT_WAIT_DAYS = 4
DEFAULT_TAL_ASR_MODEL = "base.en"
DEFAULT_TAL_ASR_DEVICE = "auto"


def get_env_stripped(key: str, default: str = "") -> str:
    """Read environment variable with .strip() and empty-string fallback."""
    val = os.environ.get(key)
    if val is not None:
        val = val.strip()
        if val:
            return val
    return default


def get_env_int(key: str, default: int, min_val: int = 0) -> int:
    """Read integer environment variable with lower-bound clamping and fallback."""
    raw = get_env_stripped(key)
    if not raw:
        return default
    try:
        return max(min_val, int(raw))
    except ValueError:
        return default


def get_env_bool(key: str, default: bool = True) -> bool:
    """Read boolean environment variable with sensible fallback."""
    raw = get_env_stripped(key)
    if not raw:
        return default
    lowered = raw.lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    return default


def get_ch_b_chunk_sec() -> int:
    """Get default Channel B audio chunk duration in seconds (default: 300s)."""
    return get_env_int("CH_B_CHUNK_SEC", DEFAULT_CH_B_CHUNK_SEC, min_val=60)


def get_ch_b_api_keys() -> tuple[str, str]:
    """Return (free_api_key, paid_api_key) for Channel B dual-key routing.

    If GEMINI_API_KEY_CH_B is unset or identical to GEMINI_API_KEY, free_api_key
    is returned as empty string so Channel B runs directly in single-key Paid mode.
    """
    paid_key = get_env_stripped("GEMINI_API_KEY")
    ch_b_key = get_env_stripped("GEMINI_API_KEY_CH_B")
    if ch_b_key and ch_b_key != paid_key:
        return ch_b_key, paid_key
    return "", paid_key or ch_b_key


def get_ch_b_free_rpm() -> int:
    """Get Channel B Free Tier RPM ceiling (default: 5; 0 disables client-side RPM limiter)."""
    return get_env_int("CH_B_FREE_RPM", DEFAULT_CH_B_FREE_RPM, min_val=0)


def get_ch_b_free_rpd() -> int:
    """Get Channel B Free Tier soft RPD budget per run (default: 20; 0 disables soft cap)."""
    return get_env_int("CH_B_FREE_RPD", DEFAULT_CH_B_FREE_RPD, min_val=0)


def get_ch_b_overflow_to_paid() -> bool:
    """Whether Channel B overflows to Paid GEMINI_API_KEY when Free Tier RPD is exhausted."""
    return get_env_bool("CH_B_FREE_OVERFLOW_TO_PAID", default=True)


def get_tal_transcript_first_enabled() -> bool:
    """Whether cloud process.py prefers TAL official transcript translation over audio transcription."""
    return get_env_bool("TAL_TRANSCRIPT_FIRST", default=True)


def get_tal_transcript_wait_days() -> int:
    """Days to defer a newly published TAL episode while waiting for its official transcript (0 = fallback immediately)."""
    return get_env_int("TAL_TRANSCRIPT_WAIT_DAYS", DEFAULT_TAL_TRANSCRIPT_WAIT_DAYS, min_val=0)


def get_tal_asr_enabled() -> bool:
    """Whether cloud TAL Transcript-First calibrates timestamps via faster-whisper ASR."""
    return get_env_bool("TAL_ASR_ALIGN", default=True)


def get_tal_asr_model() -> str:
    """faster-whisper model name for TAL ASR timeline calibration (default: base.en)."""
    return get_env_stripped("TAL_ASR_MODEL", DEFAULT_TAL_ASR_MODEL)


def get_tal_asr_device() -> str:
    """faster-whisper device for TAL ASR timeline calibration (auto|cuda|cpu, default: auto)."""
    val = get_env_stripped("TAL_ASR_DEVICE", DEFAULT_TAL_ASR_DEVICE).lower()
    return val if val in ("auto", "cuda", "cpu") else DEFAULT_TAL_ASR_DEVICE


def get_ch_b_model_pool() -> list[str]:
    """Get Channel B candidate model pool with environment variable override."""
    env_ch_b = get_env_stripped("GEMINI_MODEL_CH_B") or get_env_stripped("GEMINI_MODEL")
    if env_ch_b:
        return [env_ch_b] + [m for m in DEFAULT_CH_B_POOL if m != env_ch_b]
    return list(DEFAULT_CH_B_POOL)


def get_ch_b_free_cascade_models(model_pool: Optional[list[str]] = None) -> list[str]:
    """Return ordered same-tier Free Tier cascade models tried before Paid overflow.

    Defaults to Gemini-4-grade peers present in model_pool (starting with primary model):
    ['gemini-4-hydrogen', 'gemini-helium'] -> 20 + 20 = 40 Free RPD/day.
    Can be overridden via comma-separated CH_B_FREE_MODELS env var.
    """
    env_free = get_env_stripped("CH_B_FREE_MODELS")
    if env_free:
        out: list[str] = []
        for item in env_free.split(","):
            m = item.strip()
            if m and m not in out:
                out.append(m)
        if out:
            return out

    pool = list(model_pool) if model_pool is not None else get_ch_b_model_pool()
    if not pool:
        return list(DEFAULT_CH_B_FREE_CASCADE_MODELS)

    primary = pool[0]
    cascade_set = set(DEFAULT_CH_B_FREE_CASCADE_MODELS)
    cascade: list[str] = []
    for m in pool:
        if m == primary or m in cascade_set:
            if m not in cascade:
                cascade.append(m)
    return cascade or [primary]


def get_ch_a_model_pool() -> list[str]:
    """Get Channel A candidate model pool with environment variable override."""
    env_ch_a = get_env_stripped("GEMINI_MODEL_CH_A")
    if env_ch_a:
        return [env_ch_a] + [m for m in DEFAULT_CH_A_POOL if m != env_ch_a]
    return list(DEFAULT_CH_A_POOL)


def get_enrich_model_pool() -> list[str]:
    """Get Enrichment candidate model pool with environment variable override."""
    env_enrich = get_env_stripped("GEMINI_MODEL_ENRICH")
    if env_enrich:
        return [env_enrich] + [m for m in DEFAULT_ENRICH_POOL if m != env_enrich]
    return list(DEFAULT_ENRICH_POOL)


def resolve_ch_a_thinking_level(model_name: str, env_override: str = "") -> Optional[str]:
    """Resolve thinking level for Channel A based on env var override or model defaults."""
    override = env_override.strip() if env_override and env_override.strip() else get_env_stripped("GEMINI_THINKING_CH_A")
    if override:
        val = override.lower()
        if val in ("default", "none"):
            return None
        return val

    m = model_name.lower().strip()
    if "gemini-4-neon" in m:
        return "high"
    elif "gemini-4-carbon" in m:
        return "high"
    else:
        return "high"


def get_next_fallback_thinking_level(current_level: Optional[str]) -> Optional[str]:
    """Return next fallback level in chain: xhigh -> high -> low -> None."""
    if not current_level:
        return None
    lvl = current_level.strip().lower()
    if lvl == "xhigh":
        return "high"
    elif lvl == "high":
        return "low"
    return None


def _format_level(lvl: Optional[str]) -> str:
    """Format thinking level for logging."""
    return f"'{lvl}'" if lvl else "None"


def log(stage: str, message: str, show_id: str = "") -> None:
    """Print formatted log message conforming to [TAG][STAGE] standard."""
    tag = show_id.upper() if show_id else "AIRSHOW"
    print(f"[{tag}][{stage}] {message}", flush=True)


def ensure_tools_in_path() -> None:
    """Ensure ffmpeg and ffprobe are available in PATH.

    Checks standard PATH and common Windows WinGet / Gyan locations.
    """
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return

    candidates = [
        Path(os.path.expanduser(r"~\AppData\Local\Microsoft\WinGet\Links")),
        Path(
            os.path.expanduser(
                r"~\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build\bin"
            )
        ),
    ]

    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment") as key:
            user_path, _ = winreg.QueryValueEx(key, "Path")
            for p in user_path.split(";"):
                p_str = p.strip()
                if p_str:
                    candidates.append(Path(p_str))
    except Exception:
        pass

    for p in candidates:
        if p.exists() and (p / "ffmpeg.exe").exists():
            os.environ["PATH"] = str(p) + os.pathsep + os.environ.get("PATH", "")
            break

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        log("ERROR", "ffmpeg and ffprobe must be installed and accessible in PATH.")
        sys.exit(1)


def load_podcasts_config() -> dict:
    """Load podcasts.json registry from project root."""
    if not PODCASTS_CONFIG_FILE.exists():
        log("ERROR", f"podcasts.json not found at {PODCASTS_CONFIG_FILE}")
        sys.exit(1)
    for enc in ["utf-8", "utf-8-sig", "gbk", "gb18030", "cp936"]:
        try:
            with open(PODCASTS_CONFIG_FILE, "r", encoding=enc) as f:
                return json.load(f)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
    log("ERROR", "Failed to decode podcasts.json with supported encodings (utf-8, gbk, etc.).")
    sys.exit(1)
