"""TIA 仿真验证：AC 频率响应 + 噪声初估（优化 2）。

回答的根本问题：这块前端在真实信号下，输出是否跟得上、噪声是否淹没信号。
只做能证伪设计的东西：仿真带宽与公式带宽比对、噪声折合到满量程的占比、
输入电容引起的相位裕度变化。

两条仿真路径（都不新增依赖）：
  1. 纯 Python（标准库 cmath/math）：单极点运放模型 + 节点方程求闭环跨阻，
     数值积分求输出噪声。任何机器都能跑，是主路径。
  2. ngspice 42（本机 /usr/bin/ngspice 已装，实测可用）：同一单极点运放宏模型
     的 SPICE 网表做 .ac 扫描，交叉验证 -3dB 点。ngspice 不可用时自动退到
     纯 Python，并在报告里写明，不编造。

模型（边界见 simulate_tia() 返回的 boundaries）：
  - 运放：单极点模型 A(s) = A0 / (1 + s/w0)，A0 取自开环增益典型值
    （OPA2134：120 dB），w0 由增益带宽积 GBP 定（GBP/A0）。
    只在 f >> 极点频率（8 Hz）时等效为积分器，低频段用完整单极点式。
  - TIA 闭环跨阻（含输入端对地电容 Cin，即传感器 + 线缆 + 运放输入电容）：
    Zcl(s) = -Zf / (1 + (1 + jw*Cin*Zf)/A(s))，Zf = Rf || (1/jwCf)。
  - 噪声：白噪声模型，输出噪声功率谱密度用闭环传递（非开环近似）：
      Rf 热噪声与运放电流噪声经闭环跨阻 Zcl 到输出：
        Svo = |Zcl|^2 * (4kT/Rf + in^2)；
      运放电压噪声经差分输入到输出的闭环增益 Acl=A/(1+A*beta)，
      beta=Zin/(Zin+Zf)，Zin=1/(jwCin)：
        Svo += |Acl|^2 * en^2。
      在测量带 [0.1 Hz, 10*f-3dB] 内数值积分（对数网格梯形法）——
      读出链默认在信号带外低通，带外宽带噪声不计入；1/f 噪声未建模
      （数据手册只给 20 Hz-20 kHz 总值 1.2 uVrms，无转角频率），
      低频段噪声会被低估，见 boundaries。
  - 未含：寄生参数（走线电感、焊盘电容、Cf 容差）、电源噪声、EMI、
    运放压摆率/输出摆幅限制、温度漂移。未实际打板，仿真通过 != 实测通过。

阈值（可在 simulate_tia() 参数里改）：
  - 带宽偏差 |仿真 - 公式| / 公式 > 20% -> warning
  - 噪声占满量程 > 1% -> fail；> 0.3% -> warning
  - 相位裕度（仅 Cin > 0 时有意义）< 45 度 -> warning；< 30 度 -> fail
"""
import cmath
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

KB = 1.380649e-23  # 玻尔兹曼常数 J/K

BW_DEV_WARN_PCT = 20.0
NOISE_WARN_PCT_FS = 0.3
NOISE_FAIL_PCT_FS = 1.0
PM_WARN_DEG = 45.0
PM_FAIL_DEG = 30.0

BOUNDARIES = [
    "理想模型：运放为单极点模型，未含压摆率、输出摆幅、失调电压温漂、电源抑制",
    "未含寄生参数：走线/焊盘电容电感、Cf/Rf 容差与温度系数、连接器与线缆",
    "噪声为白噪声模型：未含 1/f 噪声（数据手册无转角频率），低频段噪声会被低估",
    "输入电容 Cin 为假设值（基线 0，敏感性分析 100 pF），未实测传感器 + 线缆电容",
    "未实际打板：仿真通过不等于实测通过，打板后须以实测电流阶跃与噪声谱复核",
]


