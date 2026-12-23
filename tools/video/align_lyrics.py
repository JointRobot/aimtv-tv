#!/usr/bin/env python3
"""Produce [start, end, line] timings for a song from its audio and lyrics.

Suno generates aligned lyrics, but only behind an authenticated API on another
host. Rather than take a token out of the browser, this transcribes the audio
locally with word timestamps and snaps the KNOWN lyric lines onto that word
stream. The transcript is only ever used for timing -- every word that ends up
on screen comes from the real lyrics, so a mis-heard word costs alignment
accuracy, never wrong words.

Needs network on first run to fetch the model, so run it on the render box.
"""
import argparse, difflib, json, re, sys, unicodedata
from pathlib import Path


def norm(s: str) -> str:
    """Compare loosely: case, accents and punctuation all ignored."""
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^\w\s]", "", s).strip()


def lyric_lines(text: str) -> list[str]:
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        # [Verse], [Chorus] and friends are structure, not sung words.
        if not line or (line.startswith("[") and line.endswith("]")):
            continue
        out.append(line)
    return out


def transcribe(audio: Path, model_size: str, threads: int,
               lang: str | None = None):
    from faster_whisper import WhisperModel
    m = WhisperModel(model_size, device="cpu", compute_type="int8",
                     cpu_threads=threads)
    segs, info = m.transcribe(str(audio), word_timestamps=True,
                              vad_filter=True, beam_size=5, language=lang)
    words = []
    for s in segs:
        for w in (s.words or []):
            t = norm(w.word)
            if t:
                words.append((t, w.start, w.end))
    return words, info.language


def similar(a: str, b: str) -> float:
    """How alike two words are, 0 to 1.

    Transliteration is not spelling: Suno writes "leharon" where Whisper
    hears "laharon", and both are right. Exact matching throws away every
    such line, so compare by similarity and accept a close miss."""
    if a == b:
        return 1.0
    if abs(len(a) - len(b)) > 4:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def align(lines: list[str], words: list[tuple[str, float, float]]):
    """Walk the lyric lines through the word stream in order.

    Each line claims the next run of words whose text best matches it. Order is
    guaranteed by only ever moving forward, so one bad line cannot scramble the
    rest -- it just gets a rough span."""
    out, i = [], 0
    for line in lines:
        toks = norm(line).split()
        if not toks:
            continue
        best, best_score = None, -1.0
        # Look ahead a bounded window so a mis-hear cannot run away.
        for start in range(i, min(i + 40, len(words))):
            span = words[start:start + len(toks)]
            if not span:
                break
            hits = sum(similar(a, b)
                       for a, b in zip(toks, [w[0] for w in span]))
            score = hits / len(toks) - (start - i) * 0.012
            if score > best_score:
                best, best_score = (start, span), score
        if not best or best_score < 0.42:
            out.append([None, None, line])          # unmatched; filled later
            continue
        start, span = best
        out.append([round(span[0][1], 2), round(span[-1][2], 2), line])
        i = start + len(span)
    return out


def fill_gaps(rows, total):
    """Give unmatched lines a sensible span between their matched neighbours."""
    known = [k for k, r in enumerate(rows) if r[0] is not None]
    if not known:
        return []
    for k, r in enumerate(rows):
        if r[0] is not None:
            continue
        prev = max([j for j in known if j < k], default=None)
        nxt = min([j for j in known if j > k], default=None)
        a = rows[prev][1] if prev is not None else 0.0
        b = rows[nxt][0] if nxt is not None else total
        r[0], r[1] = round(a, 2), round(max(a + 0.6, b - 0.05), 2)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("lyrics", help="text file of the song's lyrics")
    ap.add_argument("--model", default="small")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--out", default="-")
    ap.add_argument("--lang", default=None,
                    help="force the transcription language")
    a = ap.parse_args()

    lines = lyric_lines(Path(a.lyrics).read_text(encoding="utf-8"))
    words, lang = transcribe(Path(a.audio), a.model, a.threads, a.lang)
    placed = align(lines, words)
    hit = sum(1 for r in placed if r[0] is not None)

    # Lyrics written in Roman script for a non-English language (Hindi
    # transliterated, say) never match a Devanagari transcript. Forcing
    # English makes Whisper spell it out phonetically, which does match.
    if hit / max(1, len(lines)) < 0.35 and not a.lang and lang != "en":
        print(f"  {Path(a.audio).name}: {hit}/{len(lines)} as '{lang}', "
              f"retrying forced to en", file=sys.stderr)
        words, lang = transcribe(Path(a.audio), a.model, a.threads, "en")
        placed = align(lines, words)
        hit = sum(1 for r in placed if r[0] is not None)

    rows = fill_gaps(placed, words[-1][2] if words else 0.0)
    matched = hit
    print(f"  {Path(a.audio).name}: {lang}, {len(words)} words, "
          f"{matched}/{len(lines)} lines placed", file=sys.stderr)
    # A run that places almost nothing is a failure, not a success.
    if matched / max(1, len(lines)) < 0.35:
        raise SystemExit(f"only {matched}/{len(lines)} lines placed")
    js = json.dumps(rows, ensure_ascii=False)
    if a.out == "-":
        print(js)
    else:
        Path(a.out).write_text(js, encoding="utf-8")


if __name__ == "__main__":
    main()
