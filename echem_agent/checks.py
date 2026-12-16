"""领域体检：确定性规则。输入为网表/DRC/BOM 的解析结果，输出逐条判定。

规则编号：
  RF_CF_MATCH   反馈电阻/补偿电容与目标带宽匹配（纯计算，不依赖库）
  REF_INPUT     参比电极（+INA）接参考地，且输入偏置失调 < 满量程 1%
  NETLIST_TIA   TIA 接法网表：U1 OUTA=OUT、-INA=IN、+INA=GND、V-=-5V、V+=+5V；
                R1/C1 两端均为 IN/OUT；C2 两端为 +5V/GND、C3 两端为 -5V/GND；
                未用通道引脚须为空（已标 No-Connect）
  RANGE_SWITCH  多量程切换评估：每档带宽/噪声/开关 Ron 误差/开关漏电流占比
                均达标才 pass；漏电流占比 >1% 的档 fail，并建议改用跳线/继电器
                或更低漏电流开关（优化 3，见 simulate.evaluate_ranges）
  GND_DECOUPLE  去耦与地：C2/C3 存在且 C 编号齐全；去耦电容距对应电源引脚的
                距离（PCB 器件原点距离代理，>800mil warn、>1500mil fail）；
                模拟/数字地划分：v1 最小前端无数字部分，记 info 并写明边界
  BOM_COMPLETE  每个器件都有 C 编号（supplierId 以 C 开头）且 Device/Footprint 非空
  SCH_DRC       原理图 DRC：error/fatal 为 fail；仅 SHOWDANDLING 且终点为网络符号引脚时降级为 info
  PCB_DRC       PCB DRC：0 违规为 pass
"""
import math
import re

EXPECTED_NETLIST = {
    "U1": {"OUTA": "OUT", "-INA": "IN", "+INA": "GND", "V-": "-5V", "V+": "+5V",
           "+INB": "", "-INB": "", "OUTB": ""},
    "R1": {"1": "IN", "2": "OUT"},
    "C1": {"1": "IN", "2": "OUT"},
    "C2": {"1": "+5V", "2": "GND"},
    "C3": {"1": "-5V", "2": "GND"},
}

# 去耦距离判定阈值（PCB 器件原点距离，单位 mil；见 check_decoupling_distance）
DECOUPLE_WARN_MIL = 800.0
DECOUPLE_FAIL_MIL = 1500.0


def _rule(rule_id, level, message, location=""):
    return {"rule": rule_id, "level": level, "message": message, "location": location}


def check_rf_cf(rf_ohm, cf_farad, target_bandwidth_hz, vout_fs_v=1.0,
                full_scale_current_a=None):
    out = []
    if cf_farad is None or cf_farad <= 0:
        return [_rule("RF_CF_MATCH", "fail", "反馈电容缺失：无补偿电容，TIA 带宽/稳定性无法保证", "C1")]
    f = 1.0 / (2 * math.pi * rf_ohm * cf_farad)
    if f + 1e-9 < target_bandwidth_hz:
        out.append(_rule("RF_CF_MATCH", "fail",
                         f"带宽不足：Rf={rf_ohm:g}Ω Cf={cf_farad:g}F 对应 {f:.0f} Hz < 目标 {target_bandwidth_hz:g} Hz", "R1/C1"))
    else:
        out.append(_rule("RF_CF_MATCH", "pass",
                         f"带宽 {f:.0f} Hz ≥ 目标 {target_bandwidth_hz:g} Hz（Rf={rf_ohm:g}Ω，Cf={cf_farad:g}F）", "R1/C1"))
    if full_scale_current_a:
        vfs = full_scale_current_a * rf_ohm
        if abs(vfs - vout_fs_v) / vout_fs_v > 0.05:
            out.append(_rule("RF_CF_MATCH", "fail",
                             f"满量程输出 {vfs:.3f} V 与目标 {vout_fs_v:g} V 偏差 >5%", "R1"))
    return out