def _logspace(f_start: float, f_stop: float, pts_per_decade: int):
    n_dec = math.log10(f_stop / f_start)
    n = max(2, int(n_dec * pts_per_decade) + 1)
    return [f_start * (10 ** (i / pts_per_decade)) for i in range(n)]


def _opamp_gain(f: float, a0: float, gbp_hz: float) -> complex:
    """单极点开环增益 A(f)：A0=10^(120/20)，极点 fp=GBP/A0。"""
    fp = gbp_hz / a0
    return a0 / (1 + 1j * f / fp)


def _zf(f: float, rf: float, cf: float) -> complex:
    """反馈阻抗 Rf || (1/jwCf)。"""
    return rf / (1 + 1j * 2 * math.pi * f * rf * cf)


def closed_loop_z(f: float, rf: float, cf: float, a0: float, gbp_hz: float,
                  cin_farad: float = 0.0) -> complex:
    """闭环跨阻 Vout/Iin（含有限开环增益与输入电容 Cin）。"""
    zf = _zf(f, rf, cf)
    a = _opamp_gain(f, a0, gbp_hz)
    w = 2 * math.pi * f
    return -zf / (1 + (1 + 1j * w * cin_farad * zf) / a)


def ac_sweep(rf: float, cf: float, a0: float, gbp_hz: float,
             cin_farad: float = 0.0):
    """扫频求 -3dB 点与相位裕度。返回 (f3db, dc_gain, phase_at_f3db_deg, pm_deg)。

    相位裕度：环路增益 L=A*beta，beta=Zin/(Zin+Zf)，Zin=1/(jwCin)；
    找 |L|=1 的交越频率 fc，PM=180+angle(L(fc))。Cin=0 时 beta=1，
    PM 趋近 90 度（平凡值，报告里会注明）。
    """
    freqs = _logspace(1.0, 10e6, 60)
    mags = [abs(closed_loop_z(f, rf, cf, a0, gbp_hz, cin_farad)) for f in freqs]
    dc = mags[0]
    target = dc / math.sqrt(2)
    f3db = None
    for i in range(1, len(freqs)):
        if mags[i] <= target:
            f1, f2, m1, m2 = freqs[i - 1], freqs[i], mags[i - 1], mags[i]
            # 在 log(f)-mag 平面内插
            t = (target - m1) / (m2 - m1) if m2 != m1 else 0.0
            f3db = 10 ** (math.log10(f1) + t * (math.log10(f2) - math.log10(f1)))
            break
    if f3db is None:
        f3db = freqs[-1]
    z3 = closed_loop_z(f3db, rf, cf, a0, gbp_hz, cin_farad)
    phase_at_f3db = math.degrees(cmath.phase(z3))
    # 相位裕度
    pm = None
    for i in range(1, len(freqs)):
        f = freqs[i]
        a = _opamp_gain(f, a0, gbp_hz)
        if cin_farad > 0:
            zin = 1 / (1j * 2 * math.pi * f * cin_farad)
            beta = zin / (zin + _zf(f, rf, cf))
        else:
            beta = complex(1.0, 0.0)
        loop = a * beta
        if abs(loop) <= 1.0:
            pm = 180.0 + math.degrees(cmath.phase(loop))
            break
    return {"f_minus3db_hz": f3db, "dc_gain_ohm": dc,
            "phase_at_f3db_deg": phase_at_f3db, "phase_margin_deg": pm}


def _beta(f: float, rf: float, cf: float, cin_farad: float = 0.0) -> complex:
    """反馈系数 beta=Zin/(Zin+Zf)，Zin=1/(jwCin)；Cin=0 时为 1。"""
    if cin_farad <= 0:
        return complex(1.0, 0.0)
    zin = 1 / (1j * 2 * math.pi * f * cin_farad)
    return zin / (zin + _zf(f, rf, cf))


