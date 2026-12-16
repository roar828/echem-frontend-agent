"""TIA 选型：纯函数，无 CLI 依赖，可单测。

输入：满量程电流 Ifs、满量程输出电压 Vfs、目标带宽 f。
输出：反馈电阻 Rf、补偿电容 Cf（标称值）、运放型号与校验数据。

公式：
  Rf = Vfs / Ifs
  Cf 上限 = 1 / (2*pi*Rf*f)；取不大于该上限的最大 E12 标称值，
  则实际带宽 f_actual = 1/(2*pi*Rf*Cf) >= f。
"""
import math

# E12 标称序列（10 为底的档位）
_E12 = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]


def _largest_e12_not_above(value: float) -> float:
    """不大于 value 的最大 E12 标称值（value>0）。"""
    if value <= 0:
        raise ValueError("value must be > 0")
    exp = math.floor(math.log10(value))
    for mant in reversed(_E12):
        cand = mant * (10 ** exp)
        if cand <= value * (1 + 1e-9):
            return cand
    return _E12[-1] * (10 ** (exp - 1))


def _fmt_ohm(r: float) -> str:
    if r >= 1e6:
        return f"{r/1e6:g}M"
    if r >= 1e3:
        return f"{r/1e3:g}k"
    return f"{r:g}"


def _fmt_farad(c: float) -> str:
    if c >= 1e-9:
        return f"{c/1e-9:g}nF"
    if c >= 1e-12:
        return f"{c/1e-12:g}pF"
    return f"{c:g}F"


# 运放选型表（OFFLINE 库内已验证存在、带 C 编号的型号）
# 适用边界：本设计供电为 ±5V（总 10V），入表运放须同时满足
#   (a) 双路 SOIC-8 标准引脚（与 generate.py 的 TIA 接法一致）；
#   (b) 最高供电总电压 ≥ 10V。
# 2026-12-16 用 CLI lib_Device.search 在 OFFLINE 库内实测（见 /tmp/probe_lib*.log，
# 搜索回包存 /tmp/probe_lib_runs*/step-*-search-*.json）：
#   - OPA2140/OPA2141：搜 0 条，库内无；OPA140/LMP7721/OPA380/ADA4530-1：
#     前 8 条模糊结果里无精确型号，库内无（不入库，不编 C 编号）。
#   - AD8606ARMZ（C459905）、OPA2376AIDR（C46316）：库内存在，但均为 5.5V
#     供电上限的低压器件（AD8606 数据手册 2.7–5.5V；OPA2376 数据手册
#     SBOS406 2.2–5.5V），不适用 ±5V（10V）供电，未入库。
#   - TL072IDR（C6962）、LF353DR（C7918）：库内存在，SOIC-8 双路 JFET 输入，
#     ±18V 供电，入库。
# 参数均为数据手册 25°C 典型值（作校验假设，报告里写明）；噪声密度 @1kHz。
# OPA2134：TI SBOS058B（en=8 nV/√Hz，in=3 fA/√Hz，GBP 8 MHz，A0 120 dB）。
# TL072：TI SLOS080N Rev N（Ib=65 pA，en=18 nV/√Hz，in=0.01 pA/√Hz，
#   GBP 3 MHz，AVD=200 V/mV=106 dB，供电 ±18V）。
# LF353：TI SNOSBH3F Rev F（Ib=50 pA，en 特性栏 25 nV/√Hz、交流特性表 @1kHz
#   为 16 nV/√Hz，仿真取保守值 25；in=0.01 pA/√Hz，GBP 4 MHz，
#   AVOL=100 V/mV=100 dB，供电 ±18V）。
OPAMPS = {
    "OPA2134": {
        "name": "OPA2134UA/2K5", "supplier_id": "C87361",
        "input_bias_current_pA_typ": 5.0, "gbp_mhz": 8.0,
        "en_nV_per_sqrtHz_typ": 8.0, "in_fA_per_sqrtHz_typ": 3.0,
        "open_loop_gain_db_typ": 120.0,
        "max_supply_total_v": 36.0,
        "search_keyword": "OPA2134",
        # 库符号为单体 8 引脚，引脚名即逻辑名，引脚坐标与 generate.py 一致
        "pin_names": {"OUTA": "OUTA", "-INA": "-INA", "+INA": "+INA",
                      "V-": "V-", "V+": "V+",
                      "+INB": "+INB", "-INB": "-INB", "OUTB": "OUTB"},
        "placeable_in_v1": True,
    },
    "TL072": {
        "name": "TL072IDR", "supplier_id": "C6962",
        "input_bias_current_pA_typ": 65.0, "gbp_mhz": 3.0,
        "en_nV_per_sqrtHz_typ": 18.0, "in_fA_per_sqrtHz_typ": 10.0,
        "open_loop_gain_db_typ": 106.0,
        "max_supply_total_v": 36.0,
        "search_keyword": "TL072",
        # 库符号为分体子件 TL072IDR.1（仅 A 通道 5 引脚：OUT1/IN1-/IN1+/VCC-/VCC+，
        # 引脚坐标 (160,190)/(160,210)/(200,160)/(200,240)/(240,200)，与 OPA2134
        # 符号几何不同），v1 生成链路（按 OPA2134 坐标接线）暂不支持放置；
        # 选型/仿真可用。2026-12-16 实测：案例 4 初版用 TL072 在未用引脚断言处失败。
        "pin_names": {"OUTA": "OUT1", "-INA": "IN1-", "+INA": "IN1+",
                      "V-": "VCC-", "V+": "VCC+"},
        "placeable_in_v1": False,
    },
    "LF353": {
        "name": "LF353DR", "supplier_id": "C7918",
        "input_bias_current_pA_typ": 50.0, "gbp_mhz": 4.0,
        "en_nV_per_sqrtHz_typ": 25.0, "in_fA_per_sqrtHz_typ": 10.0,
        "open_loop_gain_db_typ": 100.0,
        "max_supply_total_v": 36.0,
        "search_keyword": "LF353",
        # 库符号为单体 8 引脚（LF353DRG4.1），引脚坐标与 OPA2134 符号完全一致，
        # 引脚名不同（1OUT/1IN-/1IN+/VCC-/2IN+/2IN-/2OUT/VCC+），2026-12-16 实测。
        "pin_names": {"OUTA": "1OUT", "-INA": "1IN-", "+INA": "1IN+",
                      "V-": "VCC-", "V+": "VCC+",
                      "+INB": "2IN+", "-INB": "2IN-", "OUTB": "2OUT"},
        "placeable_in_v1": True,
    },
}