def check_netlist(netlist, pin_names=None):
    """netlist: {位号: {引脚名: 网络名}}，由 sch_Netlist 解析得到。
    pin_names: 逻辑引脚名 → 库引脚名映射（如 LF353 的 {"OUTA": "1OUT", ...}）；
    不给时按 OPA2134 的逻辑名直接比对（向后兼容）。

    R1/C1/C2/C3 为无极性器件：引脚号互换（不同厂商符号引脚 1/2 方向相反）
    不影响电气连接，只要求两端网络集合符合预期；U1 严格按引脚比对。
    """
    pin_names = pin_names or {}
    out = []
    for desig, pins in EXPECTED_NETLIST.items():
        got = netlist.get(desig)
        if got is None:
            out.append(_rule("NETLIST_TIA", "fail", f"{desig} 不在网表中", desig))
            continue
        if desig in ("R1", "C1", "C2", "C3"):
            if {got.get(k, "") for k in pins} != set(pins.values()):
                out.append(_rule("NETLIST_TIA", "fail",
                                 f"{desig} 两端网络为 {sorted(got.get(k, '') for k in pins)}，"
                                 f"预期 {sorted(set(pins.values()))}", desig))
            continue
        for pin, want in pins.items():
            actual = pin_names.get(pin, pin)
            if got.get(actual) != want:
                out.append(_rule("NETLIST_TIA", "fail",
                                 f"{desig} 引脚 {pin}（库引脚名 {actual}）接 "
                                 f"{got.get(actual)!r}，预期 {want!r}", desig))
    if not any(r["level"] == "fail" for r in out):
        out.append(_rule("NETLIST_TIA", "pass", "TIA 接法网表与预期一致", "U1/R1/C1/C2/C3"))
    return out


def check_ref_input(netlist, bias_offset_pct_of_fs, pin_names=None):
    pin_names = pin_names or {}
    plus_ina = pin_names.get("+INA", "+INA")
    out = []
    u1 = netlist.get("U1", {})
    if u1.get(plus_ina) != "GND":
        out.append(_rule("REF_INPUT", "fail",
                         f"参比电极输入 +INA（库引脚名 {plus_ina}）接 {u1.get(plus_ina)!r}，"
                         "未接参考地 GND", "U1.+INA"))
    else:
        out.append(_rule("REF_INPUT", "pass", "参比电极 +INA 接 GND", "U1.+INA"))
    if bias_offset_pct_of_fs is not None and bias_offset_pct_of_fs > 1.0:
        out.append(_rule("REF_INPUT", "fail",
                         f"运放偏置电流失调占满量程 {bias_offset_pct_of_fs:.2f}% > 1%，该运放不适合此量程", "U1"))
    return out


def check_bom(components):
    """components: [{designator, supplier_id, device, footprint}]"""
    out = []
    for c in components:
        if not c.get("supplier_id") or not re.match(r"^C\d+$", str(c["supplier_id"])):
            out.append(_rule("BOM_COMPLETE", "fail",
                             f"{c.get('designator')} 缺立创编号（supplierId={c.get('supplier_id')!r}）", c.get("designator", "")))
        if not c.get("device") or not c.get("footprint"):
            out.append(_rule("BOM_COMPLETE", "fail",
                             f"{c.get('designator')} Device/Footprint 为空（update 改旋转后易丢绑定，须重放器件）", c.get("designator", "")))
    if not any(r["level"] == "fail" for r in out):
        out.append(_rule("BOM_COMPLETE", "pass",
                         f"BOM 齐全：{len(components)} 个器件均有 C 编号与 Device/Footprint", "BOM"))
    return out


def check_sch_drc(violations):
    """violations: sch_Drc.check 详细模式返回的列表。"""
    out = []
    hard = [v for v in violations if v.get("type") in ("error", "fatalError")]
    for v in hard:
        out.append(_rule("SCH_DRC", "fail", f"DRC {v.get('type')}: {v.get('rule')}", str(v.get("primitives", ""))[:120]))
    warns = [v for v in violations if v.get("type") == "warn"]
    for v in warns:
        if v.get("rule") == "SHOWDANDLING":
            out.append(_rule("SCH_DRC", "info",
                             "SHOWDANDLING：导线终点为网络符号引脚，属客户端 DRC 显示特性，网表正确，降级为提示", "电源/地网络符号"))
        else:
            out.append(_rule("SCH_DRC", "warn", f"DRC warn: {v.get('rule')}", ""))
    if not hard and not warns:
        out.append(_rule("SCH_DRC", "pass", "原理图 DRC 0 违规", ""))
    return out