def _acl(f: float, rf: float, cf: float, a0: float, gbp_hz: float,
         cin_farad: float = 0.0) -> complex:
    """差分输入到输出的闭环增益 A/(1+A*beta)。"""
    a = _opamp_gain(f, a0, gbp_hz)
    return a / (1 + a * _beta(f, rf, cf, cin_farad))


def noise_estimate(rf: float, cf: float, a0: float, gbp_hz: float,
                   en_v_per_sqrt_hz: float, in_a_per_sqrt_hz: float,
                   cin_farad: float = 0.0, temp_k: float = 300.15,
                   f_low_hz: float = 0.1, f_high_hz: float = None):
    """输出噪声数值积分（闭环传递）。返回各源贡献与总量（Vrms）及积分带宽。"""
    if f_high_hz is None:
        f_high_hz = 10e6
    freqs = _logspace(f_low_hz, f_high_hz, 80)
    # 各源输出噪声 PSD (V^2/Hz)，逐点算后梯形积分
    psd_rf, psd_en, psd_in = [], [], []
    for f in freqs:
        zcl = closed_loop_z(f, rf, cf, a0, gbp_hz, cin_farad)
        acl = _acl(f, rf, cf, a0, gbp_hz, cin_farad)
        psd_rf.append(abs(zcl) ** 2 * (4 * KB * temp_k / rf))
        psd_en.append(abs(acl) ** 2 * en_v_per_sqrt_hz ** 2)
        psd_in.append(abs(zcl) ** 2 * in_a_per_sqrt_hz ** 2)
    def _integrate(psd):
        total = 0.0
        for i in range(1, len(freqs)):
            total += 0.5 * (psd[i] + psd[i - 1]) * (freqs[i] - freqs[i - 1])
        return math.sqrt(max(total, 0.0))
    v_rf, v_en, v_in = _integrate(psd_rf), _integrate(psd_en), _integrate(psd_in)
    total = math.sqrt(v_rf ** 2 + v_en ** 2 + v_in ** 2)
    return {"total_output_rms_v": total,
            "rf_thermal_rms_v": v_rf, "opamp_en_rms_v": v_en,
            "opamp_in_rms_v": v_in,
            "integration_band_hz": [f_low_hz, f_high_hz],
            "temp_k": temp_k}


def _ngspice_netlist(rf: float, cf: float, a0: float, gbp_hz: float,
                     cin_farad: float, out_path: Path) -> str:
    fp = gbp_hz / a0  # 极点频率 Hz
    # 宏模型极点：R=1k，C=1/(2*pi*fp*R)
    c_pole = 1.0 / (2 * math.pi * fp * 1e3)
    cin_line = f"Cin in 0 {cin_farad:.6g}\n" if cin_farad > 0 else ""
    return f"""* TIA AC cross-check: Rf={rf:.6g} Cf={cf:.6g} A0={a0:.6g} GBP={gbp_hz:.6g} Cin={cin_farad:.6g}
I1 0 in AC 1
Rf in out {rf:.6g}
Cf in out {cf:.6g}
{cin_line}X1 in 0 out opamp1
.subckt opamp1 inn inp out
E1 mid 0 inn inp {a0:.6g}
R1 mid pole 1k
C1 pole 0 {c_pole:.6g}
E2 out 0 pole 0 1
.ends opamp1
.control
ac dec 100 1 10MEG
wrdata {out_path} db(v(out)) ph(v(out))
.endc
.end
"""


def _f3db_from_db(freqs, dbs):
    dc = dbs[0]
    target = dc - 10 * math.log10(2)  # -3.0103 dB
    for i in range(1, len(freqs)):
        if dbs[i] <= target:
            f1, f2, d1, d2 = freqs[i - 1], freqs[i], dbs[i - 1], dbs[i]
            t = (target - d1) / (d2 - d1) if d2 != d1 else 0.0
            return 10 ** (math.log10(f1) + t * (math.log10(f2) - math.log10(f1)))
    return freqs[-1]


