"""纯 Python 单测：多运放自动挑型 / 多量程切换 / 去耦与地划分（优化 3），
不依赖 JLCEDA 客户端。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echem_agent import checks, simulate
from echem_agent.selection import (
    OPAMPS, RANGE_TABLE, select_opamp, select_tia,
)


def _nl():
    return {"U1": {"OUTA": "OUT", "-INA": "IN", "+INA": "GND", "V-": "-5V", "V+": "+5V",
                   "+INB": "", "-INB": "", "OUTB": ""},
            "R1": {"1": "IN", "2": "OUT"}, "C1": {"1": "IN", "2": "OUT"},
            "C2": {"1": "+5V", "2": "GND"}, "C3": {"1": "-5V", "2": "GND"}}


def _bom():
    return [{"designator": "U1", "supplier_id": "C87361", "device": "x", "footprint": "y"},
            {"designator": "R1", "supplier_id": "C141675", "device": "x", "footprint": "y"},
            {"designator": "C1", "supplier_id": "C91703", "device": "x", "footprint": "y"},
            {"designator": "C2", "supplier_id": "C1591", "device": "x", "footprint": "y"},
            {"designator": "C3", "supplier_id": "C1591", "device": "x", "footprint": "y"}]


# ---- 运放表与自动挑型 ----

def test_new_opamps_in_table():
    # 新增两款均在 OFFLINE 库内按 C 编号精确校验存在（2026-12-16 实测），
    # 且均为双路 SOIC-8、最高供电 ≥ ±5V（10V）设计
    assert OPAMPS["TL072"]["supplier_id"] == "C6962"
    assert OPAMPS["LF353"]["supplier_id"] == "C7918"
    assert OPAMPS["TL072"]["name"] == "TL072IDR"
    assert OPAMPS["LF353"]["name"] == "LF353DR"
    for name, oa in OPAMPS.items():
        assert oa["max_supply_total_v"] >= 10.0, name


def test_select_tia_default_still_opa2134():
    # 向后兼容：select_tia() 默认仍为 OPA2134
    s = select_tia(100e-9, 1.0, 1000)
    assert s["opamp"] == "OPA2134" and s["opamp_supplier_id"] == "C87361"


def test_select_tia_tl072():
    # TL072 选型本身可用（纯计算）；但其库符号为分体子件，v1 生成链路不放置
    s = select_tia(10e-6, 1.0, 10000, opamp="TL072")
    assert abs(s["rf_ohm"] - 100e3) < 1, s
    assert s["cf_label"] == "150pF", s
    assert s["bandwidth_hz"] >= 10000, s
    assert s["bias_offset_pct_of_fs"] < 1.0, s
    assert s["opamp_supplier_id"] == "C6962", s
    assert s["opamp_placeable_in_v1"] is False, s


def test_select_tia_lf353():
    # 案例 4 的选型：10uA + LF353（单体 8 引脚符号，v1 可放置）
    s = select_tia(10e-6, 1.0, 10000, opamp="LF353")
    assert abs(s["rf_ohm"] - 100e3) < 1, s
    assert s["cf_label"] == "150pF", s
    assert s["bandwidth_hz"] >= 10000, s
    assert s["bias_offset_pct_of_fs"] < 1.0, s
    assert s["opamp_supplier_id"] == "C7918", s
    assert s["opamp_placeable_in_v1"] is True, s
    assert s["opamp_pin_names"]["OUTA"] == "1OUT", s
    assert s["opamp_pin_names"]["+INA"] == "1IN+", s


def test_auto_pick_nano_picks_lowest_bias():
    # nA 档：偏置失调是硬门限，挑偏置最小的 OPA2134（Ib 5pA）
    p = select_opamp(100e-9, 1000)
    assert p["opamp"] == "OPA2134", p
    assert p["bias_offset_pct_of_fs"] < 0.01, p
    # 挑中的偏置失调须是候选里最小的
    assert p["bias_offset_pct_of_fs"] == min(
        c["bias_offset_pct_of_fs"] for c in p["candidates"] if c["eligible"]), p


def test_auto_pick_milli_picks_highest_gbp_among_low_bias():
    # mA 档：偏置都可忽略，挑中的 OPA2134 同时是 GBP 最高者（8MHz）
    p = select_opamp(1e-3, 10000)
    assert p["opamp"] == "OPA2134", p
    assert p["gbp_mhz"] == max(oa["gbp_mhz"] for oa in OPAMPS.values()), p


def test_auto_pick_exclude_opa2134_picks_lf353():
    # OPA2134 缺货时：LF353（50pA）优于 TL072（65pA，且分体符号不可放置）
    p = select_opamp(100e-9, 1000, exclude={"OPA2134"})
    assert p["opamp"] == "LF353", p


def test_auto_pick_placeable_only_excludes_tl072():
    # 默认只考虑可放置运放：TL072 在候选里须标为不通过（分体符号原因）
    p = select_opamp(100e-9, 1000)
    tl072 = [c for c in p["candidates"] if c["opamp"] == "TL072"][0]
    assert tl072["eligible"] is False and "分体" in tl072["reason"], tl072
    # placeable_only=False 时 TL072 回到候选（仅供选型参考，不放置）
    p2 = select_opamp(100e-9, 1000, placeable_only=False)
    tl072b = [c for c in p2["candidates"] if c["opamp"] == "TL072"][0]
    assert tl072b["eligible"] is True, tl072b


def test_auto_pick_no_candidate_raises_bandwidth():
    # 目标带宽 1MHz：GBP 须 ≥100MHz，三款运放全不满足，必须报错、不静默回落
    try:
        select_opamp(100e-9, 1e6)
    except ValueError as e:
        assert "OPA2134" in str(e) and "GBP" in str(e), e
    else:
        raise AssertionError("应 raise ValueError")


def test_auto_pick_no_candidate_raises_bias():
    # 满量程 10pA：即使偏置最小的 OPA2134 失调也占 50%，无一可用，必须报错
    try:
        select_opamp(10e-12, 1000)
    except ValueError as e:
        assert "偏置" in str(e), e
    else:
        raise AssertionError("应 raise ValueError")


# ---- 多量程切换 ----

def test_range_table_has_three_ranges():
    assert [r["range_id"] for r in RANGE_TABLE] == ["100nA", "10uA", "1mA"]


def test_evaluate_ranges_all_pass_with_adg719():
    ev = simulate.evaluate_ranges(switch_model="ADG719")
    assert ev["verdict"] == "pass", ev
    assert len(ev["ranges"]) == 3
    for r in ev["ranges"]:
        assert r["verdict"] == "pass", r
        assert r["sim_bandwidth_hz"] >= r["target_bandwidth_hz"], r
        assert r["sim_noise_pct_of_full_scale"] < 1.0, r
        assert r["switch"]["ron_error_pct_of_rf"] < 1.0, r
        assert r["switch"]["ileak_pct_of_full_scale"] < 1.0, r


def test_nano_range_leakage_most_sensitive():
    # nA 档漏电流占比最大（0.03%），比 10uA/1mA 档高两个量级以上
    ev = simulate.evaluate_ranges(switch_model="ADG719")
    by_id = {r["range_id"]: r for r in ev["ranges"]}
    assert by_id["100nA"]["switch"]["ileak_pct_of_full_scale"] > \
        100 * by_id["10uA"]["switch"]["ileak_pct_of_full_scale"]
    assert by_id["100nA"]["switch"]["ileak_pct_of_full_scale"] < 1.0


def test_ts5a23159_fails_nano_range():
    # 对照模型 TS5A23159：关断漏电流典型值 2nA，三只开关合计 4.2nA，
    # 占 100nA 满量程 4.2% >1%，该档必须判 fail；其余两档仍通过
    ev = simulate.evaluate_ranges(switch_model="TS5A23159")
    assert ev["verdict"] == "fail", ev
    by_id = {r["range_id"]: r for r in ev["ranges"]}
    assert by_id["100nA"]["verdict"] == "fail", by_id["100nA"]
    assert abs(by_id["100nA"]["switch"]["ileak_pct_of_full_scale"] - 4.2) < 0.01
    assert by_id["10uA"]["verdict"] == "pass"
    assert by_id["1mA"]["verdict"] == "pass"
    findings = checks.check_range_switch(ev)
    fails = [f for f in findings if f["level"] == "fail"]
    assert len(fails) == 1 and fails[0]["location"] == "100nA", fails
    assert "继电器" in fails[0]["message"] or "跳线" in fails[0]["message"], fails


def test_check_range_switch_pass_summary():
    ev = simulate.evaluate_ranges(switch_model="ADG719")
    findings = checks.check_range_switch(ev)
    assert len(findings) == 3
    assert checks.summarize(findings) == "pass"
    assert all(f["rule"] == "RANGE_SWITCH" for f in findings)


def test_check_range_switch_empty_is_info():
    findings = checks.check_range_switch({"ranges": []})
    assert findings[0]["level"] == "info"


# ---- 去耦与地划分 ----

def test_ground_decoupling_ok():
    rs = checks.check_ground_decoupling(_nl(), _bom())
    assert checks.summarize(rs) == "pass", rs
    assert any(r["rule"] == "GND_DECOUPLE" and r["level"] == "pass"
               and "C2" in r["message"] for r in rs)
    # 模拟/数字地划分：v1 无数字部分，记 info 并写明边界
    assert any(r["level"] == "info" and "无数字部分" in r["message"] for r in rs)


def test_ground_decoupling_missing_cap_fails():
    nl = _nl()
    del nl["C3"]
    rs = checks.check_ground_decoupling(nl, _bom())
    assert checks.summarize(rs) == "fail", rs


def test_ground_decoupling_missing_supplier_id_fails():
    bom = _bom()
    bom[3]["supplier_id"] = None
    rs = checks.check_ground_decoupling(_nl(), bom)
    assert checks.summarize(rs) == "fail", rs


def test_decoupling_distance_thresholds():
    base = [{"des": "U1", "x": 240, "y": -321}]
    # 60mil：pass
    pos = base + [{"des": "C2", "x": 300, "y": -321},
                  {"des": "C3", "x": 240, "y": -261}]
    rs = checks.check_decoupling_distance(pos)
    assert checks.summarize(rs) == "pass", rs
    # 1000mil：warn（>800）
    pos = base + [{"des": "C2", "x": 1240, "y": -321}]
    rs = checks.check_decoupling_distance(pos)
    assert any(r["level"] == "warn" for r in rs), rs
    # 2000mil：fail（>1500）
    pos = base + [{"des": "C2", "x": 2240, "y": -321}]
    rs = checks.check_decoupling_distance(pos)
    assert checks.summarize(rs) == "fail", rs
    # 距离判定须写明是原点距离代理、非焊盘中心距
    assert any("原点距离代理" in r["message"] for r in rs)


def test_decoupling_distance_no_positions_is_info():
    rs = checks.check_decoupling_distance([])
    assert rs[0]["level"] == "info"


# ---- 引脚名映射（LF353 库引脚名与 OPA2134 不同） ----

def test_netlist_lf353_pin_names():
    # LF353 网表用库引脚名（1OUT/1IN-/1IN+/VCC-...），经映射后应通过
    pin_names = OPAMPS["LF353"]["pin_names"]
    nl = {"U1": {"1OUT": "OUT", "1IN-": "IN", "1IN+": "GND", "VCC-": "-5V",
                 "2IN+": "", "2IN-": "", "2OUT": "", "VCC+": "+5V"},
          "R1": {"1": "IN", "2": "OUT"}, "C1": {"1": "IN", "2": "OUT"},
          "C2": {"1": "+5V", "2": "GND"}, "C3": {"1": "-5V", "2": "GND"}}
    assert checks.summarize(checks.check_netlist(nl, pin_names)) == "pass"
    assert checks.summarize(
        checks.check_ref_input(nl, 0.001, pin_names)) == "pass"
    # 同一网表若不用映射比对（当作 OPA2134 引脚名），必须 fail，不能蒙混过关
    assert checks.summarize(checks.check_netlist(nl)) == "fail"
