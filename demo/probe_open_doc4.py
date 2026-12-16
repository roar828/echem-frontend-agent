#!/usr/bin/env python3
"""最后一轮探测：用原理图 UUID（父文档）+ 先调 getAllSchematicsInfo 预加载，再 openDocument。"""
import subprocess, sys, time
sys.path.insert(0, "/home/hatch/workspace/goals/eda-agent/work/echem-agent")
from echem_agent.cli import LcedaCli, CLIENT, ENV, extract_json

SCH = "db23f12a180c95cf"   # EChemCase4 Schematic1（.ecfg 的 uuid）
PAGE = "7437907305daedb2"  # EChemCase4 P2 页
PCB = "65b52f844da5c83e"
PROJECT = "/home/hatch/LCEDA-Pro/projects/EChemCase4/EChemCase4.eprj3"

cli = LcedaCli()
sid = cli.start()
print("常驻 GUI 会话：", sid, flush=True)
out = subprocess.run([CLIENT, "open", "--path", PROJECT],
                     capture_output=True, text=True, env=ENV, timeout=70)
vis_sid = extract_json(out.stdout + out.stderr)["value"]["sessionId"]
print("可见窗口工程会话：", vis_sid, flush=True)
time.sleep(8)
cli.session_id = vis_sid
js_pre = ('try { const infos = await eda.dmt_Project.getAllSchematicsInfo(); '
          'return {n: (infos||[]).length, sample: JSON.stringify(infos).slice(0,300)}; } '
          'catch(e) { return {err: e.message}; }')
print("预加载：", cli.invoke_value(js_pre, "probe-preload"), flush=True)
for label, uuid in [("原理图文档", SCH), ("原理图页", PAGE), ("PCB", PCB)]:
    js = (f'try {{ const t = await eda.dmt_EditorControl.openDocument("{uuid}"); '
          f'await eda.dmt_EditorControl.waitForDocumentReady(t); return {{tabId: t}}; }} '
          f'catch(e) {{ return {{err: e.message}}; }}')
    print(label, "打开：", cli.invoke_value(js, f"probe-{label}"), flush=True)
    time.sleep(6)
print("探测结束", flush=True)
