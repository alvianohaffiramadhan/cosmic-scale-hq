#!/usr/bin/env bash
# ==============================================================================
# build_video.sh — Final FFmpeg compositor for Cosmic Scale HQ (9:16, 24 FPS)
#
# Combines:
#   - 3D rendered frame sequence (1080x1920, 1080 frames, 45s)
#   - Seamless loop ending (t=42.5s-45.0s zoom-in 1.0 -> 1.3 + cross-dissolve
#     back to frame 1 glass marble)
#   - Transparent HUD scale + tadabbur sequence (output/hud_frames/hud_%04d.png)
#   - Hook badge logo (output/hook_badge.png) at t=0.0s-3.2s (fade-in 0.4s, fade-out 0.5s)
#   - Subtitle burn-in (assets/subtitles.ass, stopped at t=40.0s)
#   - Subtle film color grade + fine film grain
#   - Audio mix: VO (assets/vo_cosmic.mp3, padded & faded to 45s) + BGM drone
#     (with sidechain ducking) + optional transition SFX
# ==============================================================================

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAMES_DIR="${FRAMES_DIR:-/kaggle/working/frames}"
if [[ ! -d "${FRAMES_DIR}" ]]; then
  FRAMES_DIR="${ROOT_DIR}/output/frames"
fi

HUD_DIR="${HUD_DIR:-${ROOT_DIR}/output/hud_frames}"
HOOK_BADGE="${HOOK_BADGE:-${ROOT_DIR}/output/hook_badge.png}"
SUBTITLES="${SUBTITLES:-${ROOT_DIR}/assets/subtitles.ass}"
VO_FILE="${VO_FILE:-${ROOT_DIR}/assets/vo_cosmic.mp3}"
BGM_FILE="${BGM_FILE:-${ROOT_DIR}/assets/bgm_drone.mp3}"
SFX_FILE="${SFX_FILE:-${ROOT_DIR}/assets/sfx_whoosh.mp3}"
OUTPUT_MP4="${OUTPUT_MP4:-${ROOT_DIR}/output/cosmic_scale_alvdeen_final.mp4}"

FPS=24
DURATION=45

echo "[build_video] Frames : ${FRAMES_DIR}"
echo "[build_video] HUD    : ${HUD_DIR}"
echo "[build_video] Output : ${OUTPUT_MP4}"

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "[build_video] ERROR: ffmpeg not found in PATH." >&2
  exit 1
fi

if [[ ! -f "${FRAMES_DIR}/frame_0001.png" ]]; then
  echo "[build_video] ERROR: Missing ${FRAMES_DIR}/frame_0001.png" >&2
  exit 1
fi

if [[ ! -f "${HUD_DIR}/hud_0001.png" ]]; then
  echo "[build_video] Generating HUD overlays via scripts/generate_hud.py ..."
  python3 "${ROOT_DIR}/scripts/generate_hud.py" --output-dir "${ROOT_DIR}/output"
fi

mkdir -p "$(dirname "${OUTPUT_MP4}")"

# Build inputs list
INPUTS=(
  -framerate "${FPS}" -start_number 1 -i "${FRAMES_DIR}/frame_%04d.png"
  -framerate "${FPS}" -start_number 1 -i "${HUD_DIR}/hud_%04d.png"
  -loop 1 -t "${DURATION}" -i "${HOOK_BADGE}"
  -loop 1 -t 2.5 -i "${FRAMES_DIR}/frame_0001.png"
)

