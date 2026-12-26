#!/bin/sh
# For a new, dedicated and private Sprite on a verified Free org.
set -eu
umask 077
cd "$(dirname "$0")"
command -v sprite-env >/dev/null || { echo "Sprites 2 required" >&2; exit 1; }
python3 -B -m unittest discover -s tests -q
case "${1:-}" in
  --register)
    test ! -e state/scout.sqlite3 || { echo "Existing state: refusing replacement" >&2; exit 1; }
    start=$(python3 -B -c 'import scout; print(scout.utc())')
    sprite-env service register http --port 8080 --protocol http -- \
      python3 -B "$PWD/scout.py" --mode connector --port 8080 --db "$PWD/state/scout.sqlite3"
    python3 -B verify_sprite.py "$start"
    sprite-env service status http
    ;;
  "")
    python3 -B - <<'PY'
import scout
import tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as d:
    store = scout.Store(Path(d) / "check.sqlite3")
    result = scout.run_scan(store, "connector", 6)
    if not result or not scout.scan_health(store.view())["ready"]:
        raise SystemExit("Connector validation failed.")
    print("Read counts:", result["reads"], "revision:",result["source_sha"])
PY
    ;;
  *) echo "Only --register or no argument is supported." >&2; exit 2 ;;
esac
