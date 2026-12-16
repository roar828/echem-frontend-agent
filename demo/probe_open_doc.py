#!/usr/bin/env python3
"""探测 openDocument 的正确调用形式（只读探测，不改工程）。"""
import sys
sys.path.insert(0, "/home/hatch/workspace/goals/eda-agent/work/echem-agent")
from echem_agent.cli import LcedaCli

PAGE = "7437907305daedb2"
cli = LcedaCli()
sid = cli.start()
print("GUI 会话：", sid, flush=True)
cli.open_project("/home/hatch/LCEDA-Pro/projects/EChemCase4/EChemCase4.eprj3")
print("工程已打开", flush=True)

variants = {
    "bare-string": f'eda.dmt_EditorControl.openDocument("{PAGE}")',
    "object-literal-like-prod": f'eda.dmt_EditorControl.openDocument({{"{PAGE}"}})',
    "object-named": f'eda.dmt_EditorControl.openDocument({{documentUuidOrTabId: "{PAGE}"}})',
}
for name, expr in variants.items():
    js = (f'try {{ const t = await {expr}; '
          f'await eda.dmt_EditorControl.waitForDocumentReady(t); '
          f'return {{ok: true, tabId: t}}; }} catch(e) {{ return {{ok: false, err: e.message}}; }}')
    try:
        r = cli.invoke_value(js, f"probe-{name}")
        print(name, "->", r, flush=True)
        if isinstance(r, dict) and r.get("ok"):
            break
    except Exception as e:
        print(name, "-> EXC", e, flush=True)
