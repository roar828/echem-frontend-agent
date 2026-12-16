#!/usr/bin/env python3
"""跑一个案例：JSON 参数 -> 选型 -> CLI 真实生成 TIA -> 体检 -> 转 PCB/布线 -> 导出。

用法：
  python3 run_case.py cases/case1-nano.json [--keep-gui] [--no-stop-on-fail]
产物：runs/<案例名>-<YYYYMMDD-HHMMSS>/report.json、step-*.json、exports/
全程 OFFLINE，不登录、不注册、不报名。
"""
import argparse
import base64
import json
import math
import re
import shutil
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from echem_agent import checks, generate, llm_parse, nl_parse
from echem_agent.cli import LcedaCli
from echem_agent.selection import select_opamp, select_tia

# 去耦电容（优化 3）：100nF 0603，Samsung CL10B104KB8NNNC（X7R ±10% 50V），
# 2026-12-16 在 OFFLINE 库内按 C 编号精确校验存在（C1591；搜索 "CL10B104" 前 8 条
# 即含该型号）。C2/C3 共用同一料号。
DECAP_SUPPLIER_ID = "C1591"
DECAP_SEARCH_KEYWORD = "CL10B104"

ROOT = Path(__file__).resolve().parent
PROJECTS = Path.home() / "LCEDA-Pro/projects"


def find_primitive_id(obj):
    if isinstance(obj, dict):
        if "primitiveId" in obj:
            return obj["primitiveId"]
        for v in obj.values():
            r = find_primitive_id(v)
            if r:
                return r
    return None


def pick(items, want_supplier=None, name_contains=None, footprint_prefix=None):
    cands = items or []
    if want_supplier:
        cands = [c for c in cands if c.get("supplierId") == want_supplier]
    if name_contains:
        cands = [c for c in cands if name_contains.upper() in (c.get("name") or "").upper()]
    if footprint_prefix:
        cands = [c for c in cands if (c.get("footprint") or "").startswith(footprint_prefix)]
    return cands[0] if cands else None


def cap_code_3digit(cf_farad):
    """电容 3 位数码：如 10pF->100，15nF->153。"""
    pf = cf_farad * 1e12
    exp = 0
    mant = pf
    while mant >= 100:
        mant /= 10
        exp += 1
    return f"{int(round(mant)):02d}{exp}"


