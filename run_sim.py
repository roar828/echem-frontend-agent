#!/usr/bin/env python3
"""只跑选型 + 仿真验证（优化 2），不启动嘉立创 EDA 客户端。

用法：
  python3 run_sim.py cases/case1-nano.json [--no-ngspice]
产物：runs/<案例名>-sim-<YYYYMMDD-HHMMSS>/report.json
  report.json 含 selection（公式选型）与 simulation（仿真验证）两节；
  verdict 只反映仿真 verdict（pass/warn/fail），不改动原案例验收结论。
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from echem_agent.selection import select_tia
from echem_agent import simulate

ROOT = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case", help="案例 JSON，如 cases/case1-nano.json")
    ap.add_argument("--no-ngspice", action="store_true", help="跳过 ngspice 交叉验证")
    args = ap.parse_args()
    case = json.loads(Path(args.case).read_text(encoding="utf-8"))
    spec = select_tia(case["full_scale_current_nA"] * 1e-9,
                      case.get("vout_full_scale_V", 1.0),
                      case.get("target_bandwidth_hz", 1000))
    sim = simulate.simulate_tia(spec, run_ngspice=not args.no_ngspice)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = ROOT / "runs" / f"{case['name']}-sim-{ts}"
    run_dir.mkdir(parents=True)
    report = {"case": case["name"], "started": datetime.now().isoformat(),
              "selection": spec, "simulation": sim,
              "verdict": sim["verdict"], "finished": datetime.now().isoformat()}
    (run_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    ac, nz = sim["ac"], sim["noise"]
    print(f"案例 {case['name']}：仿真 verdict={sim['verdict']}")
    print(f"  公式带宽 {sim['formula_bandwidth_hz']:.0f} Hz，"
          f"Python 仿真带宽 {ac['f_minus3db_hz']:.0f} Hz "
          f"（偏差 {sim['bandwidth_deviation_from_formula_pct']:+.1f}%）")
    if sim["ngspice"].get("available"):
        print(f"  ngspice 带宽 {sim['ngspice']['f_minus3db_hz']:.0f} Hz "
              f"（与 Python 偏差 {sim['ngspice']['deviation_from_python_pct']:+.2f}%）")
    else:
        print(f"  ngspice 未跑：{sim['ngspice'].get('reason')}")
    print(f"  输入折合噪声 {nz['input_referred_rms_a'] * 1e12:.2f} pA rms，"
          f"占满量程 {nz['pct_of_full_scale']:.4f}%")
    sens = sim["cin_sensitivity"]
    if sens:
        print(f"  Cin=100pF 敏感性：带宽 {sens['f_minus3db_hz']:.0f} Hz，"
              f"相位裕度 {sens['phase_margin_deg']:.1f} 度，"
              f"噪声占满量程 {sens['pct_of_full_scale']:.4f}%")
    for f in sim["findings"]:
        print(f"  [{f['level']}] {f['rule']}: {f['message']}")
    print(f"报告：{run_dir / 'report.json'}")
    return 0 if sim["verdict"] in ("pass", "warn") else 1


if __name__ == "__main__":
    raise SystemExit(main())
