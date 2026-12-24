#!/bin/bash
# Copy the 7 Katha films from the render box and upload them to YouTube.
#
# Runs on aimtv-stream, which holds the YouTube credentials. Written to be
# launched detached and watched through its log: Cloud Shell drops often
# enough that a multi-minute job typed into a terminal is a coin toss.
# Re-running is safe — the copy is idempotent and uploaded.json makes the
# upload resumable.
set -u

LOG=/tmp/finish_katha.log
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start ==="

RENDER=10.160.0.3           # aimtv-render, internal. NOT .7 (old wrong note).
PORT=8419
DST=~/aimtv-tv/tools/video/videos

cd ~/aimtv-tv || { echo "no checkout at ~/aimtv-tv"; exit 1; }

# Latest uploader: find_song must know the katha- prefix or every file here
# is skipped as NO METADATA without failing.
git fetch -q origin claude/video-tooling || { echo "fetch failed"; exit 1; }
git checkout FETCH_HEAD -- tools/video/upload.py || { echo "checkout failed"; exit 1; }
grep -q 'RENDER_PREFIXES' tools/video/upload.py || { echo "uploader too old, abort"; exit 1; }
echo "uploader updated"

mkdir -p "$DST"
cd "$DST" || exit 1
before=$(ls katha-*.mp4 2>/dev/null | wc -l)
wget -q -r -np -nH -A 'katha-*.mp4' "http://$RENDER:$PORT/"
after=$(ls katha-*.mp4 2>/dev/null | wc -l)
echo "katha files: $before -> $after"
[ "$after" -gt 0 ] || { echo "nothing copied, abort"; exit 1; }
du -ch katha-*.mp4 | tail -1

cd ~/aimtv-tv/tools/video || exit 1
# No --publish: these go up private so the first one can be looked at before
# any of them are public. Already-uploaded slugs are skipped via uploaded.json.
python3 upload.py
echo "=== $(date -Is) done ==="
