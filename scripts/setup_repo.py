from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import config

USER_AGENT = "meshtastic-bielik-setup/1.0"
CPU_ASSET_PATTERN = re.compile(
    os.getenv("BIELIK_LLAMA_CPU_ASSET_PATTERN", r"^llama-.*-bin-win-cpu-x64\.zip$")
)
VULKAN_ASSET_PATTERN = re.compile(
    os.getenv("BIELIK_LLAMA_VULKAN_ASSET_PATTERN", r"^llama-.*-bin-win-vulkan-x64\.zip$")
)


def _api_request(url: str) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )


def _download_request(url: str) -> urllib.request.Request:
    return urllib.request.Request(url, headers={"User-Agent": USER_AGENT})


def download_file(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    print(f"[download] {url}")
    with urllib.request.urlopen(_download_request(url)) as response, destination.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)


def reset_directory(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def extract_archive(archive: Path, target_dir: Path) -> None:
    print(f"[extract] {archive.name} -> {target_dir}")
    reset_directory(target_dir)
    with zipfile.ZipFile(archive) as zip_file:
        zip_file.extractall(target_dir)


def load_latest_llama_release() -> dict:
    with urllib.request.urlopen(_api_request(config.LLAMA_RELEASE_API_URL)) as response:
        return json.load(response)


def find_release_asset(assets: list[dict], pattern: re.Pattern[str], label: str) -> tuple[str, str]:
    for asset in assets:
        name = asset.get("name", "")
        if pattern.match(name):
            return name, asset["browser_download_url"]
    raise RuntimeError(f"Could not find {label} asset in {config.LLAMA_RELEASE_API_URL}")


def ensure_llama_binaries(force: bool) -> None:
    cpu_dir = config.LLAMA_SERVER_EXE_CPU.parent
    vulkan_dir = config.LLAMA_SERVER_EXE_VULKAN.parent
    if (
        not force
        and config.LLAMA_SERVER_EXE_CPU.exists()
        and config.LLAMA_SERVER_EXE_VULKAN.exists()
    ):
        print("[skip] llama.cpp binaries already exist")
        return

    release = load_latest_llama_release()
    assets = release.get("assets", [])

    cpu_url = os.getenv("BIELIK_LLAMA_CPU_URL")
    vulkan_url = os.getenv("BIELIK_LLAMA_VULKAN_URL")
    cpu_name = Path(cpu_url).name if cpu_url else None
    vulkan_name = Path(vulkan_url).name if vulkan_url else None

    if not cpu_url:
        cpu_name, cpu_url = find_release_asset(assets, CPU_ASSET_PATTERN, "CPU")
    if not vulkan_url:
        vulkan_name, vulkan_url = find_release_asset(assets, VULKAN_ASSET_PATTERN, "Vulkan")

    with tempfile.TemporaryDirectory(prefix="meshtastic-bielik-") as temp_dir_str:
        temp_dir = Path(temp_dir_str)
        cpu_archive = temp_dir / (cpu_name or "llama-cpu.zip")
        vulkan_archive = temp_dir / (vulkan_name or "llama-vulkan.zip")
        download_file(cpu_url, cpu_archive)
        download_file(vulkan_url, vulkan_archive)
        extract_archive(cpu_archive, cpu_dir)
        extract_archive(vulkan_archive, vulkan_dir)

    for exe in (config.LLAMA_SERVER_EXE_CPU, config.LLAMA_SERVER_EXE_VULKAN):
        if not exe.exists():
            raise RuntimeError(f"Expected executable after extraction: {exe}")


def ensure_model(force: bool) -> None:
    if config.MODEL_PATH.exists() and not force:
        print(f"[skip] model already exists: {config.MODEL_PATH}")
        return
    download_file(config.MODEL_URL, config.MODEL_PATH)
    if not config.MODEL_PATH.exists():
        raise RuntimeError(f"Model download failed: {config.MODEL_PATH}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download llama.cpp binaries and the Bielik GGUF model."
    )
    parser.add_argument("--skip-binaries", action="store_true")
    parser.add_argument("--skip-model", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    try:
        if not args.skip_binaries:
            ensure_llama_binaries(force=args.force)
        if not args.skip_model:
            ensure_model(force=args.force)
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1

    print("[ok] Local runtime assets are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
