#!/usr/bin/env python3
"""Posts today's APPROVED reel to @messk.ai.support through the Composio REST API.
Nothing is posted unless: the repo variable LIVE is "true", the run is not a dry run,
today's schedule entry has approved=true, it has not been posted, the connected
Instagram account really is messk.ai.support, and the video URL is reachable."""
import json, os, sys, time, urllib.request, urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo

IG_USER_ID = "29582252791394607"
IG_USERNAME = "messk.ai.support"
BASE = "https://backend.composio.dev/api/v3/tools/execute/"
KEY = os.environ.get("COMPOSIO_API_KEY", "")
ACC = os.environ.get("COMPOSIO_ACCOUNT_ID", "")
UID = os.environ.get("COMPOSIO_USER_ID", "")
REPO = os.environ["REPO"]
dry_input = os.environ.get("DRY_INPUT", "")
dry = (os.environ.get("LIVE", "").lower() != "true") or dry_input.lower() == "true"

def call(slug, args):
    body = {"arguments": args}
    if ACC:
        body["connected_account_id"] = ACC
    if UID:
        body["user_id"] = UID
    req = urllib.request.Request(BASE + slug, data=json.dumps(body).encode(),
        headers={"x-api-key": KEY, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"successful": False, "error": f"HTTP {e.code}: {e.read().decode()[:400]}"}

def find_id(obj):
    """return the first 'id' string found in a nested tool response"""
    if isinstance(obj, dict):
        if isinstance(obj.get("id"), str):
            return obj["id"]
        for v in obj.values():
            r = find_id(v)
            if r: return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_id(v)
            if r: return r

today = datetime.now(ZoneInfo("Asia/Nicosia")).strftime("%Y-%m-%d")
schedule = json.load(open("schedule.json"))
posted = json.load(open("posted.json"))
print(f"today (Nicosia) {today}; dry_run={dry}")
entry = next((e for e in schedule if e["date"] == today), None)
if not entry:
    print("no entry for today, nothing to do"); sys.exit(0)
if not entry.get("approved"):
    print("entry not approved, nothing posted"); sys.exit(0)
if today in posted:
    print("already posted today:", posted[today]); sys.exit(0)

url = f"https://raw.githubusercontent.com/{REPO}/main/{entry['video']}"
try:
    h = urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30)
    print("video reachable:", h.status, h.headers.get("Content-Type"), h.headers.get("Content-Length"))
except Exception as e:
    print("video NOT reachable:", url, e); sys.exit(1)
caption = open(entry["caption"], encoding="utf-8").read().strip()

if not KEY:
    print("COMPOSIO_API_KEY secret is missing"); sys.exit(1)
info = call("INSTAGRAM_GET_USER_INFO", {"ig_user_id": IG_USER_ID, "fields": "id,username"})
print("account check:", json.dumps(info)[:300])
uname = json.dumps(info)
if IG_USERNAME not in uname:
    print("ABORT: connected account is not", IG_USERNAME); sys.exit(1)
if dry:
    print("DRY RUN: all checks passed, would post", entry["video"]); sys.exit(0)

c = call("INSTAGRAM_POST_IG_USER_MEDIA", {"ig_user_id": IG_USER_ID, "media_type": "REELS",
        "video_url": url, "caption": caption, "share_to_feed": True})
print("container:", json.dumps(c)[:300])
cid = find_id(c.get("data", {}))
if not c.get("successful") or not cid:
    sys.exit(1)
for i in range(14):
    time.sleep(30)
    p = call("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", {"ig_user_id": IG_USER_ID, "creation_id": cid})
    print("publish try", i + 1, json.dumps(p)[:300])
    if p.get("successful"):
        posted[today] = {"video": entry["video"], "media": find_id(p.get("data", {}))}
        json.dump(posted, open("posted.json", "w"), indent=1)
        print("POSTED"); sys.exit(0)
print("could not publish; container may have errored"); sys.exit(1)
