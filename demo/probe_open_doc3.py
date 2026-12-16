#!/usr/bin/env python3
"""探测：直接跑生产环境的 js_netlist_drc，看 openDocument 是否成功。"""
import sys
sys.path.insert(0, "/home/hatch/workspace/goals/eda-agent/work/echem-agent")
from echem_agent.cli import LcedaCli
from echem_agent import generate

PAGE = "7437907305daedb2"
cli = LcedaCli()
sid = cli.start()
print("GUI 会话：", sid, flush=True)
headless = cli.open_project("/home/hatch/LCEDA-Pro/projects/EChemCase4/EChemCase4.eprj3")
print("headless 会话：", headless, flush=True)
cli.session_id = headless
js = generate.js_netlist_drc(PAGE)
r = cli.invoke(js, "probe-prod-js")
print("生产 JS 回包 ok =", r.get("ok"), flush=True)
v = r.get("value") or {}
print("tabId =", v.get("tabId"), "tabErr =", v.get("tabErr"), flush=True)
print("netlist keys =", list((v.get("netlist") or {}).keys()), flush=True)
