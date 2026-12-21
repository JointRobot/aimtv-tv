#!/usr/bin/env bash
# Prepare a throwaway render box and work through the queue.
# Runs as root from the instance startup script. Logs to /var/log/aimtv-render.log
set -euo pipefail
exec >>/var/log/aimtv-render.log 2>&1
echo "=== render box starting $(date -u) ==="

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq ffmpeg python3-pil python3-numpy fontconfig git >/dev/null
echo "deps installed, $(nproc) cores"

cd /opt
rm -rf aimtv-tv
git clone -q --depth 1 -b claude/video-tooling https://github.com/JointRobot/aimtv-tv.git aimtv-tv
cd /opt/aimtv-tv/tools/video

mkdir -p /root/.fonts && cp -f fonts/*.ttf /root/.fonts/ && fc-cache -f >/dev/null
rm -f _fontcal.json          # metrics are measured per machine, never inherited
echo "fonts: $(fc-match Anton | cut -d: -f1) / $(fc-match Caveat | cut -d: -f1)"

# One job at a time would waste 15 of 16 cores, but x264 already threads, so
# three concurrent renders is the point where the box saturates without the
# filter graphs starving each other.
render() {
  echo "--- $1 $(date -u +%H:%M:%S) ---"
  python3 "$1" || echo "FAILED $1"
}
render batch_static.py
render batch_shorts.py
render batch.py 999999

echo "=== queue finished $(date -u) ==="
touch /opt/aimtv-tv/tools/video/RENDER_DONE
