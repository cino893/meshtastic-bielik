# meshtastic-bielik

Windows-first Meshtastic bridge that runs a local Bielik GGUF model through `llama-server`, listens on a Meshtastic serial node, and replies to DMs or `@bielik` mentions.

The repository is prepared for public reuse:

- machine-specific settings moved to environment variables
- large assets are **not** stored in git
- setup is automated for Python dependencies, `llama.cpp` binaries, and the Bielik model
- Meshtastic node configuration is scriptable without bundling firmware blobs

## What gets downloaded locally

The setup flow downloads these artifacts into ignored folders:

| Artifact | Source | Local path |
| --- | --- | --- |
| Python packages | `requirements.txt` | `.venv\` |
| `llama.cpp` CPU build | latest GitHub release | `bin\cpu\` |
| `llama.cpp` Vulkan build | latest GitHub release | `bin\vulkan\` |
| Bielik model | Hugging Face `speakleash/Bielik-Minitron-7B-v3.0-Instruct-GGUF` | `models\` |

## Quick start

```powershell
git clone https://github.com/cino893/meshtastic-bielik.git
cd meshtastic-bielik
Copy-Item .env.example .env
.\scripts\setup_repo.ps1
.\scripts\run_gui.ps1
```

For a pure bridge process without the GUI:

```powershell
.\scripts\run_bridge.ps1
```

## Configuration

All local overrides should live in `.env` or in user/system environment variables. `.env` is ignored by git.

| Variable | Default | Purpose |
| --- | --- | --- |
| `BIELIK_SERIAL_PORT` | `COM5` | Meshtastic serial port |
| `BIELIK_BOT_LONG_NAME` | `🦅 Bielik` | owner name used by setup scripts |
| `BIELIK_BOT_SHORT_NAME` | `Biel` | short owner name used by setup scripts |
| `BIELIK_MENTION_CHANNEL_NAME` | `MediumFast` | channel that reacts to `@bielik` |
| `BIELIK_LLAMA_SERVER_URL` | `http://127.0.0.1:8080` | URL used by the bridge/client |
| `BIELIK_MODEL_PATH` | `models\minitron-Bielik-7B-v3.0-Instruct-GGUF.Q4_K_M.gguf` | local model file path |
| `BIELIK_MODEL_URL` | Hugging Face direct download | model source for setup automation |
| `BIELIK_LLAMA_CONTEXT` | `2048` | llama.cpp context size |
| `BIELIK_LLAMA_THREADS` | `8` | llama.cpp CPU threads |
| `BIELIK_LLAMA_GPU_LAYERS` | `99` | Vulkan GPU layers |
| `BIELIK_VDD_INSTANCE_ID` | `ROOT\DISPLAY\0000` | optional virtual display device ID |
| `BIELIK_LOG_FILE` | `logs\bridge.log` | log output path |

## Automated setup

`.\scripts\setup_repo.ps1` does all local bootstrapping:

1. creates `.venv` if missing
2. upgrades `pip`
3. installs `requirements.txt`
4. downloads the latest Windows x64 CPU and Vulkan `llama.cpp` release zips
5. extracts them into `bin\cpu` and `bin\vulkan`
6. downloads the Bielik GGUF model into `models\`

Useful flags:

```powershell
.\scripts\setup_repo.ps1 -Force
.\scripts\setup_repo.ps1 -SkipModel
.\scripts\setup_repo.ps1 -SkipBinaries
```

If you prefer calling the Python downloader directly:

```powershell
.\.venv\Scripts\python.exe scripts\setup_repo.py --help
```

## Meshtastic node configuration

This repo keeps Meshtastic **configuration** automation, but does not ship firmware blobs in git.

Use one of the setup scripts after your device already runs Meshtastic firmware:

```powershell
.\.venv\Scripts\python.exe -m scripts.setup_meshtastic --port COM5
```

or

```powershell
.\scripts\setup_meshtastic.ps1 -Port COM5
```

If you need firmware images, fetch them from the official Meshtastic releases or the official web flasher instead of storing them in this repo.

## Optional: virtual display for headless Vulkan

The GUI contains optional logic for enabling a virtual display device before starting the Vulkan backend. If your GPU needs a connected display to keep Vulkan stable, install a compatible VDD driver first and set `BIELIK_VDD_INSTANCE_ID` if your instance differs from the default.

## Repo layout

| Path | Purpose |
| --- | --- |
| `src\` | app code, GUI, bridge, config, LLM client |
| `scripts\setup_repo.ps1` | one-shot local bootstrap |
| `scripts\setup_repo.py` | download/extract automation |
| `scripts\setup_meshtastic.*` | Meshtastic node configuration |
| `.env.example` | config template for local overrides |

## License

MIT. See `LICENSE`.
