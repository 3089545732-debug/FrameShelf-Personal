#!/bin/zsh
set -euo pipefail
cd "${0:A:h}"
BUILD_PYTHON="${FRAMESHELF_BUILD_PYTHON:-python3}"
mkdir -p build/face-worker
"$BUILD_PYTHON" -m PyInstaller --noconfirm --onedir --name FrameShelfFaceWorker --additional-hooks-dir native/hooks --hidden-import _webrtcvad --add-data "${PWD}/face_models:face_models" --distpath dist/face-worker --workpath build/face-worker --specpath build/face-worker face_worker.py
"$BUILD_PYTHON" -m PyInstaller --noconfirm --distpath dist --workpath build native/FrameShelf.spec
"$BUILD_PYTHON" native/package.py dist/FrameShelf.app
