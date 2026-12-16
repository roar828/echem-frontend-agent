#!/usr/bin/env python3
"""把分段录屏剪成 3-5 分钟演示成片（无配音、无露脸、无音乐；字幕卡片说明每段）。

素材：demo/raw/*.mp4（终端 :98 与 GUI :99 双屏录制，1280x720@10fps）。
剪法：每段取开头（命令与解析，1x）+ 中间（生成过程，8x 加速，标注）+ 结尾（结论，1x）。
成片：demo/echem-agent-demo.mp4
"""
import subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
OUT = ROOT / "echem-agent-demo.mp4"
PARTS = ROOT / "parts"
PARTS.mkdir(exist_ok=True)

FONT = "Noto Sans CJK SC"
W, H, FPS = 1280, 720, 10


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def card(name, line1, line2=None, dur=3):
    """黑底白字标题卡。"""
    f1 = (f"drawtext=font='{FONT}':fontsize=46:fontcolor=white:"
          f"x=(w-text_w)/2:y=(h-text_h)/2-30:text='{line1}'")
    filters = [f1]
    if line2:
        filters.append(
            f"drawtext=font='{FONT}':fontsize=28:fontcolor=0xFFD75E:"
            f"x=(w-text_w)/2:y=(h-text_h)/2+40:text='{line2}'")
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", f"color=c=black:s={W}x{H}:r={FPS}:d={dur}",
         "-vf", ",".join(filters),
         "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-r", str(FPS), str(PARTS / f"{name}.mp4")])


def clip(name, src, spans):
    """spans: [(start, end, speed, caption_or_None), ...]，逐段剪接后拼成一个 part。"""
    pieces = []
    for i, (s, e, speed, cap) in enumerate(spans):
        p = PARTS / f"{name}-{i}.mp4"
        vf = [f"trim=start={s}:end={e}", "setpts=PTS/1"]
        if speed != 1:
            vf = [f"trim=start={s}:end={e}", f"setpts=PTS/{speed}", f"fps={FPS}"]
        else:
            vf = [f"trim=start={s}:end={e}", "setpts=PTS-STARTPTS"]
        if cap:
            vf.append(
                f"drawtext=font='{FONT}':fontsize=26:fontcolor=white:"
                f"box=1:boxcolor=black@0.6:boxborderw=12:x=20:y=h-50:text='{cap}'")
        vf.append("format=yuv420p")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-vf", ",".join(vf), "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-r", str(FPS), "-an", str(p)])
        pieces.append(p)
    if len(pieces) == 1:
        pieces[0].rename(PARTS / f"{name}.mp4")
        return
    lst = PARTS / f"{name}.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in pieces), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-c", "copy", str(PARTS / f"{name}.mp4")])


def main():
    seg7 = sys.argv[1] if len(sys.argv) > 1 else "tree"  # tree | editor
    card("00-title", "电化学前端 Agent", "嘉立创 EDA 热身赛 · AI Agent 赛道演示")
    clip("01-intro", RAW / "seg1_intro_term.mp4", [(0, 12.2, 1, None)])
    card("02-c1", "案例 1 · 自然语言 → nA 级 TIA 前端",
         "三电极，±100 nA，带宽 1 kHz，±5 V 供电")
    clip("03-case1", RAW / "seg2_case1_term.mp4",
         [(0, 20, 1, None), (20, 180, 8, "中间生成过程 ×8 加速播放"),
          (455, 470.8, 1, None)])
    card("04-c3", "案例 3 · 量程切换", "同一 Agent：±1 mA，带宽 10 kHz")
    clip("05-case3", RAW / "seg3_case3_term.mp4",
         [(0, 20, 1, None), (20, 180, 8, "中间生成过程 ×8 加速播放"),
          (692, 707.5, 1, None)])
    card("06-c2", "案例 2 · 故意埋坑", "体检能不能拦住？预期结论 fail")
    clip("07-case2", RAW / "seg4_case2_term.mp4",
         [(0, 15, 1, None), (15, 165, 8, "中间生成过程 ×8 加速播放"),
          (265, 280.5, 1, None)])
    card("08-c4", "案例 4 · 10 uA + LF353 + 去耦电容", "新运放 · 新量程 · 去耦检查")
    clip("09-case4", RAW / "seg5_case4_term.mp4",
         [(0, 20, 1, None), (20, 180, 8, "中间生成过程 ×8 加速播放"),
          (560, 576, 1, None)])
    if seg7 == "editor":
        card("10-ed", "编辑器实景", "案例 4 工程：原理图页 P2")
        clip("11-editor", RAW / "seg7_editor_gui.mp4",
             [(54, 68, 1, "原理图页 P2：U1 LF353 / R1 / C1 / 去耦 C2 C3（真实编辑器画面）")])
    else:
        card("10-ed", "编辑器实景", "案例 4 工程结构一览")
        clip("11-editor", RAW / "seg7_editor_gui.mp4",
             [(88, 101.8, 1, "嘉立创 EDA 客户端里打开的 EChemCase4 工程结构")])
    clip("12-outro", RAW / "seg6_outro_term.mp4", [(0, 13.2, 1, None)])
    card("13-end", "验收：4 个案例 · 单测 57/57 通过",
         "代码、报告与 CLI 原始回包见仓库 README / acceptance.md")

    order = ["00-title", "01-intro", "02-c1", "03-case1", "04-c3", "05-case3",
             "06-c2", "07-case2", "08-c4", "09-case4", "10-ed", "11-editor",
             "12-outro", "13-end"]
    lst = PARTS / "concat.txt"
    lst.write_text("".join(f"file '{PARTS / (n + '.mp4')}'\n" for n in order),
                   encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-c", "copy", str(OUT)])
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "format=duration,size", "-of",
                          "default=noprint_wrappers=1", str(OUT)],
                         capture_output=True, text=True, check=True)
    print(out.stdout)
    print("成片：", OUT)


if __name__ == "__main__":
    main()
