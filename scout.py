"""Grant Scout: a read-only, evidence-first personal funding agent."""
import argparse
import base64
import concurrent.futures
import datetime as dt
import json
import math
import os
import re
import sqlite3
import subprocess
import threading
import time
from collections import Counter
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INDEX_PATH = "/repos/krishi-shah/dailybugbounties/contents/data/bounties.json"
INDEX_URL = "https://github.com/krishi-shah/dailybugbounties/blob/main/data/bounties.json"
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
PROPOSAL = re.compile(r"\b(proposal|suggestion|would.*eligible|asking:|request.*bounty|proposed bounty)\b", re.I)
MONEY_LABEL = re.compile(r"(?:price|bounty|reward)\s*[:=]?\s*(?:\$\s*([\d,.]+)|([\d,.]+)\s*USD\b)", re.I)

def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise urllib.error.HTTPError(args[0].full_url, 403, "Redirect refused", {}, None)

def allowed_repo(name):
    if not isinstance(name, str) or not REPO.fullmatch(name):
        return False
    owner, repo = name.lower().split("/")
    return owner != "kelapa8" and all(part not in (".", "..") and ".." not in part
                                      for part in (owner, repo))


# Sprites 2 answers connector calls on this Sprite-only host over plain HTTP.
SPRITE_GATEWAY = re.compile(r"http://sprite\.internal/v1/gateway/github/[A-Za-z0-9_-]+")

def reviewed_connector():
    """The connector checked before installation. The launcher writes this file; without it nothing is read."""
    path = Path(__file__).with_name("connector-id")
    return path.read_text().strip() if path.is_file() else ""


def allowed_gateway(base, connector):
    return bool(connector and isinstance(base, str) and SPRITE_GATEWAY.fullmatch(base)
                and base.rsplit("/", 1)[1] == connector)


class Github:
    def __init__(self, mode):
        if mode not in ("connector", "public"):
            raise ValueError("Unknown transport")
        self.mode = mode
        self.reads = Counter()
        self.lock = threading.Lock()
        if mode == "connector":
            result = json.loads(subprocess.check_output(
                ["sprite-env", "connectors", "find", "github"], timeout=20, text=True, stderr=subprocess.DEVNULL))
            if result.get("match") != "connected":
                raise RuntimeError("GitHub connector is not connected")
            self.base = result["connector"]["gateway_base_url"].rstrip("/")
            if not allowed_gateway(self.base, reviewed_connector()):
                raise RuntimeError("Not the reviewed connector gateway")
            # Fly lists only runner-ups here, so one connector gives none. No other usable one may appear.
            others = result.get("candidates")
            if others is None:
                others = []
            if (not isinstance(others, list) or any(not isinstance(o, dict) for o in others)
                    or any(o.get("gateway_base_url") not in (None, self.base) for o in others)):
                raise RuntimeError("Select one GitHub connector for this Sprite")
        else:
            self.base = "https://api.github.com"
        self.opener = urllib.request.build_opener(NoRedirect())

    def get(self, path):
        issue = re.fullmatch(r"/repos/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/[1-9][0-9]*", path)
        repo = re.fullmatch(r"/repos/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", path)
        if path != INDEX_PATH and not (issue or repo):
            raise ValueError("Only the index and repository/issue metadata are allowed")
        if ".." in path or "/./" in path or path.endswith("/."):
            raise ValueError("Invalid path")
        if (issue or repo) and not allowed_repo((issue or repo).group(1)):
            raise PermissionError("Repository outside scope")
        if issue and self.mode == "connector":
            # A public listing must not turn the connector into a private issue reader.
            expected = issue.group(1)
            metadata = self.get("/repos/" + expected)
            if (metadata.get("private") is not False or metadata.get("visibility") != "public"
                    or metadata.get("full_name", "").lower() != expected.lower()):
                raise PermissionError("Public visibility not established")
        req = urllib.request.Request(self.base+path, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "GrantScout/0.1 (read-only personal funding agent)"})
        with self.opener.open(req, timeout=20) as res:
            data = res.read(5_000_001)
            if len(data) > 5_000_000:
                raise ValueError("Response too large")
            value = json.loads(data)
            if not isinstance(value, dict):
                raise ValueError("Expected a GitHub object")
            with self.lock:
                self.reads["index" if path == INDEX_PATH else "issue" if issue else "metadata"] += 1
            return value

def amount(x):
    try:
        n = float(x)
        return n if math.isfinite(n) and 0 < n <= 1_000_000 else None
    except (ValueError, TypeError):
        return None

