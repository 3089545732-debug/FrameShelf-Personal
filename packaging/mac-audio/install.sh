#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -m)" != arm64 ]]; then echo '声音理解组件需要 Apple 芯片 Mac。'; exit 1; fi
frame_data="${FRAMESHELF_SETUP_DATA:-$HOME/Library/Application Support/FrameShelf Personal}"
mkdir -p "$frame_data"
frame_free=$(df -k "$frame_data" | tail -1 | awk '{print $4}')
if [[ "$frame_free" -lt 14000000 ]]; then echo '首次安装请预留至少 14 GB 磁盘空间，安装后主要占用约 7 GB。'; exit 1; fi
export UV_PYTHON_INSTALL_DIR="$frame_data/audio-python"
export UV_CACHE_DIR="$frame_data/audio-install-cache"
export UV_NATIVE_TLS=true
frame_uv="$PWD/tools/uv"
"$frame_uv" python install 3.13.17
if [[ ! -x "$frame_data/audio-runtime/bin/python3" ]]; then "$frame_uv" venv --python 3.13.17 "$frame_data/audio-runtime"; fi
"$frame_uv" pip install --python "$frame_data/audio-runtime/bin/python3" -r requirements.lock
"$frame_data/audio-runtime/bin/python3" install_model.py --root "$frame_data" "$@"