def ngspice_ac(rf: float, cf: float, a0: float, gbp_hz: float,
               cin_farad: float = 0.0, timeout_s: int = 60):
    """ngspice .ac 交叉验证 -3dB 点。ngspice 不可用时返回 available=False。"""
    exe = shutil.which("ngspice")
    if not exe:
        return {"available": False, "reason": "本机未装 ngspice"}
    try:
        with tempfile.TemporaryDirectory(prefix="tia-spice-") as td:
            td = Path(td)
            data_path = td / "ac.txt"
            netlist = _ngspice_netlist(rf, cf, a0, gbp_hz, cin_farad, data_path)
            cir = td / "tia.cir"
            cir.write_text(netlist, encoding="utf-8")
            r = subprocess.run([exe, "-b", str(cir)], capture_output=True,
                               text=True, timeout=timeout_s)
            if not data_path.exists():
                return {"available": False,
                        "reason": f"ngspice 未生成输出数据：{r.stderr.strip()[-300:]}"}
            freqs, dbs = [], []
            for line in data_path.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        freqs.append(float(parts[0]))
                        dbs.append(float(parts[1]))
                    except ValueError:
                        continue
            if len(freqs) < 10:
                return {"available": False, "reason": "ngspice 输出数据点不足"}
            return {"available": True, "f_minus3db_hz": _f3db_from_db(freqs, dbs),
                    "dc_gain_db": dbs[0], "n_points": len(freqs),
                    "tool": "ngspice (batch .ac)"}
    except subprocess.TimeoutExpired:
        return {"available": False, "reason": f"ngspice 超时 {timeout_s}s"}
    except Exception as e:  # noqa: BLE001 - 仿真失败不阻塞主流程，写明原因
        return {"available": False, "reason": f"{type(e).__name__}: {e}"}


