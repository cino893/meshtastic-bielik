"""
Uruchamia llama.cpp server (Vulkan) z modelem Bielik-Minitron-7B Q4_K_M.
Użycie: python -m scripts.run_llama
"""
import argparse
import os
import sys

from src import config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["vulkan", "cpu"], default="vulkan")
    ap.add_argument("--port", type=int, default=config.LLAMA_SERVER_PORT)
    ap.add_argument("--ctx", type=int, default=config.LLAMA_CONTEXT)
    ap.add_argument("--threads", type=int, default=config.LLAMA_THREADS)
    args = ap.parse_args()

    exe = config.get_llama_executable(args.backend)
    model = config.MODEL_PATH
    if not exe.exists():
        sys.exit(f"Brak {exe}")
    if not model.exists():
        sys.exit(f"Brak {model}")

    cmd = [
        str(exe),
        *config.build_llama_args(
            args.backend,
            ctx=args.ctx,
            port=args.port,
            threads=args.threads,
        ),
    ]
    print(">>", " ".join(cmd))
    os.execv(cmd[0], cmd)  # replace process


if __name__ == "__main__":
    main()
