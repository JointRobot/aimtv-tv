#!/usr/bin/env python3
"""Fetch a batch of Suno tracks straight from the CDN.

Run this on the stream box: the sandbox has no route to suno.ai, and this
avoids touching the Suno session or its auth token entirely -- these are
public asset URLs, the same ones the player loads.
"""
import json, sys, urllib.request, hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent / "site" / "music"
OUT.mkdir(parents=True, exist_ok=True)
batch = json.loads((HERE / "suno_batch.json").read_text())

ok = fail = 0
for cid, secs, title in batch:
    key = cid[:8]                      # same 8-char key the player already uses
    dest = OUT / f"{key}.mp3"
    if dest.is_file() and dest.stat().st_size > 100_000:
        print(f"  have  {key}  {title}")
        ok += 1
        continue
    url = f"https://cdn1.suno.ai/{cid}.mp3"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        if len(data) < 50_000:
            raise RuntimeError(f"suspiciously small ({len(data)} bytes)")
        dest.write_bytes(data)
        print(f"  got   {key}  {len(data)//1024:5}KB  {title}")
        ok += 1
    except Exception as e:
        print(f"  FAIL  {key}  {title}: {e}")
        fail += 1
print(f"\n  {ok} fetched, {fail} failed")