# 自动挑型门限（优化 3）：偏置失调占满量程 <1%（与 checks.check_ref_input 同阈）；
# GBP 须 ≥ 目标带宽 ×100（环路增益在目标带宽处仍 ≥40dB 的经验规则，
# 保证 RfCf 极点主导闭环带宽；simulate.py 的仿真带宽偏差检查会再验一遍）。
BIAS_MAX_PCT_FS = 1.0
GBP_MIN_MULTIPLE = 100.0


def _bias_offset_pct(opamp: str, full_scale_current_a: float,
                     vout_full_scale_v: float = 1.0) -> float:
    """某运放在某量程下的偏置失调占满量程百分比。"""
    oa = OPAMPS[opamp]
    rf = vout_full_scale_v / full_scale_current_a
    return 100.0 * oa["input_bias_current_pA_typ"] * 1e-12 * rf / vout_full_scale_v


def select_opamp(full_scale_current_a: float, target_bandwidth_hz: float,
                 vout_full_scale_v: float = 1.0, supply_total_v: float = 10.0,
                 exclude=None, placeable_only: bool = True) -> dict:
    """按满量程电流与目标带宽自动挑运放（优化 3）。

    门限：偏置失调占满量程 <1%、GBP ≥ 目标带宽×100、最高供电总电压 ≥ 设计供电。
    候选都过门时挑偏置失调最小的，偏置相同（差值 <1e-12）时挑 GBP 最高的。
    挑不到就 raise ValueError（写明每个候选不通过的原因），不许静默回落到 OPA2134。
    exclude：运放名集合（如 {"OPA2134"}），用于缺货时挑备选。
    placeable_only=True（默认）：只考虑 v1 生成链路能放置的运放
    （库符号为单体 8 引脚）；False 时把分体符号的运放也列为候选（仅供选型参考）。
    """
    if full_scale_current_a <= 0:
        raise ValueError("full_scale_current_a must be > 0")
    if target_bandwidth_hz <= 0:
        raise ValueError("target_bandwidth_hz must be > 0")
    excluded = set(exclude or [])
    cands = []
    for name, oa in OPAMPS.items():
        if name in excluded:
            cands.append({"opamp": name, "eligible": False,
                          "reason": "被 exclude 排除"})
            continue
        bias_pct = _bias_offset_pct(name, full_scale_current_a, vout_full_scale_v)
        gbp_ok = oa["gbp_mhz"] * 1e6 >= GBP_MIN_MULTIPLE * target_bandwidth_hz
        supply_ok = oa["max_supply_total_v"] >= supply_total_v
        placeable_ok = oa.get("placeable_in_v1", True) or not placeable_only
        reasons = []
        if bias_pct >= BIAS_MAX_PCT_FS:
            reasons.append(f"偏置失调占满量程 {bias_pct:.2f}% ≥ {BIAS_MAX_PCT_FS}%")
        if not gbp_ok:
            reasons.append(f"GBP {oa['gbp_mhz']:g}MHz < 目标带宽 "
                           f"{target_bandwidth_hz:g}Hz ×{GBP_MIN_MULTIPLE:g}")
        if not supply_ok:
            reasons.append(f"最高供电 {oa['max_supply_total_v']:g}V < 设计供电 "
                           f"{supply_total_v:g}V")
        if not placeable_ok:
            reasons.append("库符号为分体子件，v1 生成链路暂不支持放置")
        cands.append({"opamp": name, "opamp_part": oa["name"],
                      "opamp_supplier_id": oa["supplier_id"],
                      "input_bias_current_pA_typ": oa["input_bias_current_pA_typ"],
                      "gbp_mhz": oa["gbp_mhz"],
                      "bias_offset_pct_of_fs": bias_pct,
                      "gbp_ok": gbp_ok, "supply_ok": supply_ok,
                      "eligible": not reasons,
                      "reason": "；".join(reasons) if reasons else "通过"})
    eligible = [c for c in cands if c["eligible"]]
    if not eligible:
        detail = "；".join(f"{c['opamp']}：{c['reason']}" for c in cands)
        raise ValueError(f"无运放满足量程要求（满量程 {full_scale_current_a:g}A，"
                         f"目标带宽 {target_bandwidth_hz:g}Hz）：{detail}")
    # 偏置失调最小者胜；并列时 GBP 最高者胜
    eligible.sort(key=lambda c: (round(c["bias_offset_pct_of_fs"], 12), -c["gbp_mhz"]))
    picked = eligible[0]
    return {"opamp": picked["opamp"], "opamp_part": picked["opamp_part"],
            "opamp_supplier_id": picked["opamp_supplier_id"],
            "bias_offset_pct_of_fs": picked["bias_offset_pct_of_fs"],
            "gbp_mhz": picked["gbp_mhz"],
            "rule": f"偏置失调 <{BIAS_MAX_PCT_FS}%，GBP ≥ 目标带宽×{GBP_MIN_MULTIPLE:g}，"
                    "挑偏置最小者（并列挑 GBP 最高者）",
            "candidates": cands}