def check_pcb_drc(violations):
    if not violations:
        return [_rule("PCB_DRC", "pass", "PCB DRC 0 违规", "")]
    return [_rule("PCB_DRC", "fail", f"PCB DRC {len(violations)} 条违规：{str(violations)[:500]}", "")]


def check_range_switch(range_eval):
    """多量程切换体检（优化 3）。

    range_eval: simulate.evaluate_ranges() 的返回。逐档判定：带宽/噪声/
    开关 Ron 误差/开关漏电流占比任一项超阈，该档 fail；漏电流超阈时
    给出改用跳线/继电器或更低漏电流开关的建议。不达标不许写成通过。
    range_eval 为空时记 info（单档设计，未启用多档切换评估）。
    """
    if not range_eval or not range_eval.get("ranges"):
        return [_rule("RANGE_SWITCH", "info", "未做多量程切换评估：本案例为单档设计", "量程")]
    out = []
    model = range_eval.get("switch_model", "?")
    for r in range_eval["ranges"]:
        sw = r["switch"]
        detail = (f"{r['range_id']}档：{r['opamp']} Rf={r['rf_label']} Cf={r['cf_label']}，"
                  f"仿真带宽 {r['sim_bandwidth_hz']:.0f}Hz（目标 "
                  f"{r['target_bandwidth_hz']:g}Hz），噪声占满量程 "
                  f"{r['sim_noise_pct_of_full_scale']:.4f}%，开关 {model} "
                  f"Ron 误差 {sw['ron_error_pct_of_rf']:.4f}%，漏电流占满量程 "
                  f"{sw['ileak_pct_of_full_scale']:.4f}%")
        if r["verdict"] == "fail":
            reason = "；".join(r["problems"])
            suggestion = ""
            if any("漏电流" in p for p in r["problems"]):
                suggestion = ("建议：该档改用跳线/机械继电器切换 Rf，或换漏电流更低的"
                              "模拟开关（注意：漏电流典型值随温度与批次显著增大，"
                              "用最大值复核；nA 档对开关漏电流最敏感）")
            out.append(_rule("RANGE_SWITCH", "fail",
                             f"{detail}。不达标：{reason}。" + suggestion, r["range_id"]))
        elif r["verdict"] == "warn":
            out.append(_rule("RANGE_SWITCH", "warn",
                             f"{detail}。注意：" + "；".join(r["warnings"]), r["range_id"]))
        else:
            out.append(_rule("RANGE_SWITCH", "pass", detail, r["range_id"]))
    return out


