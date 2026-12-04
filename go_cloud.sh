#!/usr/bin/env bash
# Switch posting to GitHub's servers (laptop can be off). Needs: ~/.local/bin/gh auth login done once.
set -euo pipefail
cd "$(dirname "$0")"; GH=~/.local/bin/gh; REPO=elkushi/mostik-ig-queue
$GH auth status >/dev/null || { echo "Run first: $GH auth login"; exit 1; }
set -a; . ./.env; set +a
printf '%s' "$IG_TOKEN" | $GH secret set IG_TOKEN --repo $REPO
printf '%s' "$IG_USER_ID" | $GH secret set IG_USER_ID --repo $REPO
python3 sync_cloud.py
git add cloud cloud_post.py sync_cloud.py go_cloud.sh .github/workflows igapi.py config.json comments.py post_local.py post_due.py schedule.json stories/story_card.py stories/post_story.py
git commit -qm "cloud publisher: Reels, Stories and carousels post from GitHub Actions" || true
git -c credential.helper= -c "credential.helper=!$GH auth git-credential" push -q origin main
$GH workflow run publish-cloud.yml --repo $REPO -f dry_run=true && echo "dry run started: $GH run list --repo $REPO --workflow publish-cloud.yml"
# one publisher only: remove the laptop cron so nothing posts twice
( crontab -l 2>/dev/null | grep -v "ig-autopilot/post_due.py" ) | crontab - && echo "laptop cron removed; GitHub posts from now on"
