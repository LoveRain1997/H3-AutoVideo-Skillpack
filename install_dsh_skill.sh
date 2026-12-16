#!/usr/bin/env bash
# Explicit install; all source/reference conflict handling is shared with Windows.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
exec "${H3AV_PYTHON:-python3}" "$SRC/scripts/h3av.py" install-dsh