class Runner:
    def __init__(self, case: dict, run_dir: Path):
        self.case = case
        self.run_dir = run_dir
        self.exports = run_dir / "exports"
        self.exports.mkdir(parents=True, exist_ok=True)
        self.cli = LcedaCli(run_dir=run_dir)
        self.report = {"case": case["name"], "started": datetime.now().isoformat(),
                       "steps": {}, "checks": [], "exports": {}}
        self.project_id = None
        self.page_uuid = None
        self.pcb_uuid = None

    def log(self, msg):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

    def poll_job(self, job_id, label, timeout=180):
        t0 = time.time()
        while time.time() - t0 < timeout:
            v = self.cli.invoke_value(generate.js_poll_job(job_id), f"poll-{label}")
            status = json.loads(v["status"]) if isinstance(v.get("status"), str) else v.get("status")
            state = (status or {}).get("state")
            self.log(f"  {label} 作业 {job_id}: {state} {status.get('progress')}%")
            if state == "completed":
                return status
            if state in ("failed", "cancelled", "error"):
                raise RuntimeError(f"{label} 作业失败：{status}")
            time.sleep(5)
        raise RuntimeError(f"{label} 作业超时 {timeout}s")

    def get_detail(self, designator):
        """读器件详情：拆 {ok,value} 信封；工程刚打开时偶发 PROJECT_NOT_FOUND，重试 3 次。"""
        last = None
        for _ in range(3):
            raw = self.cli.invoke_value(generate.js_detail(self.project_id, designator),
                                        f"detail-{designator}")
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(parsed, dict) and parsed.get("ok") is False:
                last = parsed
                time.sleep(3)
                continue
            inner = parsed.get("value", parsed) if isinstance(parsed, dict) else parsed
            return inner if isinstance(inner, dict) else parsed
        raise RuntimeError(f"读 {designator} 详情失败：{last}")

    def _place_vertical_cap(self, part, designator, x, y):
        """放一只 0603 电容并校验引脚为纵向（复用 C1 已验证的 rot90→rot0 重试逻辑）。

        返回 (primitive_id, pins)，pins 为 {pinNumber: (x, y)}。两种旋转下
        引脚均非纵向时直接失败，不硬编连线。
        """
        cid = None
        pins = None
        for rot in (90, 0):
            comp = self.cli.invoke_value(generate.js_place(
                self.project_id, part["libraryUuid"], part["name"], x, y, designator, rot),
                f"place-{designator.lower()}-rot{rot}")
            cid = find_primitive_id(comp)
            detail = self.get_detail(designator)
            pins = {p["pinNumber"]: (p["x"], p["y"]) for p in detail.get("pins", [])}
            self.log(f"{designator} rot{rot} 引脚：{pins}")
            if len(pins) == 2 and pins["1"][0] == pins["2"][0] \
                    and abs(pins["1"][1] - pins["2"][1]) == 40:
                break
            self.cli.invoke_value(generate.js_remove_component(self.project_id, cid),
                                  f"remove-{designator.lower()}-rot{rot}")
            cid = None
            pins = None
        assert cid, f"{designator} 两种旋转下引脚均非纵向，无法按已验证接法连线"
        return cid, pins

    @staticmethod
    def _pins_top_bottom(pins):
        """引脚坐标按 y 排序：返回 (x_top, y_top, x_bot, y_bot)，无极性不分 1/2。"""
        (x1, y1), (x2, y2) = pins["1"], pins["2"]
        return (x1, y1, x2, y2) if y1 <= y2 else (x2, y2, x1, y1)

    def run(self):
        case = self.case
        bury = set(case.get("bury") or [])
        self.report["bury"] = sorted(bury)
        # ---- 1. 选型（纯计算；case 未指定 opamp 时自动挑型，优化 3）----
        ifs_a = case["full_scale_current_nA"] * 1e-9
        f_target = case.get("target_bandwidth_hz", 1000)
        vfs = case.get("vout_full_scale_V", 1.0)
        opamp_name = case.get("opamp")
        auto_pick = None
        if not opamp_name:
            auto_pick = select_opamp(ifs_a, f_target, vfs)
            opamp_name = auto_pick["opamp"]
            self.log(f"自动挑型：{auto_pick['opamp_part']}（{auto_pick['rule']}）")
        spec = select_tia(ifs_a, vfs, f_target, opamp=opamp_name)
        if auto_pick:
            spec["auto_pick"] = auto_pick
        if not spec["opamp_placeable_in_v1"]:
            raise RuntimeError(
                f"运放 {spec['opamp']}（{spec['opamp_part']}）的库符号为分体子件，"
                "v1 生成链路暂不支持放置（见 selection.py OPAMPS 注释）；"
                "请改用 OPA2134 或 LF353，或先实现分体符号接线")
        self.report["selection"] = spec
        self.log(f"选型：{spec['opamp_part']} Rf={spec['rf_label']} Cf={spec['cf_label']} "
                 f"带宽={spec['bandwidth_hz']:.0f}Hz 偏置失调占满量程 {spec['bias_offset_pct_of_fs']:.4f}%")
        # ---- 1b. 仿真验证（优化 2）：AC + 噪声，写 report["simulation"]；仿真失败
        # 不阻塞生成链路（只记 findings），但 verdict 会如实反映
        from echem_agent import simulate as _sim
        sim = _sim.simulate_tia(spec)
        self.report["simulation"] = sim
        self.log(f"仿真：带宽 {sim['ac']['f_minus3db_hz']:.0f}Hz（公式 "
                 f"{sim['formula_bandwidth_hz']:.0f}Hz，偏差 "
                 f"{sim['bandwidth_deviation_from_formula_pct']:+.1f}%），噪声占满量程 "
                 f"{sim['noise']['pct_of_full_scale']:.4f}%，verdict={sim['verdict']}")
        # ---- 1c. 多量程切换评估（优化 3）：三档选型 + 仿真 + 开关影响，纯计算
        range_eval = _sim.evaluate_ranges(vfs)
        self.report["range_switch"] = range_eval
        self.report["checks"] += checks.check_range_switch(range_eval)
        for r in range_eval["ranges"]:
            self.log(f"量程 {r['range_id']}：{r['opamp']} Rf={r['rf_label']} "
                     f"带宽={r['sim_bandwidth_hz']:.0f}Hz 噪声占满量程 "
                     f"{r['sim_noise_pct_of_full_scale']:.4f}% 开关漏电流占比 "
                     f"{r['switch']['ileak_pct_of_full_scale']:.4f}% verdict={r['verdict']}")
        if bury:
            self.log(f"埋坑模式：{sorted(bury)}")
        # 埋坑“反馈电容缺失”：选型体检按 Cf 缺失判定（fail），而不是按正常 Cf 算通过
        cf_for_check = None if "missing_feedback_capacitor" in bury else spec["cf_farad"]
        self.report["checks"] += checks.check_rf_cf(
            spec["rf_ohm"], cf_for_check, spec["target_bandwidth_hz"],
            spec["vout_full_scale_v"], case["full_scale_current_nA"] * 1e-9)

        # ---- 2. 启动 CLI ----
        sid = self.cli.start()
        self.log(f"GUI 会话 {sid}，doctor 已连通")
        proj_name = case["project_name"]
        proj_dir = PROJECTS / proj_name
        if proj_dir.exists():
            shutil.rmtree(proj_dir)
            self.log(f"已清理旧工程目录 {proj_dir}")

        # ---- 3. 新建工程、打开、探查（须先 open 再探查，否则 getAll* 返回 undefined）----
        self.project_id = self.cli.invoke_value(generate.js_create_project(proj_name), "create-project")["projectUuid"]
        self.log(f"工程 {proj_name} projectUuid={self.project_id}")
        # 打开工程后切换到该工程的 headless 会话再 invoke（与 cli-test3 的 invoke.sh 一致）
        self.cli.session_id = self.cli.open_project(str(proj_dir / f"{proj_name}.eprj3"))
        self.log(f"已打开工程，会话 {self.cli.session_id}")
        # ---- 3b. 从客户端落盘的工程文件解析 UUID（getAllSchematicsInfo 在 headless 会话里
        # 返回 []，见 runs 日志；磁盘 .ecfg/.esch2 首行 DOCHEAD/META 即客户端生成的真实 UUID）----
        # 教训（2026-12-16 演示录制）：--text 重跑同一工程名时，createProject 可能返回
        # 已有工程的 UUID 但编辑器未重新落盘 sch/Schematic1.ecfg（60 秒等待后仍缺失，
        # FileNotFoundError）。绕法：缺失时重建一次工程再等一轮，仍缺失才明确报错。
        import re as _re
        sch_dir = proj_dir / "sch" / "Schematic1"
        pcb_file = proj_dir / "pcb" / "PCB1.epcb2"

        def _wait_for_layout():
            for _ in range(12):
                if pcb_file.exists() and (sch_dir / "Schematic1.ecfg").exists():
                    return True
                time.sleep(5)
            return False

        if not _wait_for_layout():
            self.log("工程文件 60 秒未落盘，重建一次工程再等一轮")
            self.project_id = self.cli.invoke_value(
                generate.js_create_project(proj_name), "create-project-retry")["projectUuid"]
            self.cli.session_id = self.cli.open_project(str(proj_dir / f"{proj_name}.eprj3"))
            if not _wait_for_layout():
                raise RuntimeError(
                    f"工程文件未落盘：{sch_dir / 'Schematic1.ecfg'} 与 {pcb_file} 在重建后仍缺失，"
                    f"工程目录现存：{sorted(p.name for p in proj_dir.iterdir()) if proj_dir.exists() else '目录不存在'}")
        ecfg = (sch_dir / "Schematic1.ecfg").read_text(encoding="utf-8", errors="ignore")
        sch_uuid = _re.search(r'"uuid":"([0-9a-f]+)"', ecfg).group(1)
        self.pcb_uuid = _re.search(r'"board":"([0-9a-f]+)"', ecfg).group(1)
        self.log(f"磁盘解析：原理图 {sch_uuid}，PCB {self.pcb_uuid}")
        page = self.cli.invoke_value(generate.js_create_page(sch_uuid), "create-page")
        self.page_uuid = page["pageUuid"]
        self.log(f"原理图页 P2={self.page_uuid}，PCB={self.pcb_uuid}")

        # ---- 4. 选型：OFFLINE 库精确校验 ----
        op = self.cli.invoke_value(generate.js_search(spec["opamp_search_keyword"]), "search-opamp")
        opamp = pick(op, want_supplier=spec["opamp_supplier_id"])
        assert opamp, f"库内未找到 {spec['opamp_supplier_id']}"
        self.log(f"运放：{opamp['name']} {opamp['supplierId']} {opamp['footprint']}")

        r_items = []
        if "bom_missing_supplier_id" in bury:
            # 埋坑：用 OFFLINE 库内无 supplierId 的通用电阻 Res_0603（实测搜索返回
            # supplierId=None、footprint=R0603），不用带 C 编号的 RC0603 器件。
            # 库冷启动时首搜可能报 DOCUMENT_NOT_READY，重试 3 次。
            r = None
            for _attempt in range(3):
                try:
                    r_items = self.cli.invoke_value(generate.js_search("Resistor", 10), "search-generic-resistor")
                    r = pick(r_items, name_contains="Res_0603", footprint_prefix="R0603")
                    if r and not r.get("supplierId"):
                        break
                    r = None
                except RuntimeError:
                    time.sleep(3)
            assert r, f"库内未找到无 supplierId 的通用电阻 Res_0603：{r_items}"
            self.log(f"埋坑反馈电阻（无 C 编号）：{r['name']} supplierId={r.get('supplierId')} {r['footprint']}")
        else:
            for kw in [f"RC0603JR-07{spec['rf_label']}", spec["rf_label"]]:
                r_items = self.cli.invoke_value(generate.js_search(kw), "search-resistor")
                r = pick(r_items, name_contains=spec["rf_label"], footprint_prefix="R0603")
                if r:
                    break
            assert r, f"库内未找到 {spec['rf_label']} 0603 电阻：{r_items}"
            self.log(f"反馈电阻：{r['name']} {r['supplierId']} {r['footprint']}")

        c = None
        if "missing_feedback_capacitor" in bury:
            self.log("埋坑：不搜索、不放置反馈电容 C1")
        else:
            code = cap_code_3digit(spec["cf_farad"])
            c_items = []
            for kw in [f"CL10B{code}", spec["cf_label"]]:
                c_items = self.cli.invoke_value(generate.js_search(kw), "search-capacitor")
                c = pick(c_items, name_contains=code, footprint_prefix="C0603")
                if c:
                    break
            assert c, f"库内未找到 {spec['cf_label']}（数码 {code}）0603 电容：{c_items}"
            self.log(f"反馈电容：{c['name']} {c['supplierId']} {c['footprint']}")
        self.report["parts"] = {"U1": opamp, "R1": r}
        if c:
            self.report["parts"]["C1"] = c

        # ---- 4b. 去耦电容（优化 3）：100nF 0603，按 C 编号精确校验，不模糊直取 ----
        d_items = self.cli.invoke_value(
            generate.js_search(DECAP_SEARCH_KEYWORD, 10), "search-decap")
        decap = pick(d_items, want_supplier=DECAP_SUPPLIER_ID, footprint_prefix="C0603")
        assert decap, f"库内未找到 {DECAP_SUPPLIER_ID}（{DECAP_SEARCH_KEYWORD}）：{d_items}"
        self.report["parts"]["C2"] = decap
        self.report["parts"]["C3"] = decap
        self.log(f"去耦电容：{decap['name']} {decap['supplierId']} {decap['footprint']}（C2/C3 共用）")

        # ---- 5. 放器件（一次放到位）----
        u1 = self.cli.invoke_value(generate.js_place(
            self.project_id, opamp["libraryUuid"], opamp["name"], 200, 200, "U1", 0), "place-u1")
        u1_id = find_primitive_id(u1)
        r1 = self.cli.invoke_value(generate.js_place(
            self.project_id, r["libraryUuid"], r["name"], 120, 210, "R1", 90), "place-r1")
        # C1：不同电容符号默认方向不同（0603CG150J500NT rot0 为横向，引脚 (80,210)/(120,210)，
        # 会与 IN 线短路）。先 rot90 放，读引脚坐标校验为纵向（同 x、y 相差 40）；
        # 若仍横向，删掉重放 rot0；两次都不纵向则直接失败，不硬编连线。
        # 埋坑缺 C1 时不放 C1。
        c1_id = None
        if c is None:
            self.log("埋坑：C1 未放置")
        else:
            for rot in (90, 0):
                c1 = self.cli.invoke_value(generate.js_place(
                    self.project_id, c["libraryUuid"], c["name"], 100, 210, "C1", rot), f"place-c1-rot{rot}")
                c1_id = find_primitive_id(c1)
                c1_detail = self.get_detail("C1")
                pins = {p["pinNumber"]: (p["x"], p["y"]) for p in c1_detail.get("pins", [])}
                self.log(f"C1 rot{rot} 引脚：{pins}")
                if len(pins) == 2 and pins["1"][0] == pins["2"][0] and abs(pins["1"][1] - pins["2"][1]) == 40:
                    break
                self.cli.invoke_value(generate.js_remove_component(self.project_id, c1_id), f"remove-c1-rot{rot}")
                c1_id = None
            assert c1_id, "C1 两种旋转下引脚均非纵向，无法按已验证接法连线"
        if "bom_missing_supplier_id" in bury:
            r1_detail = self.get_detail("R1")
            r1_pins = {p["pinNumber"]: (p["x"], p["y"]) for p in r1_detail.get("pins", [])}
            self.log(f"埋坑 R1 引脚：{r1_pins}")
        # 去耦电容 C2/C3（优化 3）：C2 靠近 U1 的 V+ 引脚，C3 靠近 V- 引脚；
        # 引脚纵向校验通过后才连线（见 js_wire_decoupling）。
        c2_id, c2_pins = self._place_vertical_cap(decap, "C2", 300, 215)
        c3_id, c3_pins = self._place_vertical_cap(decap, "C3", 150, 140)
        self.report["decoupling"] = {
            "part": decap,
            "C2": {"placed_at": [300, 215], "pins": c2_pins},
            "C3": {"placed_at": [150, 140], "pins": c3_pins},
        }
        self.log(f"已放 U1={u1_id} R1={find_primitive_id(r1)} C1={c1_id} C2={c2_id} C3={c3_id}")

        # ---- 6. 连线 + 网络符号 + No-Connect ----
        wires = self.cli.invoke_value(
            generate.js_wire_tia(self.project_id, include_c1=c is not None), "wire-tia")
        assert all(v.get("ok") for v in wires.values() if isinstance(v, dict)), f"连线失败：{wires}"
        detail = self.get_detail("U1")
        pin_names = spec["opamp_pin_names"]
        unused_names = (pin_names["+INB"], pin_names["-INB"], pin_names["OUTB"])
        unused = [p["pinId"] for p in detail.get("pins", [])
                  if p.get("pinName") in unused_names]
        assert len(unused) == 3, \
            f"U1 未用引脚应为 3 个 {unused_names}，实际 {unused}（detail={str(detail)[:500]}）"
        flags = self.cli.invoke_value(
            generate.js_flags_noconnect(self.project_id, u1_id, unused,
                                        connect_gnd="reference_electrode_floating" not in bury),
            "flags-noconnect")
        self.log(f"连线/网络符号/No-Connect 完成，未用引脚 {len(unused)} 个")
        # 去耦连线（优化 3）：用读回的真实引脚坐标，不硬编
        dec_wires = self.cli.invoke_value(
            generate.js_wire_decoupling(self.project_id,
                                        self._pins_top_bottom(c2_pins),
                                        self._pins_top_bottom(c3_pins)),
            "wire-decoupling")
        assert all(v.get("ok") for v in dec_wires.values() if isinstance(v, dict)), \
            f"去耦连线失败：{dec_wires}"
        self.log(f"去耦连线完成：C2 跨 +5V/GND，C3 跨 -5V/GND")

        # ---- 7. 网表 + 原理图 DRC + 领域体检 ----
        nd = self.cli.invoke_value(generate.js_netlist_drc(self.page_uuid), "netlist-drc")
        netlist = {k: {pk: pv for pk, pv in v.items() if pk != "__props"}
                   for k, v in (nd.get("netlist") or {}).items()}
        bom_comps = []
        for desig, v in (nd.get("netlist") or {}).items():
            p = v.get("__props", {})
            bom_comps.append({"designator": desig, "supplier_id": p.get("supplierId"),
                              "device": p.get("device"), "footprint": p.get("footprint")})
        self.report["netlist"] = netlist
        self.report["sch_drc"] = {"violations": nd.get("violations"), "passed_strict": nd.get("passed")}
        self.report["checks"] += checks.check_netlist(netlist, spec["opamp_pin_names"])
        self.report["checks"] += checks.check_ref_input(
            netlist, spec["bias_offset_pct_of_fs"], spec["opamp_pin_names"])
        self.report["checks"] += checks.check_bom(bom_comps)
        self.report["checks"] += checks.check_sch_drc(nd.get("violations") or [])
        self.report["checks"] += checks.check_ground_decoupling(netlist, bom_comps)
        self.log(f"网表：{netlist}")
        self.log(f"原理图 DRC 违规 {len(nd.get('violations') or [])} 条，strict passed={nd.get('passed')}")

        # ---- 7b. 埋坑案例：体检未通过即止步，不转 PCB、不导出制造包 ----
        if bury:
            self.report["verdict"] = checks.summarize(self.report["checks"])
            self.report["export_blocked"] = True
            self.report["export_blocked_reason"] = (
                f"体检 verdict={self.report['verdict']}，未通过：不转 PCB、不导出 Gerber/BOM")
            self.report["finished"] = datetime.now().isoformat()
            self.log(f"埋坑案例止步：verdict={self.report['verdict']}，未导出制造包")
            return self.report

        # ---- 8. 转 PCB ----
        imp = self.cli.invoke_value(generate.js_import_pcb(self.pcb_uuid, self.project_id), "import-pcb")
        assert imp.get("imported"), f"转 PCB 失败：{imp}"
        # PCB 网表按引脚号比对（引脚名在 PCB 网表里可能为空）
        pcb_net = imp.get("pcbNetlist") or {}
        expected_pcb = {"U1": {"1": "OUT", "2": "IN", "3": "GND", "4": "-5V", "8": "+5V"},
                        "R1": {"1": "IN", "2": "OUT"}, "C1": {"1": "IN", "2": "OUT"},
                        "C2": {"1": "+5V", "2": "GND"}, "C3": {"1": "-5V", "2": "GND"}}
        for desig, pins in expected_pcb.items():
            if desig in ("R1", "C1", "C2", "C3"):
                # 无极性器件：引脚号互换不影响电气连接，只比对网络集合
                got_set = {pcb_net.get(desig, {}).get(num) for num in pins}
                assert got_set == set(pins.values()), \
                    f"PCB 网表不一致：{desig} 两端网络={got_set}，预期 {set(pins.values())}，全网表 {pcb_net}"
                continue
            for num, want in pins.items():
                got = pcb_net.get(desig, {}).get(num)
                assert got == want, f"PCB 网表不一致：{desig} 引脚 {num}={got!r}，预期 {want!r}，全网表 {pcb_net}"
        self.report["pcb_netlist"] = pcb_net
        self.log(f"转 PCB：{imp.get('pcbComps')}")
        rat = self.cli.invoke_value(generate.js_ratlines(), "ratlines-before")
        self.log(f"转 PCB 后飞线 {rat.get('total')} 条")

        # ---- 9. 自动布局 -> 板框 -> 自动布线 ----
        layout_job = self.cli.invoke_value(generate.js_start_autolayout(), "autolayout")
        self.poll_job(layout_job["job"]["jobId"], "自动布局")
        pos = self.cli.invoke_value(generate.js_positions(), "positions")
        # 去耦距离检查（优化 3）：用布局后 PCB 器件原点距离作代理
        dists = checks.pcb_origin_distances(pos)
        self.report["decoupling"]["pcb_distances_mil"] = dists
        self.report["checks"] += checks.check_decoupling_distance(pos)
        self.log(f"去耦距离（器件原点代理，mil）：{dists}")
        xs = [p["x"] for p in pos]; ys = [p["y"] for p in pos]
        margin = 200
        x1, y1, x2, y2 = int(min(xs) - margin), int(min(ys) - margin), int(max(xs) + margin), int(max(ys) + margin)
        outline = self.cli.invoke_value(generate.js_board_outline(x1, y1, x2, y2), "board-outline")
        assert outline.get("polylineId"), f"画板框失败：{outline}"
        self.log(f"布局后 {pos}，板框 ({x1},{y1})-({x2},{y2}) id={outline['polylineId']}")
        route_job = self.cli.invoke_value(generate.js_start_autoroute(), "autoroute")
        self.poll_job(route_job["job"]["jobId"], "自动布线")
        rat2 = self.cli.invoke_value(generate.js_ratlines(), "ratlines-after")
        self.log(f"布线后飞线 {rat2.get('total')} 条")
        assert rat2.get("total") == 0, f"布线后仍有飞线：{rat2}"

        # ---- 10. PCB DRC（板框压焊盘时放大一次重跑）----
        drc = self.cli.invoke_value(generate.js_pcb_drc(), "pcb-drc")
        if drc.get("drcCount"):
            self.log(f"PCB DRC {drc['drcCount']} 条，先放大板框重跑：{drc.get('drc')}")
            self.cli.invoke_value(generate.js_delete_outline(outline["polylineId"]), "delete-outline")
            outline = self.cli.invoke_value(
                generate.js_board_outline(x1 - 150, y1 - 150, x2 + 150, y2 + 150), "board-outline2")
            drc = self.cli.invoke_value(generate.js_pcb_drc(), "pcb-drc2")
        self.report["pcb_drc"] = drc
        self.report["checks"] += checks.check_pcb_drc(drc.get("drc") or [])
        self.log(f"PCB DRC 违规 {drc.get('drcCount')} 条 passed={drc.get('passed')}，铜线 {drc.get('lines')}")

        # ---- 11. 导出制造包 ----
        exp = self.cli.invoke_value(generate.js_export(case["project_name"]), "export")
        sch_bom = self.cli.invoke_value(
            generate.js_export_sch_bom(self.page_uuid, case["project_name"]), "export-sch-bom")
        for key, item in [("gerber", exp.get("gerber")), ("bom_pcb", exp.get("bom")),
                          ("bom_sch", sch_bom.get("bomSch"))]:
            assert item, f"导出失败 {key}：{exp} {sch_bom}"
            data = base64.b64decode(item["b64"])
            path = self.exports / item["name"]
            path.write_bytes(data)
            self.report["exports"][key] = {"file": item["name"], "size": len(data),
                                           "path": str(path)}
            self.log(f"导出 {item['name']} {len(data)} 字节")
        self._verify_exports(spec)

        self.report["verdict"] = checks.summarize(self.report["checks"])
        self.report["finished"] = datetime.now().isoformat()
        return self.report

    def _verify_exports(self, spec):
        """验导出文件内容真实（不是空壳）：Gerber 含走线、xlsx 含所选运放与去耦电容。"""
        g = self.exports / self.report["exports"]["gerber"]["file"]
        with zipfile.ZipFile(g) as z:
            names = z.namelist()
            gtl = z.read([n for n in names if n.upper().endswith(".GTL")][0]).decode("ascii", "ignore")
            assert "D01" in gtl, "Gerber GTL 无走线"
            self.report["exports"]["gerber"]["files"] = names
            self.report["exports"]["gerber"]["gtl_has_trace"] = True
        # BOM 须含本次选型的运放（名 + C 编号）与去耦电容（C1591）
        for key in ("bom_pcb", "bom_sch"):
            f = self.exports / self.report["exports"][key]["file"]
            with zipfile.ZipFile(f) as z:
                ss = z.read("xl/sharedStrings.xml").decode("utf-8", "ignore")
                for part in (spec["opamp"], spec["opamp_supplier_id"],
                             "CL10B104", DECAP_SUPPLIER_ID):
                    assert part in ss, f"{key} 缺 {part}"
            self.report["exports"][key]["contains_opamp"] = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case", nargs="?", help="案例 JSON，如 cases/case1-nano.json")
    ap.add_argument("--text", help="自然语言需求，如 \"三电极，测 ±100 nA，带宽 1kHz，±5V\"")
    ap.add_argument("--text-file", help="从文本文件读入自然语言需求（UTF-8）")
    ap.add_argument("--llm", choices=["deepseek"],
                    help="先用大模型解析自然语言（目前只支持 deepseek，模型 deepseek-chat，"
                         "key 从环境变量 DEEPSEEK_API_KEY 读）；失败时明确记录并回落到规则版解析")
    ap.add_argument("--keep-gui", action="store_true", help="跑完不关 GUI（调试用）")
    args = ap.parse_args()
    if args.llm and not (args.text or args.text_file):
        ap.error("--llm 只能与 --text / --text-file 联用（大模型只负责解析自然语言）")
    if bool(args.case) == bool(args.text or args.text_file):
        ap.error("须二选一：给一个案例 JSON，或给 --text / --text-file")
    if args.text and args.text_file:
        ap.error("--text 与 --text-file 只能给一个")
    parsed = None
    if args.text or args.text_file:
        text = args.text if args.text else Path(args.text_file).read_text(encoding="utf-8")
        parsed, parse_source, fallback_reason = llm_parse.parse_with_fallback(
            text, llm=args.llm)
        print(f"自然语言输入：{parsed['text']}")
        print(f"解析来源：{parse_source}"
              + (f"（模型 deepseek-chat）" if parse_source == "deepseek" else "（规则版）"))
        if fallback_reason:
            print(f"  [回落] {fallback_reason}")
        if parsed["ok"]:
            print(f"解析结果：{json.dumps(parsed['params'], ensure_ascii=False)}")
        for a in parsed["assumptions"]:
            print(f"  [假设] {a}")
        for w in parsed["warnings"]:
            print(f"  [提醒] {w}")
        if not parsed["ok"]:
            # 关键参数缺失/模糊：明确追问，不启动 CLI、不静默猜值往下跑
            ts = datetime.now().strftime("%Y%m%d-%H%M%S")
            run_dir = ROOT / "runs" / f"nl-text-{ts}"
            run_dir.mkdir(parents=True)
            report = {"case": "nl-text", "started": datetime.now().isoformat(),
                      "verdict": "parse_failed", "nl_parse": parsed,
                      "finished": datetime.now().isoformat()}
            (run_dir / "report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
            print("解析未通过，未启动 CLI。需要追问：")
            for q in parsed["questions"]:
                print(f"  [追问] {q}")
            print(f"报告：{run_dir / 'report.json'}")
            return 2
        case = nl_parse.to_case(parsed)
    else:
        case = json.loads(Path(args.case).read_text(encoding="utf-8"))
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = ROOT / "runs" / f"{case['name']}-{ts}"
    run_dir.mkdir(parents=True)
    runner = Runner(case, run_dir)
    if parsed is not None:
        runner.report["nl_parse"] = parsed
    try:
        report = runner.run()
    except Exception as e:
        runner.report["verdict"] = "error"
        runner.report["error"] = f"{type(e).__name__}: {e}"
        print(f"失败：{e}", flush=True)
        raise
    finally:
        (run_dir / "report.json").write_text(
            json.dumps(runner.report, ensure_ascii=False, indent=1), encoding="utf-8")
        if not args.keep_gui:
            runner.cli.stop()
            print("GUI/Xvfb 已清理")
    print(f"\n结论：{runner.report['verdict']}，报告：{run_dir / 'report.json'}")
    for c in runner.report["checks"]:
        print(f"  [{c['level']}] {c['rule']}: {c['message']}")
    return 0 if runner.report["verdict"] in ("pass", "warn") else 1


if __name__ == "__main__":
    raise SystemExit(main())
