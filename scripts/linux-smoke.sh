#!/usr/bin/env bash
set -euo pipefail
# WSL/Linuxの一時作業領域を使い、Windowsの.venvや既存環境を変更しない。
SOURCE="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d /tmp/marimo-agentcore-lab.XXXXXX)"
echo "Linux smoke workspace: $WORK"
trap 'echo "Linux smoke logs/workspace: $WORK"' EXIT
mkdir -p "$WORK/bin" "$WORK/project"
if command -v uv >/dev/null 2>&1; then
  UV="$(command -v uv)"
else
  curl -fLsS --max-time 90 https://github.com/astral-sh/uv/releases/download/0.8.4/uv-x86_64-unknown-linux-gnu.tar.gz -o "$WORK/uv.tgz"
  tar -xzf "$WORK/uv.tgz" -C "$WORK/bin" --strip-components=1
  UV="$WORK/bin/uv"
fi
export PATH="$(dirname "$UV"):$PATH"
export UV_CACHE_DIR="$WORK/cache"
export UV_PYTHON_INSTALL_DIR="$WORK/python"
export UV_LINK_MODE=copy
cd "$SOURCE"
tar --exclude=.git --exclude=.venv --exclude=.local --exclude=node_modules --exclude=dist --exclude='*.log' --exclude=__pycache__ -cf - . | tar -xf - -C "$WORK/project"
cd "$WORK/project"
uv sync --python 3.12 --frozen
uv run --no-sync pytest -q
uv run --no-sync python -m scripts.smoke_export
