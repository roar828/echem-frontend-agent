#!/usr/bin/env python3
"""探测：在 headless 会话里 invoke，openDocument 裸字符串是否可用（与 run_case.py 一致）。"""
import sys, time
sys.path.insert(0, "/home/hatch/workspace/goals/eda-agent/work/echem-agent")
from echem_agent.cli import LcedaCli

PAGE = "7437907305daedb2"
PCB = "65b52f844da5c83e"
cli = LcedaCli()
sid = cli.start()
print("GUI 会话：", sid, flush=True)
headless = cli.open_project("/home/hatch/LCEDA-Pro/projects/EChemCase4/EChemCase4.eprj3")
print("headless 会话：", headless, flush=True)
cli.session_id = headless  # 与 run_case.py 一致：打开工程后切到 headless 会话再 invoke
js = (f'try {{ const t = await eda.dmt_EditorControl.openDocument("{PAGE}"); '
      f'await eda.dmt_EditorControl.waitForDocumentReady(t); '
      f'return {{ok: true, tabId: t}}; }} catch(e) {{ return {{ok: false, err: e.message}}; }}')
r = cli.invoke_value(js, "probe-headless-sch")
print("原理图页：", r, flush=True)
time.sleep(12)
js2 = (f'try {{ const t = await eda.dmt_EditorControl.openDocument("{PCB}"); '
       f'await eda.dmt_EditorControl.waitForDocumentReady(t); '
       f'await eda.dmt_EditorControl.activateDocument(t); '
       f'return {{ok: true, tabId: t}}; }} catch(e) {{ return {{ok: false, err: e.message}}; }}')
r = cli.invoke_value(js2, "probe-headless-pcb")
print("PCB：", r, flush=True)
time.sleep(12)
print("探测结束", flush=True)
