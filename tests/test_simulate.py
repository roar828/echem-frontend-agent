"""纯 Python 单测：TIA 仿真验证（优化 2），不依赖 JLCEDA 客户端。

ngspice 交叉验证测试在本机有 ngspice 时跑，无则跳过（不算失败）。
"""
import math
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echem_agent.selection import select_tia
from echem_agent import simulate


def test_case1_sim_bandwidth_matches_formula():
    s = select_tia(100e-9, 1.0, 1000)
    sim = simulate.simulate_tia(s, run_ngspice=False)
    assert abs(sim["bandwidth_deviation_from_formula_pct"]) < 20, sim
    assert sim["ac"]["f_minus3db_hz"] >= 1000, sim


def test_case3_sim_bandwidth_matches_formula():
    s = select_tia(1e-3, 1.0, 10000)
    sim = simulate.simulate_tia(s, run_ngspice=False)
    assert abs(sim["bandwidth_deviation_from_formula_pct"]) < 20, sim
    assert sim["ac"]["f_minus3db_hz"] >= 10000, sim


def test_case1_noise_well_below_full_scale():
    s = select_tia(100e-9, 1.0, 1000)
    sim = simulate.simulate_tia(s, run_ngspice=False)
    assert sim["noise"]["pct_of_full_scale"] < 0.3, sim["noise"]
    # nA 级 Rf=10M 时热噪声应是主导项
    assert sim["noise"]["rf_thermal_rms_v"] > sim["noise"]["opamp_en_rms_v"], sim["noise"]
    assert sim["verdict"] == "pass", sim["findings"]


def test_case3_noise_well_below_full_scale():
    s = select_tia(1e-3, 1.0, 10000)
    sim = simulate.simulate_tia(s, run_ngspice=False)
    assert sim["noise"]["pct_of_full_scale"] < 0.3, sim["noise"]
    assert sim["verdict"] == "pass", sim["findings"]


def test_ngspice_crosscheck_agrees_with_python():
    if not shutil.which("ngspice"):
        return  # 本机无 ngspice 时跳过，不算失败
    s = select_tia(100e-9, 1.0, 1000)
    sim = simulate.simulate_tia(s, run_ngspice=True)
    sp = sim["ngspice"]
    assert sp["available"], sp
    assert abs(sp["deviation_from_python_pct"]) < 5, sp
    assert abs(sp["deviation_from_formula_pct"]) < 20, sp


def test_cin_sensitivity_reports_phase_margin():
    s = select_tia(100e-9, 1.0, 1000)
    sim = simulate.simulate_tia(s, run_ngspice=False)
    sens = sim["cin_sensitivity"]
    assert sens is not None and sens["phase_margin_deg"] is not None
    assert sens["phase_margin_deg"] > 45, sens  # Cf 远大于稳定所需，裕度应充足
    # 输入电容只会让噪声更高；带宽变化应在数值误差（2%）内
    assert abs(sens["f_minus3db_hz"] - sim["ac"]["f_minus3db_hz"]) \
        / sim["ac"]["f_minus3db_hz"] < 0.02, sens
    assert sens["pct_of_full_scale"] >= sim["noise"]["pct_of_full_scale"], sens


def test_noise_threshold_flags_bad_design():
    # 人为放大的电压噪声密度应触发 fail 并给出换运放建议
    s = select_tia(100e-9, 1.0, 1000)
    s = dict(s, opamp_en_nV_per_sqrtHz_typ=200000.0)  # 200 uV/sqrtHz，远超实际
    sim = simulate.simulate_tia(s, run_ngspice=False)
    assert sim["verdict"] == "fail", sim["findings"]
    fails = [f for f in sim["findings"] if f["rule"] == "SIM_NOISE"]
    assert fails and fails[0]["level"] == "fail" and "suggestion" in fails[0], fails


def test_bandwidth_deviation_warns():
    # 人为压低 GBP，让运放本身限制带宽，仿真应与公式偏差 >20% 并报 warning
    s = select_tia(1e-3, 1.0, 10000)
    s = dict(s, opamp_gbp_mhz=0.005)  # 5 kHz GBP，低于 10.6 kHz 目标带宽，闭环被运放卡住
    sim = simulate.simulate_tia(s, run_ngspice=False)
    assert abs(sim["bandwidth_deviation_from_formula_pct"]) > 20, sim
    warns = [f for f in sim["findings"] if f["rule"] == "SIM_BANDWIDTH"]
    assert warns and warns[0]["level"] == "warn", warns