def preliminary(x):
    repo, number = x.get("repo_full"), x.get("number")
    if not allowed_repo(repo):
        return None
    if type(number) is not int or number < 1 or x.get("kind") != "issue":
        return None
    n = amount(x.get("amount_usd"))
    if not n:
        return None
    title = str(x.get("title", ""))[:300]
    sources = x.get("sources", [])
    sources = [s for s in sources if isinstance(s, str)] if isinstance(sources, list) else []
    row = dict(repo=repo, number=number, title=title, amount=n,
        url=f"https://github.com/{repo}/issues/{number}", status="unverified",
        reason="Index listing only; funding not confirmed.", checked_at=None,
        sources=sources, claims=x.get("claims"), open_prs=x.get("open_prs"),
        paid_before=x.get("paid_before"), payout=x.get("payout"),
        labels=[], association=None, eligible=False, role_warning=x.get("start_role_denied") is True)
    if x.get("state") != "OPEN" or x.get("archived") or x.get("locked"):
        row.update(status="excluded", reason="Index reports unavailable.")
    elif PROPOSAL.search(title):
        row.update(status="proposal", reason="Proposal or request for funding, not an awarded bounty.")
    elif sources == ["title"]:
        row.update(status="unverified", reason="Money mentioned in title only.")
    elif x.get("claims") or x.get("open_prs") or x.get("assignees"):
        row.update(status="review", reason="Index reports another claimant, assignee or open PR.")
    elif not set(sources) & {"devpool","algora","issuehunt","labeled"}:
        row.update(status="unverified", reason="No recognized bounty signal.")
    else:
        row.update(status="candidate", reason="Unclaimed in index; live issue check pending.")
    return row

def verify(client, row):
    r = dict(row)
    try:
        i = client.get(f"/repos/{row['repo']}/issues/{row['number']}")
        if isinstance(client, Github) and (i.get("number") != row["number"]
                                           or not isinstance(i.get("html_url"), str)):
            raise ValueError("Missing GitHub identity")
        if not isinstance(i.get("assignees"), list) or not isinstance(i.get("labels"), list):
            raise ValueError("Missing issue information")
        if i.get("number", row["number"]) != row["number"] or i.get("html_url",row["url"]).lower() != row["url"].lower():
            raise ValueError("Unexpected issue identity")
        if "pull_request" in i:
            r.update(status="excluded", reason="GitHub returned a pull request.", checked_at=utc())
            return r
        labels = [str(l.get("name",""))[:150] for l in i.get("labels",[]) if isinstance(l,dict)]
        r.update(checked_at=utc(), title=str(i.get("title",row["title"]))[:300],
                 labels=labels, association=i.get("author_association"))
        if i.get("state") != "open" or i.get("locked") or i.get("pull_request") or i.get("assignees"):
            r.update(status="excluded", reason="Live issue is closed, locked, assigned or a pull request.")
        elif PROPOSAL.search(r["title"]):
            r.update(status="proposal", reason="Live issue title indicates a proposal.")
        elif row.get("role_warning"):
            r.update(status="review", reason="The index flags a prior start restriction. Confirm contributor eligibility before working.")
        else:
            # Label amounts are stronger signals than crowdsourced title amounts.
            vals = [amount((m.group(1) or m.group(2)).replace(",","")) for l in labels if (m:=MONEY_LABEL.search(l))]
            if row["amount"] in vals:
                r.update(status="review", reason="Live issue open and unassigned; matching bounty/price label. Check sponsor, funding, eligibility and payout terms.")
            else:
                r.update(status="review", reason="Live issue open and unassigned; no matching explicit price label. Check funding and eligibility with sponsor.")
    except Exception as e:
        r.update(status="unverified", checked_at=None, reason="Live issue check failed ("+type(e).__name__+").")
    return r

def scan(client, limit=6):
    blob = client.get(INDEX_PATH)
    if blob.get("encoding") != "base64":
        raise ValueError("Unexpected index encoding")
    data = json.loads(base64.b64decode(blob["content"]))
    if not isinstance(data.get("bounties"), list):
        raise ValueError("Missing bounty array")
    rows = [x for raw in data["bounties"] if isinstance(raw,dict) and (x:=preliminary(raw))]
    # Prioritize small tasks with reported payment history. Never treat history as escrow.
    def priority(r):
        paid = r["paid_before"] if isinstance(r["paid_before"],(int,float)) else 0
        return (r.get("role_warning", False), paid <= 0, abs(r["amount"]-100), -paid, r["repo"], r["number"])
    # Audit one proposal as a negative control as well as promising candidates.
    proposal = next((r for r in rows if r["status"]=="proposal"),None)
    reserved = 1 if proposal and limit > 1 else 0
    candidates = sorted((r for r in rows if r["status"]=="candidate"),key=priority)[:max(0,limit-reserved)]
    selected = candidates + ([proposal] if proposal and len(candidates)<limit else [])
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        verified = {r["url"]:r for r in pool.map(lambda x:verify(client,x), selected)}
    rows = [verified.get(r["url"],r) for r in rows]
    rows.sort(key=lambda r:(0 if r["status"]=="review" and r["checked_at"] else 1 if r["status"]=="candidate" else 2 if r["status"]=="review" else 3, priority(r)))
    return dict(scanned_at=utc(), source=INDEX_URL, source_sha=blob.get("sha"),
                index_generated=data.get("generated_at"), mode=client.mode,
                counts={s:sum(r["status"]==s for r in rows) for s in sorted({r["status"] for r in rows})},
                confirmed_funding=0, rows=rows,
                reads=dict(getattr(client, "reads", {})), selected=len(selected))

