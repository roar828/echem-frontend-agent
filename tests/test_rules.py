"""纯 Python 单测：选型与体检规则，不依赖 JLCEDA 客户端。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echem_agent import checks
from echem_agent.selection import select_tia


def test_case1_selection():
    s = select_tia(100e-9, 1.0, 1000)
    assert abs(s["rf_ohm"] - 10e6) < 1, s
    assert s["cf_label"] == "15pF", s
    assert s["bandwidth_hz"] >= 1000, s
    assert s["bias_offset_pct_of_fs"] < 1.0, s


def test_case3_selection():
    s = select_tia(1e-3, 1.0, 10000)
    assert abs(s["rf_ohm"] - 1e3) < 1, s
    assert s["cf_label"] == "15nF", s
    assert s["bandwidth_hz"] >= 10000, s


def test_netlist_ok():
    nl = {"U1": {"OUTA": "OUT", "-INA": "IN", "+INA": "GND", "V-": "-5V", "V+": "+5V",
                 "+INB": "", "-INB": "", "OUTB": ""},
          "R1": {"1": "IN", "2": "OUT"}, "C1": {"1": "IN", "2": "OUT"},
          "C2": {"1": "+5V", "2": "GND"}, "C3": {"1": "-5V", "2": "GND"}}
    assert checks.summarize(checks.check_netlist(nl)) == "pass"


def test_netlist_swapped_c1_pins():
    # 无极性电容不同厂商符号引脚 1/2 方向相反：引脚互换仍应通过（案例 3 实测）
    nl = {"U1": {"OUTA": "OUT", "-INA": "IN", "+INA": "GND", "V-": "-5V", "V+": "+5V",
                 "+INB": "", "-INB": "", "OUTB": ""},
          "R1": {"1": "IN", "2": "OUT"}, "C1": {"1": "OUT", "2": "IN"},
          "C2": {"1": "GND", "2": "+5V"}, "C3": {"1": "GND", "2": "-5V"}}
    assert checks.summarize(checks.check_netlist(nl)) == "pass"


def test_netlist_missing_c1():
    nl = {"U1": {"OUTA": "OUT", "-INA": "IN", "+INA": "GND", "V-": "-5V", "V+": "+5V",
                 "+INB": "", "-INB": "", "OUTB": ""},
          "R1": {"1": "IN", "2": "OUT"},
          "C2": {"1": "+5V", "2": "GND"}, "C3": {"1": "-5V", "2": "GND"}}
    assert checks.summarize(checks.check_netlist(nl)) == "fail"


def test_netlist_bad_reference():
    nl = {"U1": {"OUTA": "OUT", "-INA": "IN", "+INA": "", "V-": "-5V", "V+": "+5V",
                 "+INB": "", "-INB": "", "OUTB": ""},
          "R1": {"1": "IN", "2": "OUT"}, "C1": {"1": "IN", "2": "OUT"},
          "C2": {"1": "+5V", "2": "GND"}, "C3": {"1": "-5V", "2": "GND"}}
    assert checks.summarize(checks.check_ref_input(nl, 0.01)) == "fail"


def test_bom_missing_supplier():
    comps = [{"designator": "U1", "supplier_id": "C87361", "device": "x", "footprint": "y"},
             {"designator": "R1", "supplier_id": None, "device": "x", "footprint": "y"}]
    assert checks.summarize(checks.check_bom(comps)) == "fail"


def test_sch_drc_showdandling_downgraded():
    v = [{"type": "warn", "rule": "SHOWDANDLING", "primitives": []}]
    rs = checks.check_sch_drc(v)
    assert all(r["level"] in ("info", "pass") for r in rs), rs


def test_rf_cf_missing_cap():
    assert checks.summarize(checks.check_rf_cf(10e6, None, 1000)) == "fail"
