#!/usr/bin/env python3
"""
Upload the rendered catalogue to YouTube.

Standard library only -- no pip install on the stream box, nothing to drift.

Auth is the OAuth device-code flow, because the client in the Cloud project is
a "TV and Limited Input" client and because this runs headless: there is no
browser here to catch a redirect. The flow prints a URL and a short code, a
human approves once, and the refresh token is kept at .secrets/token.json.

Quota, for reference (checked against Google's own calculator):
  videos.insert       1 unit, from a SEPARATE 100-calls/day bucket
  thumbnails.set      50 units   } these three share the
  playlists.insert    50 units   } 10,000-unit/day
  playlistItems.insert 50 units  } general bucket
So 29 videos + 7 playlists + 30 placements + 29 thumbnails is about 4,800
general units -- comfortable. The binding limit is the 100 inserts/day, not
the units. Quota resets at midnight Pacific.

Videos go up PRIVATE. Use --schedule to set publishAt instead, which drips
them out rather than dumping thirty videos into subscribers' feeds at once.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import mimetypes
import os
import random
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECRETS = HERE / ".secrets"
CLIENT = SECRETS / "client.json"
TOKEN = SECRETS / "token.json"
VIDEOS = HERE / "videos"
THUMBS = HERE / "thumbs"
STATE = HERE / "uploaded.json"
SHORTS = HERE / "shorts"
SHORT_STATE = HERE / "uploaded_shorts.json"
COVERS = HERE / "albums"

# Slugs that must never be made public by a bulk operation. --publish walks
# everything in uploaded.json, so without this list one careless run undoes a
# deliberate decision to keep a track back. Checked by --publish and --shorts
# alike: a Short is a trailer, and a trailer for a private video is a dead end.
NEVER_PUBLIC = {"better-way"}

DEVICE_URL = "https://oauth2.googleapis.com/device/code"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3"
# The device flow refuses youtube.force-ssl ("Invalid device flow scope"),
# even though the YouTube docs list it among the Data API scopes. These two
# are enough: youtube.upload covers videos.insert and thumbnails.set, and
# youtube covers playlists, playlistItems and playlistImages.
SCOPES = " ".join([
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
])
CHUNK = 8 * 1024 * 1024
CTX = ssl.create_default_context()


# ----------------------------------------------------------------- http

def _req(url, data=None, headers=None, method=None, raw=False, retries=5):
    """One HTTP call with backoff on the failures that are worth retrying."""
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, method=method)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, context=CTX, timeout=300) as r:
                body = r.read()
                if raw:
                    return r.status, dict(r.headers), body
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            body = e.read()
            # 308 is the resumable protocol's "keep going", not an error.
            if raw and e.code in (308, 200, 201):
                return e.code, dict(e.headers), body
            if e.code in (500, 502, 503, 504) and attempt < retries - 1:
                time.sleep((2 ** attempt) + random.random())
                continue
            if raw:
                return e.code, dict(e.headers), body
            raise RuntimeError(f"HTTP {e.code} {url}\n{body[:800].decode(errors='replace')}")
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries - 1:
                time.sleep((2 ** attempt) + random.random())
                continue
            raise
    raise RuntimeError("unreachable")


def _form(d):
    return urllib.parse.urlencode(d).encode()


# ----------------------------------------------------------------- auth

def _client():
    cfg = json.loads(CLIENT.read_text())
    return cfg[next(iter(cfg))]


def authorise() -> dict:
    c = _client()
    r = _req(DEVICE_URL, _form({"client_id": c["client_id"], "scope": SCOPES}),
             {"Content-Type": "application/x-www-form-urlencoded"})
    print("\n" + "=" * 58)
    print("  Open:  " + r["verification_url"])
    print("  Code:  " + r["user_code"])
    print("=" * 58 + "\n  waiting for approval...", flush=True)

    interval = max(5, int(r.get("interval", 5)))
    deadline = time.time() + int(r.get("expires_in", 1800))
    while time.time() < deadline:
        time.sleep(interval)
        res = _req(TOKEN_URL, _form({
            "client_id": c["client_id"], "client_secret": c["client_secret"],
            "device_code": r["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        }), {"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
        status, _, body = res
        data = json.loads(body) if body else {}
        if status == 200:
            data["obtained_at"] = time.time()
            SECRETS.mkdir(exist_ok=True)
            TOKEN.write_text(json.dumps(data))
            os.chmod(TOKEN, 0o600)
            print("  authorised\n")
            return data
        err = data.get("error")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            interval += 5
            continue
        raise RuntimeError(f"device flow failed: {data}")
    raise RuntimeError("device code expired before approval")


def access_token() -> str:
    if not TOKEN.is_file():
        return authorise()["access_token"]
    tok = json.loads(TOKEN.read_text())
    if time.time() < tok.get("obtained_at", 0) + tok.get("expires_in", 3600) - 120:
        return tok["access_token"]
    c = _client()
    fresh = _req(TOKEN_URL, _form({
        "client_id": c["client_id"], "client_secret": c["client_secret"],
        "refresh_token": tok["refresh_token"], "grant_type": "refresh_token",
    }), {"Content-Type": "application/x-www-form-urlencoded"})
    tok.update(fresh)
    tok["obtained_at"] = time.time()
    TOKEN.write_text(json.dumps(tok))
    os.chmod(TOKEN, 0o600)
    return tok["access_token"]


def auth_header():
    return {"Authorization": "Bearer " + access_token()}


# ----------------------------------------------------------------- upload

def upload_video(path: Path, meta: dict, publish_at: str | None) -> str:
    body = {
        "snippet": {
            "title": meta["title"],
            "description": meta["description"],
            "tags": meta.get("tags", [])[:60],
            "categoryId": "10",                 # Music
        },
        "status": {
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": False,
            "license": "youtube",
        },
    }
    if publish_at:
        body["status"]["publishAt"] = publish_at

    size = path.stat().st_size
    raw = json.dumps(body).encode()
    status, headers, resp = _req(
        f"{UPLOAD}/videos?uploadType=resumable&part=snippet,status",
        raw,
        {**auth_header(), "Content-Type": "application/json; charset=UTF-8",
         "X-Upload-Content-Length": str(size),
         "X-Upload-Content-Type": "video/mp4"},
        raw=True)
    if status not in (200, 201):
        raise RuntimeError(f"could not start upload ({status}): {resp[:500]}")
    session = headers.get("Location") or headers.get("location")
    if not session:
        raise RuntimeError("no resumable session URL returned")

    sent = 0
    with path.open("rb") as fh:
        while sent < size:
            fh.seek(sent)
            chunk = fh.read(CHUNK)
            end = sent + len(chunk) - 1
            st, hd, bd = _req(session, chunk, {
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {sent}-{end}/{size}",
            }, method="PUT", raw=True)
            if st in (200, 201):
                print(f"      100%")
                return json.loads(bd)["id"]
            if st == 308:
                # Trust the server's offset, never the local counter: a
                # partially received chunk makes them disagree.
                rng = hd.get("Range") or hd.get("range")
                sent = int(rng.split("-")[1]) + 1 if rng else sent + len(chunk)
                print(f"      {sent * 100 // size:3d}%", end="\r", flush=True)
                continue
            raise RuntimeError(f"chunk failed ({st}): {bd[:400]}")
    raise RuntimeError("upload ended without an id")


def set_thumbnail(video_id: str, image: Path) -> None:
    ctype = mimetypes.guess_type(image.name)[0] or "image/jpeg"
    st, _, bd = _req(f"{UPLOAD}/thumbnails/set?videoId={video_id}",
                     image.read_bytes(),
                     {**auth_header(), "Content-Type": ctype}, raw=True)
    if st not in (200, 201):
        print(f"      thumbnail refused ({st}): {bd[:200]}")


# ----------------------------------------------------------------- playlists

def _flatkey(s: str) -> str:
    """Separator-free key. render_static.py and this script disagree about
    where hyphens go ("Al-luminati HQ" -> al-luminati-hq vs alluminati-hq),
    so names are compared on alphanumerics alone."""
    return "".join(c for c in s.lower() if c.isalnum())


# Renderers prefix their output by album: static-<slug>.mp4 for the Score
# visualizers, katha-<slug>.mp4 for the deity films. Each new prefix has
# silently skipped a whole album until someone noticed, so they live here
# together and a new renderer adds one line rather than a new bug.
RENDER_PREFIXES = ("static-", "katha-")


def find_song(slug: str, by_slug: dict) -> dict | None:
    """Resolve a video filename to its song, whichever renderer wrote it."""
    candidates = [slug]
    for p in RENDER_PREFIXES:
        if slug.startswith(p):
            candidates.append(slug[len(p):])
    flat = {_flatkey(k): v for k, v in by_slug.items()}
    for c in candidates:
        hit = by_slug.get(c) or flat.get(_flatkey(c))
        if hit:
            return hit
    return None


def ensure_playlist(title: str, description: str, cache: dict,
                    cover: Path | None = None) -> str:
    if title in cache:
        return cache[title]
    existing = _req(f"{API}/playlists?part=snippet&mine=true&maxResults=50",
                    headers=auth_header())
    for item in existing.get("items", []):
        if item["snippet"]["title"] == title:
            cache[title] = item["id"]
            return item["id"]
    made = _req(f"{API}/playlists?part=snippet,status",
                json.dumps({"snippet": {"title": title,
                                        "description": description},
                            "status": {"privacyStatus": "public"}}).encode(),
                {**auth_header(), "Content-Type": "application/json"})
    cache[title] = made["id"]
    if cover and cover.is_file():
        set_playlist_cover(made["id"], cover)
    return made["id"]


def set_playlist_cover(playlist_id: str, image: Path) -> None:
    """Attach the album cover as the playlist's hero image.

    playlistImages wants a square under 2MB; the covers are 1400x1400. This is
    a separate resource from video thumbnails and has its own insert method --
    there is no way to set it through playlists.update.
    """
    meta = json.dumps({"snippet": {"playlistId": playlist_id,
                                   "type": "hero"}}).encode()
    boundary = "----aimtv" + str(int(time.time() * 1000))
    body = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
        .encode() + meta + f"\r\n--{boundary}\r\nContent-Type: image/jpeg\r\n\r\n"
        .encode() + image.read_bytes() + f"\r\n--{boundary}--\r\n".encode())
    st, _, bd = _req(
        f"{UPLOAD}/playlistImages?uploadType=multipart&part=snippet", body,
        {**auth_header(),
         "Content-Type": f"multipart/related; boundary={boundary}"}, raw=True)
    if st not in (200, 201):
        print(f"      playlist cover refused ({st}): {bd[:200]}")


def add_to_playlist(playlist_id: str, video_id: str) -> None:
    _req(f"{API}/playlistItems?part=snippet",
         json.dumps({"snippet": {
             "playlistId": playlist_id,
             "resourceId": {"kind": "youtube#video", "videoId": video_id},
         }}).encode(),
         {**auth_header(), "Content-Type": "application/json"})


# ----------------------------------------------------------------- main

# Playlists created under an earlier name. The album cover has always read
# OLD GUARDS; the playlist was the thing that was wrong.
RENAMES = {"Guards": "Old Guards", "Tamil": "Regional"}

ALBUM_TITLES = {
    "tech": ("Love and Technology", "Songs about falling for people through screens."),
    "leaf": ("Leaf and Let Leaf", "Smoke, slowness and the long exhale."),
    "69": ("69", "Relationships, in all their states of repair."),
    "guards": ("Old Guards", "Power, noise and the people who hold the gate."),
    "hindi": ("Hindi", "Hindi tracks from AIMTV."),
    "devotional": ("Katha", "Mythology and devotion, retold."),
    "regional": ("Regional", "Tamil, Kannada and Malayalam tracks from AIMTV."),
    "score": ("Score", "Lyric-free instrumentals \u2014 the Joint Robot score."),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--schedule", action="store_true",
                    help="set publishAt instead of leaving videos private")
    ap.add_argument("--per-day", type=int, default=2)
    ap.add_argument("--start-hour", type=int, default=18, help="IST hour")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--playlists", action="store_true", default=True)
    ap.add_argument("--auth-only", action="store_true")
    ap.add_argument("--artwork", action="store_true",
                    help="set thumbnails and playlist covers "
                         "on videos already uploaded")
    ap.add_argument("--list", action="store_true",
                    help="read-only: playlists and privacy")
    ap.add_argument("--shorts", action="store_true",
                    help="upload shorts/*.mp4, each linked to its full video")
    ap.add_argument("--publish", action="store_true",
                    help="flip everything in uploaded.json to public")
    ap.add_argument("--retag", action="store_true",
                    help="rewrite tags and hashtags on uploaded videos")
    ap.add_argument("--sections", action="store_true",
                    help="lay the albums out as channel shelves, in order")
    ap.add_argument("--move", metavar="SLUG",
                    help="move this track within its playlist")
    ap.add_argument("--before", metavar="SLUG",
                    help="place the moved track immediately before this one")
    ap.add_argument("--private", metavar="SLUG",
                    help="take one video back to private (reversible)")
    a = ap.parse_args()

    if a.auth_only:
        access_token()
        print("token ready")
        return

    if a.artwork:
        if not STATE.is_file():
            raise SystemExit("nothing uploaded yet")
        done = json.loads(STATE.read_text())
        songs = json.loads((HERE / "songs.json").read_text())
        albums = json.loads((HERE / "albums.json").read_text())

        def slug_of(song):
            at = "".join(c for c in song["t"]
                         if c.isascii() and (c.isalnum() or c in "-_ "))
            sl = at.strip().replace(" ", "-").lower().strip("-")
            return sl if len(sl) >= 3 else song["k"]

        by_slug = {slug_of(x): x for x in songs}
        set_n = miss = 0
        for slug, vid in sorted(done.items()):
            song = find_song(slug, by_slug)
            if not song:
                continue
            thumb = THUMBS / f"{slug}.jpg"
            if not thumb.is_file():
                thumb = THUMBS / f"{slug_of(song)}.jpg"
            if not thumb.is_file():
                print(f"  no thumbnail for {slug}")
                miss += 1
                continue
            set_thumbnail(vid, thumb)
            print(f"  thumb  {slug}")
            set_n += 1

        pls = _req(f"{API}/playlists?part=snippet&mine=true&maxResults=50",
                   headers=auth_header()).get("items", [])
        by_name = {i["snippet"]["title"]: i["id"] for i in pls}
        covers = 0
        for key in albums:
            name = ALBUM_TITLES.get(key, (key.title(), ""))[0]
            cov = COVERS / f"{key}.jpg"
            if name in by_name and cov.is_file():
                set_playlist_cover(by_name[name], cov)
                print(f"  cover  {name}")
                covers += 1
        print(f"\n  {set_n} thumbnails, {covers} covers, {miss} missing")
        return

    if a.list:
        pls = _req(f"{API}/playlists?part=snippet,contentDetails"
                   f"&mine=true&maxResults=50",
                   headers=auth_header()).get("items", [])
        print(f"  {len(pls)} playlists")
        for it in sorted(pls, key=lambda x: x["snippet"]["title"]):
            n = it["contentDetails"]["itemCount"]
            print(f"    {it['snippet']['title']:24} {n:3} videos  {it['id']}")
        done = json.loads(STATE.read_text()) if STATE.is_file() else {}
        ids = list(done.values())
        pub = {}
        for i in range(0, len(ids), 50):
            chunk = ",".join(ids[i:i + 50])
            for v in _req(f"{API}/videos?part=status&id={chunk}",
                          headers=auth_header()).get("items", []):
                pub[v["id"]] = v["status"]["privacyStatus"]
        from collections import Counter
        print("  video privacy:", dict(Counter(pub.values())))
        priv = [s for s, v in sorted(done.items()) if pub.get(v) == "private"]
        if priv:
            print("  private:", ", ".join(priv))
        return

    if a.sections:
        # The order the albums should appear down the channel page.
        order = ["tech", "69", "leaf", "guards", "regional", "devotional",
                 "hindi", "score"]
        want = [ALBUM_TITLES[k][0] for k in order]

        mine = _req(f"{API}/playlists?part=snippet&mine=true&maxResults=50",
                    headers=auth_header()).get("items", [])
        for item in mine:
            old = item["snippet"]["title"]
            if old in RENAMES:
                _req(f"{API}/playlists?part=snippet",
                     json.dumps({"id": item["id"], "snippet": {
                         "title": RENAMES[old],
                         "description": item["snippet"].get("description", ""),
                     }}).encode(),
                     {**auth_header(), "Content-Type": "application/json"},
                     method="PUT")
                item["snippet"]["title"] = RENAMES[old]
                print(f"  renamed playlist {old!r} -> {RENAMES[old]!r}")
        by_name = {i["snippet"]["title"]: i["id"] for i in mine}
        missing = [n for n in want if n not in by_name]
        if missing:
            raise SystemExit(f"no playlist named: {missing}")

        ours = {by_name[n] for n in want}
        existing = _req(f"{API}/channelSections?part=snippet,contentDetails"
                        f"&mine=true", headers=auth_header()).get("items", [])
        # Only clear shelves that point at our own album playlists; anything
        # else on the channel page is the user's and stays untouched.
        for sec in existing:
            pls = set((sec.get("contentDetails") or {}).get("playlists", []))
            if pls and pls <= ours:
                _req(f"{API}/channelSections?id={sec['id']}", method="DELETE",
                     headers=auth_header())
                print(f"  cleared old shelf {sec['id']}")

        for pos, name in enumerate(want):
            _req(f"{API}/channelSections?part=snippet,contentDetails",
                 json.dumps({
                     "snippet": {"type": "singlePlaylist",
                                 "title": name, "position": pos},
                     "contentDetails": {"playlists": [by_name[name]]},
                 }).encode(),
                 {**auth_header(), "Content-Type": "application/json"})
            print(f"  {pos}. {name}")
        print("\n  channel page laid out; reload the channel to see it")
        return

    if a.move:
        if not a.before:
            raise SystemExit("--move needs --before")
        done = json.loads(STATE.read_text()) if STATE.is_file() else {}
        mover, anchor = done.get(a.move), done.get(a.before)
        if not mover or not anchor:
            raise SystemExit("one of those slugs is not in uploaded.json")

        lists = _req(f"{API}/playlists?part=snippet&mine=true&maxResults=50",
                     headers=auth_header()).get("items", [])
        for pl in lists:
            items, page = [], None
            while True:
                url = (f"{API}/playlistItems?part=snippet&maxResults=50"
                       f"&playlistId={pl['id']}")
                if page:
                    url += f"&pageToken={page}"
                r = _req(url, headers=auth_header())
                items += r.get("items", [])
                page = r.get("nextPageToken")
                if not page:
                    break
            by_video = {i["snippet"]["resourceId"].get("videoId"): i
                        for i in items}
            if mover not in by_video or anchor not in by_video:
                continue

            target = by_video[anchor]["snippet"]["position"]
            item = by_video[mover]
            # Moving down the list shifts the anchor up by one once the mover
            # is lifted out, so the slot before it is one lower.
            if item["snippet"]["position"] < target:
                target -= 1
            _req(f"{API}/playlistItems?part=snippet",
                 json.dumps({"id": item["id"], "snippet": {
                     "playlistId": pl["id"],
                     "resourceId": {"kind": "youtube#video", "videoId": mover},
                     "position": target,
                 }}).encode(),
                 {**auth_header(), "Content-Type": "application/json"},
                 method="PUT")
            print(f"  moved {a.move} to position {target} in "
                  f"\"{pl['snippet']['title']}\" (before {a.before})")
            return
        raise SystemExit("no playlist holds both tracks")

    if a.private:
        done = json.loads(STATE.read_text()) if STATE.is_file() else {}
        vid = done.get(a.private)
        if not vid:
            raise SystemExit(f"{a.private} is not in uploaded.json")
        _req(f"{API}/videos?part=status",
             json.dumps({"id": vid, "status": {
                 "privacyStatus": "private",
                 "selfDeclaredMadeForKids": False,
                 "license": "youtube",
             }}).encode(),
             {**auth_header(), "Content-Type": "application/json"},
             method="PUT")
        print(f"  {a.private} is now private  (https://youtu.be/{vid})")
        print("  still in your Studio; nothing deleted")
        return

    if a.retag:
        # hook_titles.json, when present, overrides the generated title: the
        # hook is what people actually remember and search for, and half the
        # catalogue hides it behind a title that never says it.
        hook_titles = {}
        hp = HERE / "hook_titles.json"
        if hp.is_file():
            hook_titles = json.loads(hp.read_text())
        if not STATE.is_file():
            raise SystemExit("nothing uploaded yet")
        done = json.loads(STATE.read_text())
        meta_all = json.loads((HERE / "metadata.json").read_text())
        albums = json.loads((HERE / "albums.json").read_text())
        songs = json.loads((HERE / "songs.json").read_text())

        def slug_of(song):
            at = "".join(c for c in song["t"]
                         if c.isascii() and (c.isalnum() or c in "-_ "))
            sl = at.strip().replace(" ", "-").lower().strip("-")
            return sl if len(sl) >= 3 else song["k"]

        song_by_slug = {slug_of(x): x for x in songs}
        meta_by_key = {m["key"]: m for m in meta_all}
        ok = fail = 0
        for slug, vid in sorted(done.items()):
            song = find_song(slug, song_by_slug)
            meta = meta_by_key.get(song["k"]) if song else None
            if not meta:
                continue
            album_keys = [k for k, v in albums.items() if song["t"] in v]
            album_names = [ALBUM_TITLES.get(k, (k, ""))[0] for k in album_keys]

            # Tags earn their place mainly by catching misspellings -- that is
            # YouTube's own stated use for them -- so these are spelling
            # variants of the names people will get wrong, plus the album so
            # the seven playlists reinforce each other.
            tags = list(meta.get("tags", []))
            tags += ["ai mtv", "aim tv", "aimtv asia", "bombay 2041"]
            tags += [n.lower() for n in album_names]
            seen, clean = set(), []
            for t in tags:
                t = t.strip()
                if t and t.lower() not in seen and len(t) <= 60:
                    seen.add(t.lower())
                    clean.append(t)
                if len(",".join(clean)) > 470:
                    clean.pop()
                    break

            tagline = "".join(w.capitalize() for w in
                              (album_names[0] if album_names else "AIMTV").split())
            hashtags = f"#AIMTV #LyricVideo #{tagline}"
            desc = meta["description"]
            if "#AIMTV" not in desc:
                desc = f"{desc}\n\n{hashtags}"[:4900]

            body = {"id": vid, "snippet": {
                "title": hook_titles.get(song["k"], meta["title"]),
                "description": desc,
                "tags": clean,
                "categoryId": "10",
            }}
            try:
                _req(f"{API}/videos?part=snippet", json.dumps(body).encode(),
                     {**auth_header(), "Content-Type": "application/json"},
                     method="PUT")
                ok += 1
                print(f"  retag   {slug:28} {len(clean)} tags  "
                      f"{hook_titles.get(song['k'], meta['title'])[:52]}")
            except Exception as e:
                fail += 1
                print(f"  FAILED  {slug:34} {e}")
        print(f"\n  {ok} retagged, {fail} failed")
        return

    if a.shorts:
        # A Short is a trailer, not a release: its whole job is to send people
        # to the full video, so one that cannot name its parent is skipped
        # rather than posted as an orphan.
        if not STATE.is_file():
            raise SystemExit("upload the full videos first")
        done = json.loads(STATE.read_text())
        sdone = json.loads(SHORT_STATE.read_text()) if SHORT_STATE.is_file() else {}
        meta_all = json.loads((HERE / "metadata.json").read_text())
        songs = json.loads((HERE / "songs.json").read_text())
        hook_titles = {}
        hp = HERE / "hook_titles.json"
        if hp.is_file():
            hook_titles = json.loads(hp.read_text())

        def slug_of(song):
            at = "".join(c for c in song["t"]
                         if c.isascii() and (c.isalnum() or c in "-_ "))
            sl = at.strip().replace(" ", "-").lower().strip("-")
            return sl if len(sl) >= 3 else song["k"]

        song_by_slug = {slug_of(x): x for x in songs}
        meta_by_key = {m["key"]: m for m in meta_all}

        files = sorted(SHORTS.glob("*-short.mp4"))
        if not files:
            raise SystemExit(f"no shorts in {SHORTS}")
        ok = fail = skip = 0
        for f in files:
            slug = f.name[:-len("-short.mp4")]
            if slug in sdone:
                skip += 1
                continue
            if slug in NEVER_PUBLIC:
                print(f"  skipped {slug:34} (held back deliberately)")
                skip += 1
                continue
            parent = done.get(slug) or done.get(f"static-{slug}")
            if not parent:
                print(f"  skipped {slug:34} (no full video uploaded)")
                skip += 1
                continue
            song = find_song(slug, song_by_slug)
            meta = meta_by_key.get(song["k"]) if song else None
            if not meta:
                print(f"  skipped {slug:34} (no metadata)")
                skip += 1
                continue

            base = hook_titles.get(song["k"], meta["title"])
            # YouTube caps titles at 100 characters and the #Shorts tag has to
            # survive the truncation, so the room it needs comes off the title.
            tail = " #Shorts"
            title = base[:100 - len(tail)].rstrip() + tail
            desc = (f"{song['t']} — {song['ar']}\n\n"
                    f"Full video: https://youtu.be/{parent}\n\n"
                    f"#AIMTV #Shorts #{''.join(song['ar'].split())}")
            tags = [t for t in meta.get("tags", [])][:12] + ["aimtv", "shorts"]
            try:
                vid = upload_video(f, {"title": title, "description": desc,
                                       "tags": tags}, None)
                # upload_video always inserts private; a Short that stays
                # private is invisible, so flip it in the same breath.
                _req(f"{API}/videos?part=status",
                     json.dumps({"id": vid, "status": {
                         "privacyStatus": "public",
                         "selfDeclaredMadeForKids": False,
                         "license": "youtube",
                         "embeddable": True,
                         "publicStatsViewable": True,
                     }}).encode(),
                     {**auth_header(), "Content-Type": "application/json"},
                     method="PUT")
                sdone[slug] = vid
                SHORT_STATE.write_text(json.dumps(sdone, indent=1))
                ok += 1
                print(f"  short   {slug:28} https://youtu.be/{vid}")
            except Exception as e:
                fail += 1
                print(f"  FAILED  {slug:34} {e}")
        print(f"\n  {ok} shorts up, {skip} skipped, {fail} failed")
        return

    if a.publish:
        if not STATE.is_file():
            raise SystemExit("nothing uploaded yet")
        done = json.loads(STATE.read_text())
        ok = fail = 0
        for slug, vid in sorted(done.items()):
            if slug in NEVER_PUBLIC:
                print(f"  skipped {slug:34} (held back deliberately)")
                continue
            # videos.update replaces the whole part it is given, so every
            # field set at insert has to be restated or it reverts to default.
            body = {"id": vid, "status": {
                "privacyStatus": "public",
                "selfDeclaredMadeForKids": False,
                "license": "youtube",
                "embeddable": True,
                "publicStatsViewable": True,
            }}
            try:
                _req(f"{API}/videos?part=status", json.dumps(body).encode(),
                     {**auth_header(), "Content-Type": "application/json"},
                     method="PUT")
                ok += 1
                print(f"  public  {slug:34} https://youtu.be/{vid}")
            except Exception as e:
                fail += 1
                print(f"  FAILED  {slug:34} {e}")
        print(f"\n  {ok} public, {fail} failed")
        return

    meta_all = json.loads((HERE / "metadata.json").read_text())
    albums = json.loads((HERE / "albums.json").read_text())
    songs = json.loads((HERE / "songs.json").read_text())

    # Videos are named by slug, metadata is keyed by song key. Derive the slug
    # the same way the renderer does rather than trying to match on titles --
    # the non-Latin ones have no usable ASCII title at all.
    def slug_of(song):
        at = "".join(c for c in song["t"]
                     if c.isascii() and (c.isalnum() or c in "-_ "))
        sl = at.strip().replace(" ", "-").lower().strip("-")
        return sl if len(sl) >= 3 else song["k"]

    song_by_slug = {slug_of(s): s for s in songs}
    meta_by_key = {m["key"]: m for m in meta_all}
    done = json.loads(STATE.read_text()) if STATE.is_file() else {}

    files = sorted(VIDEOS.glob("*.mp4"))
    if a.limit:
        files = files[:a.limit]

    # IST is UTC+5:30; publishAt must be RFC3339 in UTC.
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    slot = dt.datetime.now(ist).replace(hour=a.start_hour, minute=0,
                                        second=0, microsecond=0)
    if slot <= dt.datetime.now(ist):
        slot += dt.timedelta(days=1)
    placed = 0

    cache: dict[str, str] = {}
    for path in files:
        slug = path.stem
        if slug in done:
            print(f"  skip   {slug}")
            continue
        song = find_song(slug, song_by_slug)
        meta = meta_by_key.get(song["k"]) if song else None
        if not meta:
            print(f"  NO METADATA for {slug} -- skipped")
            continue

        publish_at = None
        if a.schedule:
            publish_at = slot.astimezone(dt.timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
            placed += 1
            if placed % a.per_day == 0:
                slot += dt.timedelta(days=1)
            else:
                slot += dt.timedelta(hours=4)

        print(f"  upload {slug}  ({path.stat().st_size / 1024**2:.0f} MB)"
              + (f"  -> {publish_at}" if publish_at else "  -> private"))
        try:
            vid = upload_video(path, meta, publish_at)
        except Exception as e:                       # keep the batch alive
            print(f"      FAILED: {e}")
            continue
        done[slug] = vid
        STATE.write_text(json.dumps(done, indent=1))

        thumb = THUMBS / f"{slug}.jpg"
        if not thumb.is_file():
            thumb = THUMBS / f"{slug_of(song)}.jpg"
        if thumb.is_file():
            set_thumbnail(vid, thumb)

        if a.playlists:
            for key, titles in albums.items():
                if song["t"] not in titles:
                    continue
                name, desc = ALBUM_TITLES.get(key, (key.title(), ""))
                try:
                    add_to_playlist(ensure_playlist(name, desc, cache,
                                                    COVERS / f"{key}.jpg"), vid)
                except Exception as e:
                    print(f"      playlist {name} failed: {e}")

    print(f"\n  uploaded {len(done)} total")
    print("  review at https://studio.youtube.com -> Content")


if __name__ == "__main__":
    main()
