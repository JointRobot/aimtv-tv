#!/bin/bash
# Upload the AIMTV catalogue to the Facebook page, from the stream box.
#
#   ./fb_run.sh draft 3     # first 3, unpublished, to eyeball on the page
#   ./fb_run.sh live 0      # everything remaining, published
#
# Detached-friendly and resumable: fb_uploaded.json records what went, so a
# re-run never double-posts and an interrupted run picks up where it stopped.
# Cloud Shell drops often enough that this must not depend on the terminal.
set -u

MODE="${1:-draft}"
LIMIT="${2:-3}"
LOG=/tmp/fb_run.log
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start mode=$MODE limit=$LIMIT ==="

cd ~/aimtv-tv/tools/video || { echo "no tools/video"; exit 1; }

[ -s .fbtok ] || { echo "no .fbtok on this box"; exit 1; }
export FB_PAGE_ID="${FB_PAGE_ID:-572970375895953}"
export FB_PAGE_TOKEN="$(cat .fbtok)"

# The Graph id is NOT the number in the page's web URL (61572144958268).
# Confirm the token really drives the AIMTV page before sending 4 GB at it.
who=$(curl -s -H "Authorization: Bearer $FB_PAGE_TOKEN" \
      "https://graph.facebook.com/v21.0/me?fields=id,name")
echo "token identifies: $who"
case "$who" in
  *"$FB_PAGE_ID"*) ;;
  *) echo "token does not match FB_PAGE_ID -- aborting"; exit 1 ;;
esac

args=(--all)
[ "$MODE" = "draft" ] && args+=(--draft)
[ "$LIMIT" != "0" ] && args+=(--limit "$LIMIT")

python3 fb_upload.py "${args[@]}"
echo "=== $(date -Is) done ==="
