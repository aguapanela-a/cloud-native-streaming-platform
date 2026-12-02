#!/usr/bin/env bash
# Transcode media/source/videoNN.mp4 → media/hls/videoNN/master.m3u8 (HLS VOD, 720p, 6s segments)
# and extract a thumbnail to media/thumbnails/videoNN.jpg if one does not exist.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_DIR="${SCRIPT_DIR}/source"
HLS_DIR="${SCRIPT_DIR}/hls"
THUMB_DIR="${SCRIPT_DIR}/thumbnails"

if [[ ! -d "$SOURCE_DIR" ]]; then
  echo "ERROR: media/source/ not found. Add videoNN.mp4 files first (see README.md)."
  exit 1
fi

command -v ffmpeg >/dev/null 2>&1 || { echo "ERROR: ffmpeg not found in PATH."; exit 1; }

for n in $(seq -w 1 12); do
  src="${SOURCE_DIR}/video${n}.mp4"
  [[ -f "$src" ]] || { echo "  skip video${n} (not found in source/)"; continue; }

  out_dir="${HLS_DIR}/video${n}"
  mkdir -p "$out_dir"

  echo "==> Transcoding video${n} → HLS..."
  ffmpeg -i "$src" \
    -c:v libx264 -preset fast -crf 23 \
    -c:a aac -b:a 128k \
    -vf "scale=-2:720" \
    -hls_time 6 \
    -hls_playlist_type vod \
    -hls_segment_filename "${out_dir}/segment%03d.ts" \
    "${out_dir}/master.m3u8" \
    -y -loglevel warning

  thumb="${THUMB_DIR}/video${n}.jpg"
  if [[ ! -f "$thumb" ]]; then
    echo "==> Extracting thumbnail for video${n}..."
    ffmpeg -i "$src" -ss 5 -vframes 1 \
      -vf "scale=640:360" \
      "$thumb" -y -loglevel warning
  fi
done

echo ""
echo "Done. HLS files in ${HLS_DIR}/, thumbnails in ${THUMB_DIR}/."
