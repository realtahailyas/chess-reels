#!/usr/bin/env bash
# Install what wcc_reel needs (idempotent, run as root): Stockfish, FFmpeg and the Python libs.
set -e
need_apt=()
command -v stockfish >/dev/null 2>&1 || [ -x /usr/games/stockfish ] || need_apt+=(stockfish)
command -v ffmpeg >/dev/null 2>&1 || need_apt+=(ffmpeg)
if [ ${#need_apt[@]} -gt 0 ]; then
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${need_apt[@]}"
fi
if ! python3 -c "import numpy, scipy, PIL, cairosvg" 2>/dev/null; then
  pip install -q numpy scipy pillow cairosvg 2>/dev/null || pip install -q --break-system-packages numpy scipy pillow cairosvg
fi
# python-chess 1.11.2 ships only as an sdist whose setup.py breaks with this pip; copy the pure-Python package.
if ! python3 -c "import chess.engine" 2>/dev/null; then
  d=$(mktemp -d)
  pip download -q --no-deps --no-binary :all: chess==1.11.2 -d "$d"
  tar -xzf "$d"/chess-1.11.2.tar.gz -C "$d"
  cp -r "$d"/chess-1.11.2/chess "$(python3 -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"/
fi
python3 -c "import chess, chess.engine, numpy, scipy, PIL, cairosvg; print('wcc_reel: dependencies ok')"
