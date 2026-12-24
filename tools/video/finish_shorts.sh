#!/bin/bash
# Move the transferred Shorts next to the uploader and post them.
#
# Written to be run detached (setsid nohup ... &) and watched through its log,
# because Cloud Shell drops its connection often enough that any multi-minute
# job typed straight into the terminal is a coin toss. Re-running is safe:
# uploaded_shorts.json makes the upload resumable, and the copy is idempotent.
set -u

LOG=/tmp/finish_shorts.log
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start ==="

SRC=/opt/aimtv-tv/tools/video/shorts
DST=~/aimtv-tv/tools/video/shorts

cd ~/aimtv-tv || { echo "no checkout at ~/aimtv-tv"; exit 1; }

# Latest uploader: --shorts and the never-public list live on this branch.
git fetch -q origin claude/video-tooling || { echo "fetch failed"; exit 1; }
git checkout FETCH_HEAD -- tools/video/upload.py || { echo "checkout failed"; exit 1; }
echo "uploader updated"

if [ -d "$SRC" ]; then
    mkdir -p "$DST"
    sudo cp -a "$SRC"/. "$DST"/
    sudo chown -R "$(id -un)" "$DST"
    echo "copied from $SRC"
fi

n=$(ls "$DST"/*.mp4 2>/dev/null | wc -l)
echo "$n shorts in place"
[ "$n" -gt 0 ] || { echo "nothing to upload"; exit 1; }

cd tools/video || exit 1
python3 upload.py --shorts
echo "=== $(date -Is) done ==="
