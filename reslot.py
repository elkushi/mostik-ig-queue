#!/usr/bin/env python3
"""Re-slot missed Mostik posts instead of losing them (publisher, after any outage).
A post is "missed" when it was not posted ok and its time is >3 h ago or cloud/posted.json marks it skipped-late / error.
Each lane keeps its own grid (MSK): trial Reels 10:00 · 23:00 | normal Reels 13:00 · 17:00 · 21:00 | carousels 15:00 · 19:00.
Missed posts go into the lane's next slots in their original order; each displaced post moves to the next slot,
and the cascade stops at the first empty slot. So gaps absorb the shift and dated posts later on stay put.
Posts off the grid (e.g. an 11:00 pinned carousel) are never displaced.
usage: reslot.py [--dry-run] [--now "YYYY-MM-DD HH:MM"]   then: sync_cloud.py && ./push_cloud.sh"""
import json, sys, hashlib, datetime as dt
from pathlib import Path
HERE = Path(__file__).parent; BASE = (HERE / "../../mostik/social-media/Mostik_instagram").resolve()
MSK = dt.timezone(dt.timedelta(hours=3)); FMT = "%Y-%m-%d %H:%M"
GRID = {"trial": ["10:00", "23:00"], "normal": ["13:00", "17:00", "21:00"], "carousel": ["15:00", "19:00"]}

def lane(e): return "trial" if e.get("trial") else "carousel" if e["folder"].startswith("carousels/") else "normal"
def pid(e):
    f = (BASE / e["folder"]).resolve(); kind = "carousel" if e["folder"].startswith("carousels/") else "reel"
    return f"{kind}-{hashlib.md5(str(f.relative_to(BASE)).encode()).hexdigest()[:10]}"

def slots(lane_name, start):
    d = start.date()
    while True:
        for t in GRID[lane_name]:
            s = dt.datetime.strptime(f"{d} {t}", FMT)
            if s >= start: yield s
        d += dt.timedelta(days=1)

def main():
    dry = "--dry-run" in sys.argv
    now = dt.datetime.now(MSK).replace(tzinfo=None)
    if "--now" in sys.argv: now = dt.datetime.strptime(sys.argv[sys.argv.index("--now") + 1], FMT)
    S = json.loads((HERE / "schedule.json").read_text()); L = S["posts"]
    posted = json.loads((HERE / "cloud/posted.json").read_text())
    ok = {k.split("|")[1] for k, v in posted.items() if v.get("status") == "ok"}
    bad = {(k.split("|")[0], k.split("|")[1]) for k, v in posted.items() if v.get("status") in ("skipped-late", "error")}
    start = now + dt.timedelta(minutes=20); moved = []
    for ln in GRID:
        mine = sorted([e for e in L if lane(e) == ln and pid(e) not in ok and not (BASE / e["folder"] / "posted.txt").exists()], key=lambda e: e["at"])
        carry = [e for e in mine if dt.datetime.strptime(e["at"], FMT) < now - dt.timedelta(hours=3) or (e["at"], pid(e)) in bad]
        if not carry: continue
        at_slot = {e["at"]: e for e in mine if e not in carry}
        for s in slots(ln, start):
            if not carry: break
            key = s.strftime(FMT); occupant = at_slot.pop(key, None)
            e = carry.pop(0); moved.append((e["at"], key, e["folder"])); e["at"] = key
            if occupant: carry.append(occupant)
    for old, new, f in moved: print(f"{old} -> {new}  {f}")
    if not moved: print("nothing missed")
    if moved and not dry:
        L.sort(key=lambda e: e["at"]); (HERE / "schedule.json").write_text(json.dumps(S, ensure_ascii=False, indent=2))
main()
