#!/usr/bin/env bash
# Prepare this machine to render and upload the catalogue.
set -euo pipefail
cd "$(dirname "$0")"

sudo apt-get update -qq
sudo apt-get install -y -qq python3-pil python3-numpy ffmpeg fontconfig >/dev/null

# The display faces are not in apt; they ship with this tooling. Installing
# them per-user and rebuilding the cache is enough for libass to find them.
mkdir -p ~/.fonts
cp -f fonts/*.ttf ~/.fonts/
fc-cache -f >/dev/null

# Font metrics differ per box, and the sizing maths is calibrated against
# whatever libass actually draws here -- so discard the cached calibration.
rm -f _fontcal.json

mkdir -p videos .secrets
chmod 700 .secrets
echo "ready: $(nproc) cores, $(ffmpeg -version | head -1 | cut -d' ' -f3)"
for f in Anton "Archivo Black" "Liberation Sans Narrow" Caveat Montserrat FreeSerif; do
  printf '  %-24s -> %s\n' "$f" "$(fc-match "$f" | cut -d: -f1)"
done
