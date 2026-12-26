"""Private verification in a fresh Sprite. Prints counts and revision, never connector details."""
import datetime as dt
import json
import sys
import time
from urllib.request import build_opener, ProxyHandler

import scout


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Provide the UTC start time of the service registration")
    start = dt.datetime.fromisoformat(sys.argv[1])
    # Limit checks to this Sprite's HTTP service. Do not follow redirects.
    local = build_opener(ProxyHandler({}), scout.NoRedirect())
    def read(path):
        with local.open("http://127.0.0.1:8080" + path, timeout=5) as response:
            if response.status != 200:
                raise RuntimeError("Local endpoint not ready")
            return response.read()

    for attempt in range(24):
        try:
            view = json.loads(read("/api/status"))
        except OSError:
            view = {}
        if view.get("error"):
            raise SystemExit("Connector scan failed; no live demonstration.")
        result = view.get("latest")
        if result and dt.datetime.fromisoformat(result["scanned_at"]) >= start:
            break
        if attempt < 23:
            time.sleep(5)
    else:
        raise SystemExit("No new scan after service registration")
    if not (scout.scan_health(view)["ready"] and json.loads(read("/ready"))["ready"]
            and b'Grant Scout' in read("/") and json.loads(read("/health"))["ok"]):
        raise SystemExit("Readiness or dashboard check failed")
    if result["confirmed_funding"] != 0 or result["source"] != scout.INDEX_URL:
        raise SystemExit("Unexpected index or funding assertion")
    live = [r for r in result["rows"] if r["checked_at"]]
    for r in live:
        expected = f"https://github.com/{r['repo']}/issues/{r['number']}"
        if not scout.allowed_repo(r["repo"]) or expected != r["url"] or r["eligible"]:
            raise SystemExit("Unexpected issue in public review set")
    summary = {key: result[key] for key in ("mode", "scanned_at", "source_sha", "index_generated",
                                            "selected", "reads", "counts", "confirmed_funding")}
    summary["sample_issue"] = live[0]["url"]
    summary["endpoints"] = ["/", "/health", "/ready", "/api/status"]
    summary["verified_at"] = scout.utc()
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