# 多量程切换设计（优化 3）：三档固定 Rf，满量程输出电压 1V。
# 每档目标带宽与运放由 select_opamp()/select_tia() 算出（见 simulate.evaluate_ranges）。
# 切换本身不在 v1 板上实现（板仍为单档固定 Rf）：量程切换为选型 + 仿真 + 体检
# 的设计评估，开关器件未在原理图/PCB 上放置，见 SWITCH_MODELS 的假设说明。
RANGE_TABLE = [
    {"range_id": "100nA", "full_scale_current_a": 100e-9,
     "target_bandwidth_hz": 1000},
    {"range_id": "10uA", "full_scale_current_a": 10e-6,
     "target_bandwidth_hz": 10000},
    {"range_id": "1mA", "full_scale_current_a": 1e-3,
     "target_bandwidth_hz": 10000},
]

# 模拟开关模型（假设值，来源与说明见各条目；未在板上实际放置开关器件）。
# 模型：每档一只开关串联在该档 Rf 支路，共 3 只，一次只有一只导通；
# 其余两只的关断漏电流同样流入求和节点，须计入总漏电流。
# ADG719（主模型）：ADI 数据手册 Rev D，VDD=5V、25°C 典型值——Ron 2.5Ω，
#   导通漏电流 ±0.01nA，关断漏电流 ±0.01nA（最大值：导通 ±0.25nA、
#   关断 ±0.25nA @25°C；全温 ±1nA/±5nA，评估只用典型值并写明）。
# TS5A23159（对照模型）：TI 数据手册 SCDS201F/H，V+=5V、25°C 典型值——
#   Ron 0.9Ω，导通漏电流 0.2nA，关断漏电流 2nA（最大值：关断 ±20nA）。
#   该型号漏电流在 100nA 档占满量程 4.2% >1%，判 fail，
#   用于证明 nA 档对开关漏电流最敏感（见 tests/test_selection_ranges.py）。
SWITCH_MODELS = {
    "ADG719": {
        "name": "ADG719", "ron_ohm_typ": 2.5,
        "ileak_on_nA_typ": 0.01, "ileak_off_nA_typ": 0.01,
        "source": "ADI ADG719 数据手册 Rev D（VDD=5V，25°C 典型值）",
    },
    "TS5A23159": {
        "name": "TS5A23159", "ron_ohm_typ": 0.9,
        "ileak_on_nA_typ": 0.2, "ileak_off_nA_typ": 2.0,
        "source": "TI TS5A23159 数据手册 SCDS201F/H（V+=5V，25°C 典型值）",
    },
}
SWITCH_MODEL_DEFAULT = "ADG719"


