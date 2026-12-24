#!/usr/bin/env python3
"""Upload the AIMTV catalogue to the Facebook page natively, from this box.

Native uploads reach far more people than a shared YouTube link, but the files
are ~100MB each and the browser cannot carry them. This runs where the files
already are, on a fast link, and talks to the Graph API directly.

Credentials come from the environment, never the command line or this file:

    export FB_PAGE_ID=61572144958268
    export FB_PAGE_TOKEN=...          # a long-lived PAGE token

A page token needs pages_manage_posts and pages_read_engagement.

    python3 fb_upload.py --list              # what would go, nothing sent
    python3 fb_upload.py --album katha       # one album
    python3 fb_upload.py --all --draft       # everything, unpublished

Uploads are recorded in fb_uploaded.json, so a re-run never double-posts and
an interrupted run picks up where it stopped.
"""
import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIDEOS = HERE / "videos"
STATE = HERE / "fb_uploaded.json"
GRAPH = "https://graph-video.facebook.com/v21.0"

PAGE_ID = os.environ.get("FB_PAGE_ID", "")
TOKEN = os.environ.get("FB_PAGE_TOKEN", "")


def need_creds() -> None:
    if not PAGE_ID or not TOKEN:
        sys.exit("set FB_PAGE_ID and FB_PAGE_TOKEN in the environment first")


def _multipart(fields: dict, filename: str, data: bytes) -> tuple[bytes, str]:
    b = "----aimtv" + str(int(time.time() * 1000))
    out = []
    for k, v in fields.items():
        out.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n"
                   f"{v}\r\n".encode())
    ctype = mimetypes.guess_type(filename)[0] or "video/mp4"
    out.append(f"--{b}\r\nContent-Disposition: form-data; name=\"source\"; "
               f"filename=\"{filename}\"\r\nContent-Type: {ctype}\r\n\r\n".encode())
    out.append(data)
    out.append(f"\r\n--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def upload(path: Path, title: str, desc: str, published: bool) -> str:
    fields = {
        "access_token": TOKEN,
        "title": title,
        "description": desc,
        # An unpublished video lands in the page's video library, where it can
        # be reviewed and posted by hand. Safer default for a first run.
        "published": "true" if published else "false",
    }
    body, ctype = _multipart(fields, path.name, path.read_bytes())
    req = urllib.request.Request(f"{GRAPH}/{PAGE_ID}/videos", data=body,
                                 headers={"Content-Type": ctype}, method="POST")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=1800) as r:
                return json.loads(r.read())["id"]
        except urllib.error.HTTPError as e:
            detail = e.read()[:400].decode("utf8", "replace")
            # 4xx is our mistake and will not fix itself; only back off on 5xx.
            if e.code < 500 or attempt == 3:
                raise RuntimeError(f"HTTP {e.code}: {detail}") from None
            time.sleep(5 * (attempt + 1))
        except urllib.error.URLError as e:
            if attempt == 3:
                raise RuntimeError(f"network: {e.reason}") from None
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def plan(album: str | None) -> list[tuple[Path, dict, dict]]:
    songs = json.loads((HERE / "songs.json").read_text())
    meta_all = json.loads((HERE / "metadata.json").read_text())
    albums = json.loads((HERE / "albums.json").read_text())
    meta_by_key = {m["key"]: m for m in meta_all}

    def slug_of(song):
        at = "".join(c for c in song["t"]
                     if c.isascii() and (c.isalnum() or c in "-_ "))
        sl = at.strip().replace(" ", "-").lower().strip("-")
        return sl if len(sl) >= 3 else song["k"]

    want = set(albums.get(album, [])) if album else None
    jobs = []
    for s in songs:
        if want is not None and s["t"] not in want:
            continue
        meta = meta_by_key.get(s["k"])
        if not meta:
            continue
        slug = slug_of(s)
        for cand in (VIDEOS / f"{slug}.mp4", VIDEOS / f"static-{slug}.mp4"):
            if cand.is_file():
                jobs.append((cand, s, meta))
                break
    return jobs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--album", help="one album key from albums.json")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--list", action="store_true", help="show the plan, send nothing")
    ap.add_argument("--draft", action="store_true",
                    help="upload unpublished, to review on the page first")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    if not (a.album or a.all or a.list):
        sys.exit("pass --album NAME, --all, or --list")

    jobs = plan(a.album)
    if a.limit:
        jobs = jobs[:a.limit]
    if a.list:
        total = sum(p.stat().st_size for p, _, _ in jobs)
        for p, s, _ in jobs:
            print(f"  {s['t'][:46]:46} {p.stat().st_size / 1024**2:7.1f} MB  {p.name}")
        print(f"\n  {len(jobs)} videos, {total / 1024**3:.2f} GB")
        return

    need_creds()
    done = json.loads(STATE.read_text()) if STATE.is_file() else {}
    ok = fail = skip = 0
    for p, s, meta in jobs:
        if p.name in done:
            skip += 1
            continue
        desc = (f"{meta['description']}\n\n"
                f"Watch AIMTV live, 24/7 — https://aimtv.pages.dev/")[:4900]
        try:
            vid = upload(p, meta["title"], desc, published=not a.draft)
            done[p.name] = vid
            STATE.write_text(json.dumps(done, indent=1))
            ok += 1
            print(f"  up      {s['t'][:40]:40} {vid}")
        except Exception as e:
            fail += 1
            print(f"  FAILED  {s['t'][:40]:40} {e}")
    print(f"\n  {ok} uploaded, {skip} already there, {fail} failed")
    if not a.draft and ok:
        print("  these are live on the page now")


if __name__ == "__main__":
    main()