# Video filter graph:
# 1) Split main sequence into body [0..42.5s] and tail [42.5..45.0s].
# 2) On tail, gentle zoom-in (1.0 -> 1.3 centered) + quick cross-dissolve to frame_0001.png.
# 3) Concat body + seamless tail, apply film color grading + subtle grain.
# 4) Overlay HUD scale + tadabbur sequence.
# 5) Overlay hook badge (t=0.0..3.2s, fade-in 0.4s, fade-out 0.5s).
# 6) Burn in ASS subtitles (stops automatically at t=40.0s).
FILTER_COMPLEX="\
[0:v]scale=1080:1920,format=yuv420p,split=2[v_main][v_tail_src];\
[v_main]trim=start=0:end=42.5,setpts=PTS-STARTPTS[v_body];\
[v_tail_src]trim=start=42.5:end=45.0,setpts=PTS-STARTPTS,\
zoompan=z='1+0.3*(on/60)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=${FPS}[v_tail_zoom];\
[3:v]scale=1080:1920,format=rgba,fade=t=in:st=1.7:d=0.8:alpha=1[v_loop_target];\
[v_tail_zoom][v_loop_target]overlay=0:0:shortest=1,format=yuv420p[v_tail_dissolve];\
[v_body][v_tail_dissolve]concat=n=2:v=1:a=0,\
eq=contrast=1.06:brightness=-0.015:saturation=1.04,\
colorbalance=rs=-0.015:gs=0.0:bs=0.025:rm=0.0:gm=0.0:bm=0.01:rh=0.02:gh=0.008:bh=-0.01,\
noise=alls=4:allf=t+u[v_graded];\
[v_graded][1:v]overlay=0:0:shortest=1[v_hud];\
[2:v]format=rgba,fade=t=in:st=0.0:d=0.4:alpha=1,fade=t=out:st=2.7:d=0.5:alpha=1[v_badge];\
[v_hud][v_badge]overlay=0:0:enable='between(t,0,3.2)'[v_badged];\
[v_badged]ass='${SUBTITLES}'[v_out]"

# Audio filter graph (gracefully handles missing VO/BGM/SFX assets)
AUDIO_IDX=4
AUDIO_FILTER=""
AUDIO_MAP=""

if [[ -f "${BGM_FILE}" ]]; then
  INPUTS+=(-stream_loop -1 -i "${BGM_FILE}")
  BGM_SRC="[${AUDIO_IDX}:a]"
  AUDIO_IDX=$((AUDIO_IDX + 1))
else
  # Subtle synthetic deep-space ambient drone fallback if bgm_drone.mp3 is absent
  INPUTS+=(-f lavfi -t "${DURATION}" -i "aevalsrc=0.08*sin(2*PI*55*t)+0.05*sin(2*PI*82.4*t)+0.03*sin(2*PI*110*t):s=48000")
  BGM_SRC="[${AUDIO_IDX}:a]"
  AUDIO_IDX=$((AUDIO_IDX + 1))
fi

if [[ -f "${VO_FILE}" ]]; then
  INPUTS+=(-i "${VO_FILE}")
  VO_SRC="[${AUDIO_IDX}:a]"
  AUDIO_IDX=$((AUDIO_IDX + 1))

  AUDIO_FILTER="${VO_SRC}aresample=48000,apad=whole_dur=${DURATION},afade=t=out:st=43.0:d=2.0,volume=1.0,asplit=2[vo_main][vo_sc];\
${BGM_SRC}aresample=48000,atrim=0:${DURATION},afade=t=in:st=0:d=1.2,afade=t=out:st=43.0:d=2.0,volume=0.42[bgm_raw];\
[bgm_raw][vo_sc]sidechaincompress=threshold=0.03:ratio=6:attack=80:release=420[bgm_ducked];"

  if [[ -f "${SFX_FILE}" ]]; then
    INPUTS+=(-i "${SFX_FILE}")
    SFX_SRC="[${AUDIO_IDX}:a]"
    AUDIO_FILTER="${AUDIO_FILTER}${SFX_SRC}aresample=48000,apad=whole_dur=${DURATION},volume=0.35[sfx_pad];\
[vo_main][bgm_ducked][sfx_pad]amix=inputs=3:duration=first:normalize=0[a_out]"
  else
    AUDIO_FILTER="${AUDIO_FILTER}[vo_main][bgm_ducked]amix=inputs=2:duration=first:normalize=0[a_out]"
  fi
  AUDIO_MAP="[a_out]"
else
  echo "[build_video] Note: ${VO_FILE} not found — using ambient drone audio track only."
  AUDIO_FILTER="${BGM_SRC}aresample=48000,atrim=0:${DURATION},afade=t=in:st=0:d=1.2,afade=t=out:st=43.0:d=2.0,volume=0.45[a_out]"
  AUDIO_MAP="[a_out]"
fi

ffmpeg -y "${INPUTS[@]}" \
  -filter_complex "${FILTER_COMPLEX};${AUDIO_FILTER}" \
  -map "[v_out]" \
  -map "${AUDIO_MAP}" \
  -t "${DURATION}" \
  -r "${FPS}" \
  -c:v libx264 \
  -preset slow \
  -crf 18 \
  -pix_fmt yuv420p \
  -movflags +faststart \
  -c:a aac \
  -b:a 192k \
  -ar 48000 \
  "${OUTPUT_MP4}"

echo "[build_video] DONE -> ${OUTPUT_MP4}"
