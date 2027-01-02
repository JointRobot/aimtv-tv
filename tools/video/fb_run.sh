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

# The Graph id is NOT the number in the page's web URL (61572144958268).
export FB_PAGE_ID="${FB_PAGE_ID:-572970375895953}"

# The Graph API Explorer hands out a USER token by default and only gives a
# page token if its "User or Page" selector is set -- and it silently reverts.
# Rather than rely on whoever is pasting to notice, accept either: if what we
# hold is a user token, trade it for the page's own token here. The page token
# never has to cross a clipboard, which is where three pastes of the wrong
# value came from in the first place.
python3 - <<'PYEOF' || exit 1
import json, sys, urllib.request, urllib.error, os, pathlib

page_id = os.environ["FB_PAGE_ID"]
p = pathlib.Path(".fbtok")
tok = p.read_text().strip()

# Pasting into the Cloud Shell terminal has repeated the clipboard 3x and 4x
# on this setup, producing a clean-looking string that Facebook rejects as
# malformed. If the value is an exact repetition, keep one copy.
def unrepeat(s):
    # Reduce until stable: 4 copies fold to 2, then 2 fold to 1.
    changed = True
    while changed:
        changed = False
        for k in range(2, 11):
            if len(s) % k == 0:
                unit = len(s) // k
                if unit and s == s[:unit] * k:
                    s = s[:unit]
                    changed = True
                    break
    return s

trimmed = unrepeat(tok)
if trimmed != tok:
    print(f"  paste was repeated, trimmed {len(tok)} -> {len(trimmed)} bytes")
    tok = trimmed
    p.write_text(tok)
    p.chmod(0o600)

def graph(path):
    r = urllib.request.Request("https://graph.facebook.com/v21.0/" + path,
                               headers={"Authorization": "Bearer " + tok})
    try:
        return json.load(urllib.request.urlopen(r))
    except urllib.error.HTTPError as e:
        print("  graph error:", e.read()[:200].decode("utf8", "replace"))
        sys.exit(1)

me = graph("me?fields=id,name")
if me.get("id") == page_id:
    print("  already a page token for", me.get("name"))
    sys.exit(0)

print("  holding a user token for", me.get("name"), "- exchanging")
for pg in graph("me/accounts?fields=id,name,access_token").get("data", []):
    print("   page:", pg["id"], pg["name"])
    if pg["id"] == page_id:
        p.write_text(pg["access_token"])
        p.chmod(0o600)
        print("  page token stored,", len(pg["access_token"]), "bytes")
        sys.exit(0)
print("  AIMTV not among this user's pages -- aborting")
sys.exit(1)
PYEOF

export FB_PAGE_TOKEN="$(cat .fbtok)"
who=$(curl -s -H "Authorization: Bearer $FB_PAGE_TOKEN" \
      "https://graph.facebook.com/v21.0/me?fields=id,name")
echo "token identifies: $who"
case "$who" in
  *"$FB_PAGE_ID"*) ;;
  *) echo "token still does not match FB_PAGE_ID -- aborting"; exit 1 ;;
esac

args=(--all)
[ "$MODE" = "draft" ] && args+=(--draft)
[ "$LIMIT" != "0" ] && args+=(--limit "$LIMIT")

python3 fb_upload.py "${args[@]}"
echo "=== $(date -Is) done ==="
