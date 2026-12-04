#!/usr/bin/env python3
"""Comments on @mostik_language: list new ones, post approved replies.

  python3 comments.py inbox [--days 7]        new comments (not answered by us) -> staging/comments/inbox.json
  python3 comments.py reply --file replies.json  post replies: [{"comment_id": "...", "text": "..."}]
  python3 comments.py hide COMMENT_ID          hide spam / abuse

Usernames are fetched only to address the reply and are never written to git-tracked files.
From Russia the Meta API needs the VPN proxy: HTTPS_PROXY=http://127.0.0.1:10809 (set automatically if unset and the port is open).
"""
import argparse, json, os, socket, sys, time, datetime as dt
from pathlib import Path
from igapi import Instagram, IgError

HERE = Path(__file__).parent
STAGING = HERE / "staging" / "comments"
CFG = json.loads((HERE / "config.json").read_text())

def load_env():
    for line in (HERE / ".env").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip())
    if not os.environ.get("HTTPS_PROXY") and not os.environ.get("GITHUB_ACTIONS"):
        try:
            socket.create_connection(("127.0.0.1", 10809), 1).close()
            os.environ["HTTPS_PROXY"] = "http://127.0.0.1:10809"
        except OSError:
            pass

def api():
    load_env()
    return Instagram(os.environ["IG_TOKEN"], os.environ["IG_USER_ID"], CFG["api_host"], CFG.get("api_version", ""))

def cmd_inbox(a):
    ig = api(); me = ig.whoami().get("username")
    since = time.time() - a.days * 86400
    out = []
    for m in ig.list_media(a.posts):
        if dt.datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00")).timestamp() < since - 60 * 86400:
            continue
        page = ig.get(f"{m['id']}/comments", fields="id,text,timestamp,username,like_count,replies{username,text}", limit=50)
        for c in page.get("data", []):
            ts = dt.datetime.fromisoformat(c["timestamp"].replace("Z", "+00:00")).timestamp()
            if ts < since or c.get("username") == me:
                continue
            answered = any(r.get("username") == me for r in c.get("replies", {}).get("data", []))
            if answered and not a.all:
                continue
            out.append({"comment_id": c["id"], "post": m.get("permalink"), "post_caption": (m.get("caption") or "")[:120],
                        "username": c.get("username"), "text": c.get("text"), "time": c["timestamp"],
                        "likes": c.get("like_count", 0), "answered": answered})
    STAGING.mkdir(parents=True, exist_ok=True)
    (STAGING / "inbox.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"{len(out)} comment(s) to answer -> {STAGING / 'inbox.json'}")
    for c in out:
        print(f"- {c['comment_id']} | {c['text'][:90]!r}")

def cmd_reply(a):
    ig = api()
    items = json.loads(Path(a.file).read_text())
    log = STAGING / "replied.jsonl"; STAGING.mkdir(parents=True, exist_ok=True)
    for it in items:
        if not it.get("approved", True):
            continue
        try:
            r = ig.post(f"{it['comment_id']}/replies", message=it["text"])
            print(f"replied {it['comment_id']} -> {r.get('id')}")
            with log.open("a") as f:
                f.write(json.dumps({"comment_id": it["comment_id"], "reply_id": r.get("id"), "text": it["text"],
                                    "at": dt.datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
        except IgError as e:
            print(f"FAILED {it['comment_id']}: {e}", file=sys.stderr)
        time.sleep(a.gap)

def cmd_hide(a):
    print(api().post(a.comment_id, hide="true"))

if __name__ == "__main__":
    p = argparse.ArgumentParser(); sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("inbox"); i.add_argument("--days", type=int, default=7); i.add_argument("--posts", type=int, default=30); i.add_argument("--all", action="store_true")
    r = sub.add_parser("reply"); r.add_argument("--file", required=True); r.add_argument("--gap", type=float, default=20)
    h = sub.add_parser("hide"); h.add_argument("comment_id")
    a = p.parse_args(); {"inbox": cmd_inbox, "reply": cmd_reply, "hide": cmd_hide}[a.cmd](a)
