#!/bin/bash
# 演示视频分段录制驱动（双屏）：
#   :98 = xterm 终端画面（1280x720），:99 = 嘉立创 EDA GUI 画面（1280x720）
# 用法：bash record_seg.sh <段名> <xterm内执行的脚本>
# 产物：demo/raw/<段名>_term.mp4 与 <段名>_gui.mp4
set -u
SEG="$1"; INNER="$2"
ROOT="$HOME/workspace/goals/eda-agent/work/echem-agent"
RAW="$ROOT/demo/raw"
mkdir -p "$RAW"
cd "$ROOT" || exit 1

for D in 98 99; do
  if ! pgrep -f "Xvfb :$D" >/dev/null; then
    setsid Xvfb :$D -screen 0 1280x720x24 >/tmp/demo-xvfb-$D.log 2>&1 < /dev/null &
  fi
done
sleep 3

ffmpeg -y -video_size 1280x720 -framerate 10 -f x11grab -i :98 \
  -c:v libx264 -preset veryfast -pix_fmt yuv420p "$RAW/${SEG}_term.mp4" \
  >/tmp/demo-ffmpeg-${SEG}-term.log 2>&1 &
FF1=$!
ffmpeg -y -video_size 1280x720 -framerate 10 -f x11grab -i :99 \
  -c:v libx264 -preset veryfast -pix_fmt yuv420p "$RAW/${SEG}_gui.mp4" \
  >/tmp/demo-ffmpeg-${SEG}-gui.log 2>&1 &
FF2=$!
sleep 2

LANG=C.utf8 LC_ALL=C.utf8 TERM=xterm-256color DISPLAY=:98 xterm -geometry 1280x720+0+0 \
  -fa "Noto Sans Mono CJK SC" -fs 14 -bg black -fg white -e bash "$INNER" &
XPID=$!
wait $XPID
sleep 2
kill $FF1 $FF2 2>/dev/null
wait $FF1 $FF2 2>/dev/null
for S in term gui; do
  echo "--- $SEG $S ---"
  ffprobe -v error -show_entries format=duration,size -show_entries stream=width,height,codec_name -of default=noprint_wrappers=1 "$RAW/${SEG}_${S}.mp4"
done
echo "SEG_DONE $SEG"
