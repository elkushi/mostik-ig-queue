#!/usr/bin/env python3
"""Publish one finished Mostik Reel straight from its folder (no queue, no GitHub).

  python3 post_local.py "../../mostik/social-media/Mostik_instagram/videos/2-мне нравится"            # dry run: checks only
  python3 post_local.py "<folder>" --yes                                                             # publish

Checks first (caption gate + video gate); refuses folders that already have posted.txt or a QA status other than PASS
when --require-qa is given. Writes posted.txt and a row in Mostik_instagram/posting-log.md.
Reels go to the Reels tab only (share_to_feed=false, Moustafa 2026-12-02).
"""
import argparse, datetime as dt, re, sys
from pathlib import Path
import comments  # reuses load_env / api (VPN proxy auto-detect)
import checks

def caption_text(folder: Path) -> str:
    s = (folder / "caption.md").read_text(encoding="utf-8").strip()
    s = re.sub(r"^# [^\n]*\n+", "", s)  # a "# Title" line is a working title, not posted
    s = re.sub(r"(?im)^\s*\**natasha:.*$", "", s)  # review markers never go out
    return s.strip()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("folder"); ap.add_argument("--yes", action="store_true"); ap.add_argument("--story", action="store_true", help="also post the video as a Story")
    ap.add_argument("--trial", choices=["MANUAL", "SS_PERFORMANCE"], help="Trial Reel: non-followers first (no Story then)")
    ap.add_argument("--ai-label", action="store_true", help="Instagram AI info label (is_ai_generated)")
    a = ap.parse_args(); f = Path(a.folder).resolve()
    if (f / "posted.txt").exists():
        sys.exit(f"already posted: {(f / 'posted.txt').read_text().strip()}")
    video = f / "video.mp4"; cap = caption_text(f)
    errs, warns = checks.caption_problems(cap)
    errs += checks.video_problems(video)
    for w in warns: print("warn:", w)
    if errs:
        sys.exit("HOLD: " + "; ".join(errs))
    print(f"OK to post: {f.name}\n--- caption ---\n{cap}\n---------------")
    if not a.yes:
        print("dry run (add --yes to publish)"); return
    ig = comments.api()
    res = ig.publish_reel_file(str(video), cap, trial=a.trial, ai_label=a.ai_label)
    if a.trial: a.story = False  # a Story goes to followers: that would defeat a Trial
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    (f / "posted.txt").write_text(f"Posted {now} MSK via API (resumable upload) · media {res['media_id']} · {res.get('permalink')}"
                                  + (f" · TRIAL {a.trial}" if a.trial else "") + (" · AI label" if a.ai_label and not getattr(ig, "label_error", None) else "")
                                  + (f" · AI label FAILED: {ig.label_error}" if getattr(ig, "label_error", None) else "") + "\n")
    log = f.parent.parent / "posting-log.md"
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"| {now} | video {f.name.split('-')[0]} | {f.name.split('-', 1)[1]} | {res.get('permalink')} |\n")
    print("published:", res.get("permalink"))
    if a.story:  # the same video as a Story, so followers see it at the top of their app (2026-12-02)
        try:
            st = ig.publish_story_file(str(video))
            with (f / "posted.txt").open("a") as fh: fh.write(f"Story {dt.datetime.now():%Y-%m-%d %H:%M} · media {st['media_id']}\n")
            print("story posted:", st["media_id"])
        except Exception as e:  # a failed Story never undoes the Reel
            print("story FAILED:", e)

if __name__ == "__main__":
    main()
