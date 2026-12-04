#!/usr/bin/env python3
"""Post a Story video (made by story_card.py) to @mostik_language. usage: post_story.py file.mp4 [--yes]"""
import sys, pathlib, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import comments
f = pathlib.Path(sys.argv[1]).resolve()
if "--yes" not in sys.argv: print("dry run:", f); sys.exit(0)
st = comments.api().publish_story_file(str(f))
log = pathlib.Path(__file__).parent / "story-log.md"
with log.open("a") as fh: fh.write(f"| {dt.datetime.now():%Y-%m-%d %H:%M} | {f.name} | {st['media_id']} |\n")
print("story posted:", st["media_id"])