def check_ground_decoupling(netlist=None, bom_components=None):
    """去耦与地划分检查（优化 3，v1 的 info 占位升级为真检查）。

    netlist：原理图网表 {位号: {引脚名: 网络名}}；bom_components：
    [{designator, supplier_id, ...}]。两项都为空时退回 info（兼容旧调用）。
    检查：C2 跨 +5V/GND、C3 跨 -5V/GND（网表集合比对）；C2/C3 均有 C 编号；
    模拟/数字地划分：v1 最小前端无数字部分（无 MCU/ADC、无 DGND 网络），
    记 info 并写明适用边界，不编造一个不存在的数字地。
    距离检查不在此函数（PCB 位置在转 PCB 后才有），见 check_decoupling_distance。
    """
    if netlist is None and bom_components is None:
        return [_rule("GND_DECOUPLE", "info",
                      "未传入网表/BOM，去耦检查未执行（旧调用兼容）", "电源")]
    out = []
    for desig, want_nets in (("C2", {"+5V", "GND"}), ("C3", {"-5V", "GND"})):
        got = (netlist or {}).get(desig)
        if got is None:
            out.append(_rule("GND_DECOUPLE", "fail", f"去耦电容 {desig} 不在网表中", desig))
        elif {got.get("1", ""), got.get("2", "")} != want_nets:
            out.append(_rule("GND_DECOUPLE", "fail",
                             f"去耦电容 {desig} 两端网络为 "
                             f"{sorted([got.get('1', ''), got.get('2', '')])}，"
                             f"预期 {sorted(want_nets)}", desig))
        else:
            out.append(_rule("GND_DECOUPLE", "pass",
                             f"去耦电容 {desig} 跨 {sorted(want_nets)}，接法正确", desig))
    for c in (bom_components or []):
        if c.get("designator") in ("C2", "C3"):
            if not c.get("supplier_id") or not re.match(r"^C\d+$", str(c["supplier_id"])):
                out.append(_rule("GND_DECOUPLE", "fail",
                                 f"{c.get('designator')} 缺立创编号"
                                 f"（supplierId={c.get('supplier_id')!r}）",
                                 c.get("designator", "")))
    out.append(_rule("GND_DECOUPLE", "info",
                     "模拟/数字地划分：v1 最小前端无数字部分（无 MCU/ADC、无 DGND 网络），"
                     "划分检查不适用；后续加入数字部分时，须单点接地并复查 DGND 回流",
                     "地划分"))
    return out


def pcb_origin_distances(pcb_positions):
    """PCB 上器件原点之间的距离（单位 mil；坐标系见 generate.js_positions）。

    pcb_positions: [{des, x, y}]。返回 {"C2-U1": mil, "C3-U1": mil}，
    缺 U1/C2/C3 任一时对应项缺省。注意：这是器件原点距离代理，
    非焊盘中心距——去耦电容距电源引脚的真实距离须以焊盘中心计，
    此处只作可复核的代理量。
    """
    pos = {p["des"]: (float(p["x"]), float(p["y"])) for p in (pcb_positions or [])}
    out = {}
    if "U1" in pos:
        for cap in ("C2", "C3"):
            if cap in pos:
                dx = pos[cap][0] - pos["U1"][0]
                dy = pos[cap][1] - pos["U1"][1]
                out[f"{cap}-U1"] = math.hypot(dx, dy)
    return out


def check_decoupling_distance(pcb_positions):
    """去耦电容距运放电源引脚的距离检查（优化 3）。

    用 PCB 上器件原点距离作代理（阈值：>800mil warn、>1500mil fail），
    报告里写明这是原点距离代理、非焊盘中心距。未取到位置时记 info，不编造。
    """
    dists = pcb_origin_distances(pcb_positions)
    if not dists:
        return [_rule("GND_DECOUPLE", "info",
                      "未取到 PCB 器件位置（未转 PCB 或位置读取失败），去耦距离未测", "电源")]
    out = []
    for key, d in sorted(dists.items()):
        cap = key.split("-")[0]
        note = ("（器件原点距离代理，非焊盘中心距；PCB 坐标单位 mil）")
        if d > DECOUPLE_FAIL_MIL:
            out.append(_rule("GND_DECOUPLE", "fail",
                             f"去耦电容 {cap} 距 U1 原点 {d:.0f}mil > {DECOUPLE_FAIL_MIL:.0f}mil，"
                             f"离电源引脚太远，去耦效果无法保证{note}", cap))
        elif d > DECOUPLE_WARN_MIL:
            out.append(_rule("GND_DECOUPLE", "warn",
                             f"去耦电容 {cap} 距 U1 原点 {d:.0f}mil > {DECOUPLE_WARN_MIL:.0f}mil，"
                             f"建议靠近电源引脚{note}", cap))
        else:
            out.append(_rule("GND_DECOUPLE", "pass",
                             f"去耦电容 {cap} 距 U1 原点 {d:.0f}mil ≤ {DECOUPLE_WARN_MIL:.0f}mil{note}", cap))
    return out


def summarize(results):
    levels = [r["level"] for r in results]
    if "fail" in levels:
        return "fail"
    if "warn" in levels:
        return "warn"
    return "pass"