def simulate_tia(selection: dict, cin_farad: float = 0.0,
                 cin_sensitivity_farad: float = 100e-12,
                 temp_c: float = 27.0, run_ngspice: bool = True) -> dict:
    """对一次选型结果做仿真验证。输入为 select_tia() 的返回字典。

    返回 report.json 的 simulation 一节。verdict 只由基线（Cin=cin_farad）
    的判定决定；敏感性分析（Cin=100pF）只给 findings，不改变 verdict。
    """
    rf = float(selection["rf_ohm"])
    cf = float(selection["cf_farad"])
    vfs = float(selection["vout_full_scale_v"])
    ifs = vfs / rf  # 满量程电流（由 Rf 与满量程输出电压反推）
    from echem_agent.selection import OPAMPS
    oa = OPAMPS[selection["opamp"]]
    gbp = float(selection.get("opamp_gbp_mhz", oa["gbp_mhz"])) * 1e6
    a0 = 10 ** (float(selection.get(
        "opamp_open_loop_gain_db_typ", 120.0)) / 20.0)
    en = float(selection.get("opamp_en_nV_per_sqrtHz_typ", 8.0)) * 1e-9
    inoise = float(selection.get("opamp_in_fA_per_sqrtHz_typ", 3.0)) * 1e-15
    formula_bw = float(selection["bandwidth_hz"])
    temp_k = temp_c + 273.15

    ac = ac_sweep(rf, cf, a0, gbp, cin_farad)
    f_high = min(10 * ac["f_minus3db_hz"], 10e6)
    nz = noise_estimate(rf, cf, a0, gbp, en, inoise, cin_farad, temp_k,
                        f_high_hz=f_high)
    input_noise_a = nz["total_output_rms_v"] / rf
    pct_fs = 100.0 * input_noise_a / ifs
    dev_pct = 100.0 * (ac["f_minus3db_hz"] - formula_bw) / formula_bw

    spice = ngspice_ac(rf, cf, a0, gbp, cin_farad) if run_ngspice else \
        {"available": False, "reason": "未请求 ngspice 交叉验证"}
    spice_dev_pct = None
    if spice.get("available"):
        spice_dev_pct = 100.0 * (spice["f_minus3db_hz"] - formula_bw) / formula_bw
        spice["deviation_from_formula_pct"] = spice_dev_pct
        spice["deviation_from_python_pct"] = \
            100.0 * (spice["f_minus3db_hz"] - ac["f_minus3db_hz"]) / ac["f_minus3db_hz"]

    # 敏感性分析：输入电容 100 pF（传感器 + 线缆 + 运放输入电容的典型量级）
    sens = None
    if cin_sensitivity_farad and cin_sensitivity_farad != cin_farad:
        s_ac = ac_sweep(rf, cf, a0, gbp, cin_sensitivity_farad)
        s_nz = noise_estimate(rf, cf, a0, gbp, en, inoise, cin_sensitivity_farad,
                              temp_k, f_high_hz=min(10 * s_ac["f_minus3db_hz"], 10e6))
        s_pct = 100.0 * (s_nz["total_output_rms_v"] / rf) / ifs
        sens = {"cin_farad": cin_sensitivity_farad,
                "f_minus3db_hz": s_ac["f_minus3db_hz"],
                "phase_margin_deg": s_ac["phase_margin_deg"],
                "total_output_rms_v": s_nz["total_output_rms_v"],
                "input_referred_rms_a": s_nz["total_output_rms_v"] / rf,
                "pct_of_full_scale": s_pct}

    findings = []
    if abs(dev_pct) > BW_DEV_WARN_PCT:
        findings.append({"level": "warn", "rule": "SIM_BANDWIDTH",
                         "message": f"仿真带宽 {ac['f_minus3db_hz']:.0f} Hz 与公式带宽 "
                                    f"{formula_bw:.0f} Hz 偏差 {dev_pct:+.1f}%，超过 ±{BW_DEV_WARN_PCT:.0f}%",
                         "suggestion": "检查 Cf 是否取到 E12 标称上限、运放 GBP 是否限制了闭环带宽；"
                                       "若因 GBP 不足，换更高 GBP 运放或降低目标带宽"})
    else:
        findings.append({"level": "pass", "rule": "SIM_BANDWIDTH",
                         "message": f"仿真带宽 {ac['f_minus3db_hz']:.0f} Hz 与公式带宽 "
                                    f"{formula_bw:.0f} Hz 偏差 {dev_pct:+.1f}%，在 ±{BW_DEV_WARN_PCT:.0f}% 内"})
    if spice.get("available"):
        if abs(spice_dev_pct) > BW_DEV_WARN_PCT:
            findings.append({"level": "warn", "rule": "SIM_NGSPICE_XCHECK",
                             "message": f"ngspice 带宽 {spice['f_minus3db_hz']:.0f} Hz 与公式带宽 "
                                        f"偏差 {spice_dev_pct:+.1f}%，超过 ±{BW_DEV_WARN_PCT:.0f}%",
                             "suggestion": "Python 与 ngspice 用同一单极点模型仍不一致时，"
                                           "优先排查网表参数（Rf/Cf 单位）与扫频范围"})
        else:
            findings.append({"level": "pass", "rule": "SIM_NGSPICE_XCHECK",
                             "message": f"ngspice 带宽 {spice['f_minus3db_hz']:.0f} Hz，"
                                        f"与 Python 仿真偏差 {spice['deviation_from_python_pct']:+.2f}%，"
                                        f"与公式偏差 {spice_dev_pct:+.1f}%"})
    else:
        findings.append({"level": "info", "rule": "SIM_NGSPICE_XCHECK",
                         "message": f"ngspice 交叉验证未跑：{spice.get('reason')}，"
                                    "只认 Python 仿真结果"})
    if pct_fs > NOISE_FAIL_PCT_FS:
        findings.append({"level": "fail", "rule": "SIM_NOISE",
                         "message": f"输入折合噪声 {input_noise_a * 1e12:.1f} pA rms "
                                    f"占满量程 {pct_fs:.3f}%，超过 {NOISE_FAIL_PCT_FS}%",
                         "suggestion": "噪声已淹没信号：换更低 en/in 的运放（如 JFET 输入低噪声型号）、"
                                       "减小 Rf（牺牲满量程输出摆幅）、或收窄测量带宽"})
    elif pct_fs > NOISE_WARN_PCT_FS:
        findings.append({"level": "warn", "rule": "SIM_NOISE",
                         "message": f"输入折合噪声占满量程 {pct_fs:.3f}%，超过 {NOISE_WARN_PCT_FS}%",
                         "suggestion": "考虑更低噪声运放或收窄带宽"})
    else:
        findings.append({"level": "pass", "rule": "SIM_NOISE",
                         "message": f"输入折合噪声 {input_noise_a * 1e12:.2f} pA rms "
                                    f"占满量程 {pct_fs:.4f}%，远低于 {NOISE_FAIL_PCT_FS}% 阈值"})
    pm = ac["phase_margin_deg"]
    if cin_farad > 0:
        if pm is not None and pm < PM_FAIL_DEG:
            findings.append({"level": "fail", "rule": "SIM_PHASE_MARGIN",
                             "message": f"相位裕度 {pm:.1f} 度 < {PM_FAIL_DEG} 度，闭环可能振荡",
                             "suggestion": "增大 Cf、减小输入电容（短线缆/屏蔽）、或加输入端隔离电阻"})
        elif pm is not None and pm < PM_WARN_DEG:
            findings.append({"level": "warn", "rule": "SIM_PHASE_MARGIN",
                             "message": f"相位裕度 {pm:.1f} 度 < {PM_WARN_DEG} 度，稳定性裕量不足",
                             "suggestion": "增大 Cf 或减小输入电容"})
        else:
            findings.append({"level": "pass", "rule": "SIM_PHASE_MARGIN",
                             "message": f"相位裕度 {pm:.1f} 度" if pm is not None else "相位裕度未求出"})
    if sens is not None:
        spm = sens["phase_margin_deg"]
        if spm is not None and spm < PM_WARN_DEG:
            findings.append({"level": "warn", "rule": "SIM_PHASE_MARGIN_SENS",
                             "message": f"敏感性分析（Cin=100 pF）：相位裕度 {spm:.1f} 度 "
                                        f"< {PM_WARN_DEG} 度，带宽 {sens['f_minus3db_hz']:.0f} Hz，"
                                        f"噪声占满量程 {sens['pct_of_full_scale']:.4f}%",
                             "suggestion": "真实传感器 + 线缆电容可能让闭环失稳：打板前实测输入电容，"
                                           "必要时增大 Cf 或在输入端加隔离电阻"})
        else:
            findings.append({"level": "pass", "rule": "SIM_PHASE_MARGIN_SENS",
                             "message": f"敏感性分析（Cin=100 pF）：相位裕度 {spm:.1f} 度，"
                                        f"带宽 {sens['f_minus3db_hz']:.0f} Hz，"
                                        f"噪声占满量程 {sens['pct_of_full_scale']:.4f}%"})

    levels = [f["level"] for f in findings]
    verdict = "fail" if "fail" in levels else ("warn" if "warn" in levels else "pass")

    return {
        "method": "python-ac+noise" + ("+ngspice-ac" if spice.get("available") else " (ngspice 未跑)"),
        "inputs": {"rf_ohm": rf, "cf_farad": cf, "opamp": selection["opamp"],
                   "gbp_hz": gbp, "open_loop_gain_a0": a0,
                   "en_v_per_sqrt_hz": en, "in_a_per_sqrt_hz": inoise,
                   "cin_farad": cin_farad, "temp_c": temp_c,
                   "full_scale_current_a": ifs, "vout_full_scale_v": vfs},
        "formula_bandwidth_hz": formula_bw,
        "ac": {"f_minus3db_hz": ac["f_minus3db_hz"],
               "dc_gain_ohm": ac["dc_gain_ohm"],
               "phase_at_f3db_deg": ac["phase_at_f3db_deg"],
               "phase_margin_deg": ac["phase_margin_deg"],
               "phase_margin_note": "Cin=0 时相位裕度趋近 90 度为平凡值，"
                                    "只看 Cin=100 pF 敏感性分析的相位裕度才有意义"
                                    if cin_farad == 0 else ""},
        "bandwidth_deviation_from_formula_pct": dev_pct,
        "ngspice": spice,
        "noise": {"total_output_rms_v": nz["total_output_rms_v"],
                  "rf_thermal_rms_v": nz["rf_thermal_rms_v"],
                  "opamp_en_rms_v": nz["opamp_en_rms_v"],
                  "opamp_in_rms_v": nz["opamp_in_rms_v"],
                  "input_referred_rms_a": input_noise_a,
                  "pct_of_full_scale": pct_fs,
                  "integration_band_hz": nz["integration_band_hz"]},
        "cin_sensitivity": sens,
        "findings": findings,
        "verdict": verdict,
        "boundaries": BOUNDARIES,
    }


