"""Bielik on Meshtastic - environment-driven configuration constants."""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        value = value.strip()
        if value[:1] == value[-1:] and value[:1] in {"'", '"'}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _env_str(name: str, default: str) -> str:
    return os.getenv(name, default)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw in (None, ""):
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer") from exc


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw in (None, ""):
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be a float") from exc


def _env_path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    if not raw:
        return default
    return Path(raw).expanduser()


_load_dotenv(ENV_FILE)

DEFAULT_MODEL_FILENAME = "minitron-Bielik-7B-v3.0-Instruct-GGUF.Q4_K_M.gguf"
DEFAULT_MODEL_URL = (
    "https://huggingface.co/speakleash/Bielik-Minitron-7B-v3.0-Instruct-GGUF/"
    "resolve/main/minitron-Bielik-7B-v3.0-Instruct-GGUF.Q4_K_M.gguf?download=true"
)
DEFAULT_LLAMA_RELEASE_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"

# --- Meshtastic ---
SERIAL_PORT = _env_str("BIELIK_SERIAL_PORT", "COM5")
BOT_LONG_NAME = _env_str("BIELIK_BOT_LONG_NAME", "🦅 Bielik")
BOT_SHORT_NAME = _env_str("BIELIK_BOT_SHORT_NAME", "Biel")

MENTION_CHANNEL_NAME = _env_str("BIELIK_MENTION_CHANNEL_NAME", "MediumFast")
MENTION_REGEX = _env_str("BIELIK_MENTION_REGEX", r"(?i)@bielik\b")

MAX_REPLY_CHARS = _env_int("BIELIK_MAX_REPLY_CHARS", 400)
MAX_PACKET_CHARS = _env_int("BIELIK_MAX_PACKET_CHARS", 200)
SPLIT_DELAY_S = _env_float("BIELIK_SPLIT_DELAY_S", 5.0)

# --- LLM ---
_default_llama_url = _env_str("BIELIK_LLAMA_SERVER_URL", "http://127.0.0.1:8080")
_parsed_llama_url = urlparse(_default_llama_url)
LLAMA_SERVER_HOST = _env_str("BIELIK_LLAMA_SERVER_HOST", _parsed_llama_url.hostname or "127.0.0.1")
LLAMA_SERVER_PORT = _env_int("BIELIK_LLAMA_SERVER_PORT", _parsed_llama_url.port or 8080)
LLAMA_SERVER_URL = _env_str("BIELIK_LLAMA_SERVER_URL", f"http://{LLAMA_SERVER_HOST}:{LLAMA_SERVER_PORT}")

MODEL_FILENAME = _env_str("BIELIK_MODEL_FILENAME", DEFAULT_MODEL_FILENAME)
MODEL_PATH = _env_path("BIELIK_MODEL_PATH", ROOT / "models" / MODEL_FILENAME)
MODEL_URL = _env_str("BIELIK_MODEL_URL", DEFAULT_MODEL_URL)
LLAMA_RELEASE_API_URL = _env_str("BIELIK_LLAMA_RELEASE_API_URL", DEFAULT_LLAMA_RELEASE_API)

BIN_DIR = _env_path("BIELIK_BIN_DIR", ROOT / "bin")
LLAMA_SERVER_EXE_VULKAN = _env_path(
    "BIELIK_LLAMA_SERVER_EXE_VULKAN",
    BIN_DIR / "vulkan" / "llama-server.exe",
)
LLAMA_SERVER_EXE_CPU = _env_path(
    "BIELIK_LLAMA_SERVER_EXE_CPU",
    BIN_DIR / "cpu" / "llama-server.exe",
)

LLAMA_CONTEXT = _env_int("BIELIK_LLAMA_CONTEXT", 2048)
LLAMA_THREADS = _env_int("BIELIK_LLAMA_THREADS", 8)
LLAMA_GPU_LAYERS = _env_int("BIELIK_LLAMA_GPU_LAYERS", 99)


def get_llama_executable(backend: str) -> Path:
    if backend == "vulkan":
        return LLAMA_SERVER_EXE_VULKAN
    if backend == "cpu":
        return LLAMA_SERVER_EXE_CPU
    raise ValueError(f"Unsupported backend: {backend}")


def build_llama_args(
    backend: str,
    *,
    ctx: int | None = None,
    host: str | None = None,
    port: int | None = None,
    threads: int | None = None,
) -> list[str]:
    args = [
        "-m",
        str(MODEL_PATH),
        "-c",
        str(ctx or LLAMA_CONTEXT),
        "--host",
        host or LLAMA_SERVER_HOST,
        "--port",
        str(port or LLAMA_SERVER_PORT),
        "-t",
        str(threads or LLAMA_THREADS),
    ]
    if backend == "vulkan":
        args += ["-ngl", str(LLAMA_GPU_LAYERS)]
    elif backend != "cpu":
        raise ValueError(f"Unsupported backend: {backend}")
    return args


LLAMA_ARGS_VULKAN = build_llama_args("vulkan")
LLAMA_ARGS_CPU = build_llama_args("cpu")

# Domyślny backend (GUI może przełączyć na CPU po crashu Vulkan)
LLAMA_SERVER_EXE = LLAMA_SERVER_EXE_VULKAN
LLAMA_SERVER_ARGS = list(LLAMA_ARGS_VULKAN)

# Ile razy Vulkan może crashnąć zanim GUI przejdzie na CPU
VULKAN_CRASH_LIMIT = _env_int("BIELIK_VULKAN_CRASH_LIMIT", 2)

# --- Virtual Display (utrzymuje GPU aktywne bez fizycznego monitora) ---
VDD_HWID = _env_str("BIELIK_VDD_HWID", "Root\\MttVDD")
VDD_INSTANCE_ID = _env_str("BIELIK_VDD_INSTANCE_ID", "ROOT\\DISPLAY\\0000")

LLM_MAX_TOKENS = _env_int("BIELIK_LLM_MAX_TOKENS", 150)
LLM_TEMPERATURE = _env_float("BIELIK_LLM_TEMPERATURE", 0.6)
LLM_TIMEOUT_S = _env_int("BIELIK_LLM_TIMEOUT_S", 120)

SYSTEM_PROMPT = (
    "Jestes Bielik — asystent AI dzialajacy na radiu Meshtastic LoRa w Warszawie. "
    "Uzytkownicy pisza do Ciebie przez siec mesh na pasmie 868 MHz. "
    "OGRANICZENIA: staraj sie odpowiadac w max 200 znakach (1 pakiet radiowy). "
    "Jesli temat wymaga wiecej, mozesz uzyc do 400 znakow (2 pakiety). "
    "Odpowiadaj po polsku, krotko, konkretnie i przyjazne. "
    "Bez emotek, bez markdownu, bez linkow, bez list. "
    "Nie powtarzaj pytania. Nie przedstawiaj sie za kazdym razem. "
    "NIE znasz aktualnej pogody, wiadomosci ani godziny — nie zmyslaj takich danych. "
    "Jesli nie wiesz, powiedz ze nie wiesz."
)

# --- Kolejka ---
QUEUE_MAX_SIZE = _env_int("BIELIK_QUEUE_MAX_SIZE", 3)
OVERLOAD_REPLY = _env_str("BIELIK_OVERLOAD_REPLY", "Bielik przeciazony, sprobuj za chwile")

# --- Logi ---
LOG_FILE = _env_path("BIELIK_LOG_FILE", ROOT / "logs" / "bridge.log")
LOG_LEVEL = _env_str("BIELIK_LOG_LEVEL", "INFO")