def select_tia(full_scale_current_a: float, vout_full_scale_v: float = 1.0,
               target_bandwidth_hz: float = 1000.0, opamp: str = "OPA2134") -> dict:
    if full_scale_current_a <= 0:
        raise ValueError("full_scale_current_a must be > 0")
    rf = vout_full_scale_v / full_scale_current_a
    cf_max = 1.0 / (2 * math.pi * rf * target_bandwidth_hz)
    cf = _largest_e12_not_above(cf_max)
    f_actual = 1.0 / (2 * math.pi * rf * cf)
    oa = OPAMPS[opamp]
    # 偏置电流引起的输出失调：Ib * Rf，占满量程的比例
    bias_offset_v = oa["input_bias_current_pA_typ"] * 1e-12 * rf
    return {
        "opamp": opamp,
        "opamp_part": oa["name"],
        "opamp_supplier_id": oa["supplier_id"],
        "opamp_search_keyword": oa["search_keyword"],
        "rf_ohm": rf, "rf_label": _fmt_ohm(rf),
        "cf_farad": cf, "cf_label": _fmt_farad(cf),
        "cf_max_farad": cf_max,
        "bandwidth_hz": f_actual,
        "target_bandwidth_hz": target_bandwidth_hz,
        "vout_full_scale_v": vout_full_scale_v,
        "bias_offset_v": bias_offset_v,
        "bias_offset_pct_of_fs": 100.0 * bias_offset_v / vout_full_scale_v,
        # 噪声初估用运放参数（TI SBOS058B 典型值 @1kHz），供 simulate.py 取用
        "opamp_en_nV_per_sqrtHz_typ": oa["en_nV_per_sqrtHz_typ"],
        "opamp_in_fA_per_sqrtHz_typ": oa["in_fA_per_sqrtHz_typ"],
        "opamp_open_loop_gain_db_typ": oa["open_loop_gain_db_typ"],
        "opamp_gbp_mhz": oa["gbp_mhz"],
        "opamp_max_supply_total_v": oa["max_supply_total_v"],
        # 库符号引脚名映射（逻辑名 → 库引脚名），供 checks/run_case 按实际引脚名比对
        "opamp_pin_names": dict(oa["pin_names"]),
        "opamp_placeable_in_v1": oa.get("placeable_in_v1", True),
        # 0603 封装的电阻 / 电容搜索关键词（按标称值拼，见 generate.py 的精确校验）
        "resistor_search_keywords": [f"{_fmt_ohm(rf)}", f"RC0603JR-07{_fmt_ohm(rf)}"],
        "capacitor_search_keywords": [f"{_fmt_farad(cf)}"],
    }
