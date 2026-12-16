#!/usr/bin/env bash
# Offline preflight. It never installs packages, creates repositories or pushes.
set -euo pipefail
cd "$(dirname "$0")"

usage() { echo 'Usage: bash setup.sh [--device NAME]'; }
if [[ "$#" == 1 && "$1" == "--help" ]]; then usage; exit 0; fi
if [[ "$#" != 0 && ( "$#" != 2 || "$1" != "--device" ) ]]; then usage >&2; exit 2; fi

command -v python3 >/dev/null || { echo 'Python 3.9+ is required.' >&2; exit 1; }
python3 -B - <<'PY'
import shutil
import sys

if sys.version_info < (3, 9):
    sys.exit("Python 3.9+ is required.")
from collectors import _zstd

print(f"Python {sys.version.split()[0]} · {sys.executable}")
if _zstd:
    print(f"Compressed Codex sessions supported by {_zstd.__name__}.")
elif shutil.which("zstd"):
    print(f"Compressed Codex sessions supported by {shutil.which('zstd')}.")
else:
    print("Compressed Codex sessions will be skipped. For full coverage use "
          "Python 3.14+, zstandard or a zstd executable.", file=sys.stderr)
PY
if ! command -v git >/dev/null || ! git remote get-url origin >/dev/null 2>&1; then
    echo 'No Git origin found. Offline tracking is available.' >&2
fi

python3 -B sync.py --dry-run "$@"
echo 'Preview complete. No data was written or uploaded.'
echo 'To publish usage, run python3 sync.py with the same device option.'
