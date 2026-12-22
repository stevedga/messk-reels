#!/usr/bin/env python3
"""Posts today's APPROVED entry (reel or carousel) to the Instagram account named in schedule.json,
through the Composio REST API. One Composio key, many accounts: each account maps to its own
connected-account id in accounts.json (env var named there). No logins needed at post time.
Nothing posts unless: repo variable LIVE=true, not a dry run, entry approved, not already posted,
the connected account's username matches, and every media URL is reachable."""
import json, os, sys, time, urllib.request, urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
BASE = "https://backend.composio.dev/api/v3/tools/execute/"
KEY = os.environ.get("COMPOSIO_API_KEY", ""); UID = os.environ.get("COMPOSIO_USER_ID", "")
REPO = os.environ["REPO"]
DRY_INPUT = os.environ.get("DRY_INPUT", "").lower() == "true"
LIVE_VAR = os.environ.get("LIVE", "").lower() == "true"
dry = False
def call(slug, args, acc):
    body = {"arguments": args}
    if acc: body["connected_account_id"] = acc
    if UID: body["user_id"] = UID
    req = urllib.request.Request(BASE + slug, data=json.dumps(body).encode(),
        headers={"x-api-key": KEY, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        return {"successful": False, "error": f"HTTP {e.code}: {e.read().decode()[:400]}"}
def list_slugs():
    try:
        req = urllib.request.Request("https://backend.composio.dev/api/v3/tools?toolkit_slug=instagram&limit=100", headers={"x-api-key": KEY})
        d = json.load(urllib.request.urlopen(req, timeout=60))
        return [t.get("slug") for t in d.get("items", [])]
    except Exception as ex:
        return ["list failed: %s" % ex]
def call_any(slugs, args, acc):
    r = None
    for s in slugs:
        r = call(s, args, acc)
        if "not found" not in json.dumps(r).lower(): return r
        print("slug not found:", s)
    return r
def find_id(o):
    if isinstance(o, dict):
        if isinstance(o.get("id"), str): return o["id"]
        for v in o.values():
            r = find_id(v)
            if r: return r
    elif isinstance(o, list):
        for v in o:
            r = find_id(v)
            if r: return r
today = datetime.now(ZoneInfo("Asia/Nicosia")).strftime("%Y-%m-%d")
schedule = json.load(open("schedule.json")); posted = json.load(open("posted.json")); accounts = json.load(open("accounts.json"))
print(f"today (Nicosia) {today}")
ONLY = [a for a in os.environ.get("ONLY_ACCOUNTS", "").split(",") if a]
SKIP = [a for a in os.environ.get("SKIP_ACCOUNTS", "").split(",") if a]
def _key(e): return e.get("ags_id") or e["date"]
if ONLY:
    # catch-up mode: GitHub starts scheduled runs hours late and sometimes after Cyprus midnight.
    # Post the OLDEST approved, live, unposted entry of each account (max one per account per run),
    # not older than 3 days, so a late run can never skip a day's reel.
    from datetime import date, timedelta
    oldest_ok = (date.fromisoformat(today) - timedelta(days=3)).isoformat()
    todo, seen = [], set()
    for e in sorted(schedule, key=lambda x: x["date"]):
        if e["account"] in ONLY and e.get("approved") and (e.get("live") is True) and oldest_ok <= e["date"] <= today \
           and _key(e) not in posted and e["account"] not in seen:
            todo.append(e); seen.add(e["account"])
else:
    todo = [e for e in schedule if e["date"] == today and e.get("approved") and e["account"] not in SKIP]
if not todo: print("nothing approved for today"); sys.exit(0)
fail = False
for e in todo:
    key = e.get("ags_id") or e["date"]
    dry = DRY_INPUT or not (LIVE_VAR or e.get("live") is True)
    print("entry", key, "dry_run =", dry)
    if key in posted: print("already posted:", key); continue
    a = accounts.get(e["account"])
    if not a: print("ABORT: account not configured:", e["account"]); fail = True; continue
    acc = os.environ.get(a["composio_account_var"], "")
    if not acc: print("ABORT: missing variable", a["composio_account_var"]); fail = True; continue
    urls = [f"https://cdn.jsdelivr.net/gh/{REPO}@main/{m}" for m in e["media"]]
    for u in urls:
        try: urllib.request.urlopen(urllib.request.Request(u, method="HEAD"), timeout=30)
        except Exception as ex: print("media NOT reachable:", u, ex); fail = True
    if fail: continue
    caption = open(e["caption"], encoding="utf-8").read().strip()
    if not KEY: print("COMPOSIO_API_KEY missing"); sys.exit(1)
    info = json.dumps(call("INSTAGRAM_GET_USER_INFO", {"ig_user_id": a["ig_user_id"], "fields": "id,username"}, acc))
    print("account check:", info[:200])
    if e["account"] not in info: print("ABORT: connected account is not", e["account"]); fail = True; continue
    if dry: print("DRY RUN ok, would post", key, e["type"], len(urls), "media"); continue
    if e["type"] == "REELS":
        print("instagram slugs:", [s for s in list_slugs() if s])
        base = {"ig_user_id": a["ig_user_id"], "media_type": "REELS", "video_url": urls[0], "caption": caption, "share_to_feed": True}
        c = call_any(["INSTAGRAM_POST_IG_USER_MEDIA", "INSTAGRAM_CREATE_MEDIA_CONTAINER"], dict(base, thumb_offset=int(e.get("thumb_offset", 1500))), acc)
        if not (isinstance(c, dict) and c.get("successful")):
            print("thumb_offset rejected, retrying without:", json.dumps(c)[:200])
            c = call_any(["INSTAGRAM_POST_IG_USER_MEDIA", "INSTAGRAM_CREATE_MEDIA_CONTAINER"], base, acc)
    else:
        kids = []
        for u in urls:
            k = call("INSTAGRAM_CREATE_MEDIA_CONTAINER", {"ig_user_id": a["ig_user_id"], "image_url": u, "is_carousel_item": True}, acc)
            print("child:", json.dumps(k)[:250])
            kid = find_id(k.get("data", {}))
            if not k.get("successful") or not kid: kids = None; break
            kids.append(kid)
        if not kids: fail = True; continue
        time.sleep(10)
        c = call("INSTAGRAM_CREATE_CAROUSEL_CONTAINER", {"ig_user_id": a["ig_user_id"], "children": kids, "caption": caption, "share_to_feed": True}, acc)
    print("container:", json.dumps(c)[:300])
    cid = find_id(c.get("data", {}))
    if not c.get("successful") or not cid: fail = True; continue
    ok = False
    for i in range(10):
        time.sleep(20 if i else 5)
        p = call_any(["INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", "INSTAGRAM_CREATE_POST"], {"ig_user_id": a["ig_user_id"], "creation_id": cid, "max_wait_seconds": 120}, acc)
        print("publish try", i + 1, json.dumps(p)[:300])
        if p.get("successful"):
            posted[key] = {"account": e["account"], "media": find_id(p.get("data", {}))}
            json.dump(posted, open("posted.json", "w"), indent=1); print("POSTED", key); ok = True; break
    if not ok: fail = True
sys.exit(1 if fail else 0)