class Store:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(self.path) as c:
            c.execute("CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, ts TEXT, payload TEXT, error TEXT)")
    def save(self,payload=None,error=None):
        with sqlite3.connect(self.path) as c:
            c.execute("INSERT INTO runs(ts,payload,error) VALUES(?,?,?)",(utc(),json.dumps(payload) if payload else None,error))
            c.execute("DELETE FROM runs WHERE id NOT IN (SELECT id FROM runs ORDER BY id DESC LIMIT 100)")
    def view(self):
        with sqlite3.connect(self.path) as c:
            good=c.execute("SELECT payload FROM runs WHERE payload IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
            last=c.execute("SELECT ts,error FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return dict(latest=json.loads(good[0]) if good else None, last_attempt=last[0] if last else None, error=last[1] if last else None)

def run_scan(store,mode,limit):
    try:
        payload=scan(Github(mode),limit)
        if mode == "connector":
            reads = payload["reads"]
            if (not re.fullmatch(r"[0-9a-f]{40}", str(payload["source_sha"]))
                    or reads.get("index") != 1 or not payload["rows"]):
                raise ValueError("Connector returned no verifiable index")
        store.save(payload)
        return payload
    except Exception as e:
        store.save(error=f"Scan failed: {type(e).__name__}")
        return None

def scan_health(view):
    latest = view.get("latest")
    if not latest or view.get("error"):
        return {"ready": False, "status": "scan unavailable"}
    try:
        age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(latest["scanned_at"])).total_seconds()
        checked = sum(bool(row["checked_at"]) for row in latest["rows"])
        count = latest["selected"]
        reads = latest["reads"]
        generation = dt.datetime.fromisoformat(latest["index_generated"])
        lag = (dt.datetime.now(dt.timezone.utc) - generation).total_seconds()
        ok = (latest["mode"] == "connector" and 0 <= age <= 4500 and -300 <= lag <= 86400
              and 0 < count == checked and any(r["status"]=="review" and r["checked_at"] for r in latest["rows"])
              and reads.get("index") == 1 and reads.get("metadata") == reads.get("issue") == count
              and bool(re.fullmatch(r"[a-f0-9]{40}", str(latest["source_sha"]))))
        return {"ready": ok, "status": "connector verified" if ok else "stale or incomplete"}
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        return {"ready": False, "status": "missing evidence"}


def wait_until_due(interval, clock=time.time, sleep=time.sleep):
    """Follow the wall clock: a suspended Sprite stops the timer of one long sleep."""
    due = clock() + interval
    while clock() < due:
        sleep(min(5, max(0.1, due - clock())))


def serve(store,mode,limit,interval,port):
    def loop():
        while True:
            run_scan(store,mode,limit)
            wait_until_due(interval)
    threading.Thread(target=loop,daemon=True).start()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status = 200
            if self.path in ("/api/status", "/ready"):
                view = store.view()
                if view["latest"] and view["latest"].get("mode") != mode:
                    view["latest"] = None
                view["verification"] = scan_health(view)
                if self.path == "/ready":
                    status = 200 if view["verification"]["ready"] else 503
                    view = view["verification"]
                body=json.dumps(view).encode(); mime="application/json"
            elif self.path=="/":
                body=(ROOT/"index.html").read_bytes(); mime="text/html; charset=utf-8"
            elif self.path=="/health":
                body=b'{"ok":true}'; mime="application/json"
            else:
                self.send_error(404); return
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.send_header("Cache-Control","no-store")
            self.end_headers(); self.wfile.write(body)
    ThreadingHTTPServer(("0.0.0.0" if mode == "connector" else "127.0.0.1",port),Handler).serve_forever()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=["connector","public"],default="connector")
    p.add_argument("--db",default="state/scout.sqlite3")
    p.add_argument("--limit",type=int,default=6)
    p.add_argument("--interval",type=int,default=3600)
    p.add_argument("--port",type=int,default=int(os.environ.get("PORT","8080")))
    p.add_argument("--once",action="store_true")
    a=p.parse_args()
    if not 1<=a.limit<=12 or a.interval<300: p.error("limit 1..12; interval >=300")
    store=Store(a.db)
    if a.once:
        result=run_scan(store,a.mode,a.limit)
        print(json.dumps(store.view(),indent=2))
        raise SystemExit(0 if result else 1)
    serve(store,a.mode,a.limit,a.interval,a.port)

if __name__=="__main__": main()
