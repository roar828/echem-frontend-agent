#!/usr/bin/env python3
"""在编辑器 GUI 里真实打开案例4工程的原理图页（仅展示，不改工程）。

v4 经验（2026-12-16 五轮探测）：
- 不用 cli.start() 的常驻 GUI（其开始页窗口会盖住工程窗口），直接
  `lceda-pro open --path <工程>` 开出唯一可见窗口，再把 invoke 切到该会话。
- openDocument(页 UUID) 不稳定：会话刚打开时常报 documentUuidOrTabId 错误，
  循环重试（最多 6 次，间隔 3 秒）直到拿到 tabId；原理图父文档 UUID / PCB UUID
  打不开（生产运行 step-20 里 PCB openDocument 同样报错，import 本身不受影响）。
"""
import subprocess, sys, time
sys.path.insert(0, "/home/hatch/workspace/goals/eda-agent/work/echem-agent")
from echem_agent.cli import LcedaCli, CLIENT, ENV, extract_json

PAGE = "7437907305daedb2"  # 案例4 P2 原理图页
PCB = "65b52f844da5c83e"   # 案例4 PCB1（预期打不开，尝试即可）
PROJECT = "/home/hatch/LCEDA-Pro/projects/EChemCase4/EChemCase4.eprj3"

cli = LcedaCli()
out = subprocess.run([CLIENT, "open", "--path", PROJECT],
                     capture_output=True, text=True, env=ENV, timeout=70)
vis_sid = extract_json(out.stdout + out.stderr)["value"]["sessionId"]
print("可见窗口工程会话：", vis_sid, flush=True)
time.sleep(10)
cli.session_id = vis_sid


def retry_open(uuid, tag, attempts=6, gap=3):
    last = None
    for i in range(1, attempts + 1):
        js = (f'try {{ const t = await eda.dmt_EditorControl.openDocument("{uuid}"); '
              f'await eda.dmt_EditorControl.waitForDocumentReady(t); return {{tabId: t}}; }} '
              f'catch(e) {{ return {{err: e.message}}; }}')
        last = cli.invoke_value(js, tag)
        print(tag, f"第{i}次：", last, flush=True)
        if isinstance(last, dict) and last.get("tabId"):
            return last
        time.sleep(gap)
    return last


retry_open(PAGE, "原理图页 P2")
print("原理图页停留 14 秒", flush=True)
time.sleep(14)
retry_open(PCB, "PCB", attempts=3)
print("PCB（或原理图）停留 14 秒", flush=True)
time.sleep(14)
print("展示结束（GUI 保持运行，由录制驱动清理）", flush=True)