# ---- 多量程切换评估（优化 3）----
# 开关影响模型（见 selection.SWITCH_MODELS 的假设说明）：
#   - Ron 串联进反馈回路：增益相对误差 ≈ Ron/Rf（Rf 越小越敏感，1mA 档最明显）；
#   - Ileak 折合为满量程占比：总漏电流 = 导通漏电流 + (档位数-1)×关断漏电流，
#     nA 档最敏感（ADG719 典型值下 100nA 档为 0.03%，TS5A23159 典型值下为 4.2%）。
# 阈值：漏电流占比 >1% fail；Ron 误差 >1% fail、>0.5% warn；噪声占比沿用
# SIM_NOISE 阈值（>1% fail、>0.3% warn）；带宽 < 目标 fail。
RON_ERR_WARN_PCT = 0.5
RON_ERR_FAIL_PCT = 1.0
ILEAK_FAIL_PCT_FS = 1.0


def switch_impact(rf_ohm: float, full_scale_current_a: float,
                  switch_model: str = "ADG719", n_ranges: int = 3) -> dict:
    """一只开关串联进某档 Rf 后的误差评估（纯计算）。"""
    from echem_agent.selection import SWITCH_MODELS
    sw = SWITCH_MODELS[switch_model]
    ron = float(sw["ron_ohm_typ"])
    ileak_total_a = (float(sw["ileak_on_nA_typ"])
                     + (n_ranges - 1) * float(sw["ileak_off_nA_typ"])) * 1e-9
    return {
        "switch_model": sw["name"],
        "switch_source": sw["source"],
        "ron_ohm_typ": ron,
        "ron_error_pct_of_rf": 100.0 * ron / rf_ohm,
        "ileak_on_nA_typ": float(sw["ileak_on_nA_typ"]),
        "ileak_off_nA_typ": float(sw["ileak_off_nA_typ"]),
        "n_switches_total": n_ranges,
        "ileak_total_a": ileak_total_a,
        "ileak_pct_of_full_scale": 100.0 * ileak_total_a / full_scale_current_a,
        "model_note": "假设：每档一只开关串联在该档 Rf 支路，一次只导通一只；"
                      "其余档位的关断漏电流同样流入求和节点。开关未在板上实际放置，"
                      "本评估为设计验证；Ron/漏电流均为数据手册 25°C 典型值，"
                      "非最大值，高温与批次差异会使漏电流显著增大。",
    }


