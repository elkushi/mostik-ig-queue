#!/usr/bin/env python3
"""Cron entry point (every 5 min): publish Reels from schedule.json whose time has come.
Skips folders with posted.txt; never posts something more than 3 h late (sends nothing, logs it).
Log: staging/post_due.log"""
import json, subprocess, sys, datetime as dt
from pathlib import Path
HERE = Path(__file__).parent; BASE = HERE / "../../mostik/social-media/Mostik_instagram"
LOG = HERE / "staging/post_due.log"; LOG.parent.mkdir(exist_ok=True)
def log(m): LOG.open("a").write(f"{dt.datetime.now():%Y-%m-%d %H:%M} {m}\n")
now = dt.datetime.now()
for p in json.loads((HERE / "schedule.json").read_text())["posts"]:
    if p["folder"].startswith("carousels/"): continue  # carousels need public URLs: cloud publisher only
    at = dt.datetime.strptime(p["at"], "%Y-%m-%d %H:%M"); f = (BASE / p["folder"]).resolve()
    if (f / "posted.txt").exists() or now < at: continue
    if now - at > dt.timedelta(hours=3): log(f"SKIP too late: {p['folder']} (was due {p['at']})"); continue
    lock = HERE / "staging/post_due.lock"
    if lock.exists() and (now.timestamp() - lock.stat().st_mtime) < 1800: log("busy, another post running"); sys.exit(0)
    lock.write_text(p["folder"])
    try:
        # schedule entry options (2026-12-04): "trial": "SS_PERFORMANCE"|"MANUAL" (Trial Reel, no Story), "ai_label": true
        cmd = [sys.executable, str(HERE / "post_local.py"), str(f), "--yes"] + (["--trial", p["trial"]] if p.get("trial") else ["--story"]) + (["--ai-label"] if p.get("ai_label") else [])
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1500)
        log(f"{'OK' if r.returncode == 0 else 'FAIL'} {p['folder']}: {(r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout + r.stderr).strip() else ''}")
    finally:
        lock.unlink(missing_ok=True)
    break  # one post per run
