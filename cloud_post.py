#!/usr/bin/env python3
"""Cloud publisher (GitHub Actions, every 15 min): posts what cloud/schedule.json says is due.
Entries: {"at": "YYYY-MM-DD HH:MM" (Moscow time), "type": "reel"|"carousel"|"story", "id": "<folder in cloud/posts>", "story": true}
- reel: posts cloud/posts/<id>/video.mp4 with caption.txt (Reels tab only), then the same video as a Story if "story" is true
- carousel: posts cloud/posts/<id>/slides/*.jpg (2-10, 1080x1350) via their public raw.githubusercontent URLs, caption.txt
- story: posts cloud/posts/<id>/story.mp4
Never posts something more than 3 h late. Records results in cloud/posted.json (committed back by the workflow).
usage: cloud_post.py [--dry-run] [--now "YYYY-MM-DD HH:MM"]"""
import json, os, sys, subprocess, datetime as dt
from pathlib import Path
from igapi import Instagram, IgError
HERE = Path(__file__).parent; C = HERE / "cloud"; MSK = dt.timezone(dt.timedelta(hours=3))
REPO = os.environ.get("GITHUB_REPOSITORY", "elkushi/mostik-ig-queue"); BRANCH = os.environ.get("GITHUB_REF_NAME", "main")
def main():
    dry = "--dry-run" in sys.argv
    now = dt.datetime.now(MSK).replace(tzinfo=None)
    if "--now" in sys.argv: now = dt.datetime.strptime(sys.argv[sys.argv.index("--now") + 1], "%Y-%m-%d %H:%M")
    sched = json.loads((C / "schedule.json").read_text())["posts"]
    pf = C / "posted.json"; posted = json.loads(pf.read_text()) if pf.exists() else {}
    cfg = json.loads((HERE / "config.json").read_text())
    ig = None if dry else Instagram(os.environ["IG_TOKEN"], os.environ["IG_USER_ID"], cfg["api_host"], cfg.get("api_version", ""))
    done_any = False
    for e in sorted(sched, key=lambda e: e["at"]):
        key = f'{e["at"]}|{e["id"]}|{e["type"]}'
        at = dt.datetime.strptime(e["at"], "%Y-%m-%d %H:%M")
        if key in posted or now < at: continue
        if now - at > dt.timedelta(hours=3):
            posted[key] = {"status": "skipped-late", "checked": f"{now:%Y-%m-%d %H:%M}"}; continue
        d = C / "posts" / e["id"]; cap = (d / "caption.txt").read_text(encoding="utf-8").strip() if (d / "caption.txt").exists() else ""
        print(("DRY " if dry else "") + f"posting {e['type']} {e['id']} (due {e['at']})")
        if dry:
            if e["type"] == "reel" and not (d / "video.mp4").exists():
                ok = subprocess.run(["gh", "release", "view", "media-reels", "--repo", REPO, "--json", "assets", "-q", f'[.assets[].name] | index("{e["id"]}.mp4") != null'], capture_output=True, text=True).stdout.strip()
                print("   video in release:", ok or "NO")
            continue
        try:
            if e["type"] == "reel":
                if not (d / "video.mp4").exists():  # videos live as release assets, not in git (sync_cloud.py)
                    subprocess.run(["gh", "release", "download", "media-reels", "--repo", REPO, "-p", f"{e['id']}.mp4", "-O", str(d / "video.mp4"), "--clobber"], check=True)
                try:
                    r = ig.publish_reel_file(str(d / "video.mp4"), cap, trial=e.get("trial"), ai_label=bool(e.get("ai_label")), share_to_feed=bool(e.get("grid")))
                    route = "upload"
                except IgError as x:  # 2026-12-09: resumable upload gave ProcessingFailedError on files Instagram accepts by URL
                    if "upload failed" not in str(x): raise
                    print("   direct upload failed, trying the URL route:", str(x)[:120])
                    url = f"https://github.com/{REPO}/releases/download/media-reels/{e['id']}.mp4"
                    r = ig.publish_reel(url, cap, trial=e.get("trial"), ai_label=bool(e.get("ai_label")), share_to_feed=bool(e.get("grid"))); route = "url"
                rec = {"status": "ok", "media_id": r["media_id"], "permalink": r.get("permalink"), "route": route}
                if e.get("story"):
                    try: rec["story_id"] = ig.publish_story_file(str(d / "video.mp4"))["media_id"]
                    except IgError as x: rec["story_error"] = str(x)[:200]
            elif e["type"] == "carousel":
                slides = sorted((d / "slides").glob("*.jpg"))
                urls = [f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/cloud/posts/{e['id']}/slides/{s.name}" for s in slides]
                r = ig.publish_carousel(urls, cap); rec = {"status": "ok", "media_id": r["media_id"], "permalink": r.get("permalink")}
            elif e["type"] == "story":
                r = ig.publish_story_file(str(d / "story.mp4")); rec = {"status": "ok", "media_id": r["media_id"]}
            else:
                rec = {"status": "error", "error": "unknown type"}
        except (IgError, subprocess.CalledProcessError) as x:
            rec = {"status": "error", "error": str(x)[:300]}
        rec["at"] = f"{dt.datetime.now(MSK):%Y-%m-%d %H:%M}"; posted[key] = rec; done_any = True
        print(json.dumps(rec, ensure_ascii=False))
        break  # one post per run keeps runs short; the next run takes the next one
    if not dry: pf.write_text(json.dumps(posted, ensure_ascii=False, indent=1))  # a dry run (often with --now in the future) must never mark real posts skipped-late
    if any(v.get("status") == "error" for k, v in posted.items() if v.get("at", "").startswith(f"{now:%Y-%m-%d}")): sys.exit(1)  # GitHub emails on failure
main()