def evaluate_ranges(vout_full_scale_v: float = 1.0,
                    switch_model: str = "ADG719") -> dict:
    """对 RANGE_TABLE 三档逐档做选型 + 仿真 + 开关影响评估。

    每档 verdict 只由本档的数值判定决定（带宽/噪声/Ron 误差/漏电流占比）；
    ngspice 交叉验证只对主选型跑（run_case 的 simulation 一节），
    量程评估用纯 Python 仿真并写明。
    """
    from echem_agent.selection import RANGE_TABLE, SWITCH_MODEL_DEFAULT, \
        select_opamp, select_tia
    switch_model = switch_model or SWITCH_MODEL_DEFAULT
    out_ranges = []
    for r in RANGE_TABLE:
        ifs = float(r["full_scale_current_a"])
        f_target = float(r["target_bandwidth_hz"])
        pick = select_opamp(ifs, f_target, vout_full_scale_v)
        sel = select_tia(ifs, vout_full_scale_v, f_target, opamp=pick["opamp"])
        sim = simulate_tia(sel, run_ngspice=False)
        sw = switch_impact(sel["rf_ohm"], ifs, switch_model,
                           n_ranges=len(RANGE_TABLE))
        bw = sim["ac"]["f_minus3db_hz"]
        noise_pct = sim["noise"]["pct_of_full_scale"]
        problems = []
        if bw + 1e-9 < f_target:
            problems.append(f"带宽 {bw:.0f}Hz < 目标 {f_target:g}Hz")
        if noise_pct > NOISE_FAIL_PCT_FS:
            problems.append(f"噪声占满量程 {noise_pct:.3f}% > {NOISE_FAIL_PCT_FS}%")
        if sw["ron_error_pct_of_rf"] > RON_ERR_FAIL_PCT:
            problems.append(f"开关 Ron 误差 {sw['ron_error_pct_of_rf']:.3f}% "
                            f"> {RON_ERR_FAIL_PCT}%")
        if sw["ileak_pct_of_full_scale"] > ILEAK_FAIL_PCT_FS:
            problems.append(f"开关漏电流占满量程 "
                            f"{sw['ileak_pct_of_full_scale']:.3f}% "
                            f"> {ILEAK_FAIL_PCT_FS}%")
        warns = []
        if noise_pct > NOISE_WARN_PCT_FS:
            warns.append(f"噪声占满量程 {noise_pct:.3f}% > {NOISE_WARN_PCT_FS}%")
        if RON_ERR_WARN_PCT < sw["ron_error_pct_of_rf"] <= RON_ERR_FAIL_PCT:
            warns.append(f"开关 Ron 误差 {sw['ron_error_pct_of_rf']:.3f}% "
                         f"> {RON_ERR_WARN_PCT}%")
        level = "fail" if problems else ("warn" if warns else "pass")
        out_ranges.append({
            "range_id": r["range_id"],
            "full_scale_current_a": ifs,
            "target_bandwidth_hz": f_target,
            "opamp": sel["opamp"], "opamp_part": sel["opamp_part"],
            "opamp_supplier_id": sel["opamp_supplier_id"],
            "rf_ohm": sel["rf_ohm"], "rf_label": sel["rf_label"],
            "cf_farad": sel["cf_farad"], "cf_label": sel["cf_label"],
            "bandwidth_hz": sel["bandwidth_hz"],
            "sim_bandwidth_hz": bw,
            "sim_noise_pct_of_full_scale": noise_pct,
            "sim_verdict": sim["verdict"],
            "bias_offset_pct_of_fs": sel["bias_offset_pct_of_fs"],
            "switch": sw,
            "problems": problems, "warnings": warns,
            "verdict": level,
        })
    verdict = "fail" if any(r["verdict"] == "fail" for r in out_ranges) else \
        ("warn" if any(r["verdict"] == "warn" for r in out_ranges) else "pass")
    return {"switch_model": switch_model, "ranges": out_ranges,
            "verdict": verdict,
            "note": "量程切换为选型 + 仿真评估：开关器件未在原理图/PCB 上放置，"
                    "v1 板仍为单档固定 Rf；每档带宽/噪声取纯 Python 仿真，"
                    "未跑 ngspice 交叉验证。"}
