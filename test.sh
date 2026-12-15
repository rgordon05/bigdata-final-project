#!/bin/bash
set -euo pipefail
base=${1:-http://127.0.0.1:1134}
for i in {1..45}; do
    if curl -fsS --max-time 5 "$base/" >/dev/null 2>/dev/null; then break; fi
    sleep 2
done
curl -fsS "$base/" >/dev/null
curl -fsS "$base/search" >/dev/null
curl -fsS "$base/search?query=test" >/dev/null
curl -fsS "$base/search?query=hello%20world" >/dev/null
python3 scripts/check.py "$base"
