# AIMTV video tooling

Renders the catalogue into lyric videos and uploads them to YouTube.

Run on the stream box (4 vCPU), not a laptop: rendering is CPU-bound and the
upload wants to originate somewhere with real bandwidth.

    sudo apt-get install -y python3-pil python3-numpy fonts-liberation
    python3 batch.py 99999          # renders everything, resumable
    python3 upload.py               # device-code OAuth, then uploads

`batch.py` writes each track to a .part file and renames on success, so an
interrupted run never leaves a truncated mp4 behind.

Styles are per album; see STYLES in render_v2.py. Fonts are calibrated against
libass once and cached in _fontcal.json -- delete it to re-measure on a box
with different fonts installed.
