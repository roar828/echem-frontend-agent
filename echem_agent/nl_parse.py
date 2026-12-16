"""自然语言需求解析：中文自由文本 -> 结构化 TIA 参数（规则版）。

本模块是确定性规则解析器，只用 Python 标准库，不调用任何大模型。
大模型解析见 `echem_agent/llm_parse.py`（DeepSeek，模型 deepseek-chat）：
`parse_with_llm()` 已实现并委托给它；但截至 2026-12-16 尚未真实验证
（用户 API key 还没填，本机未调过一次真实 DeepSeek API），默认解析
仍是本模块的规则版，只有显式 `--llm deepseek` 时才走大模型。

能解析的参数（对应 cases/*.json 的字段）：
  full_scale_current_nA  满量程电流（关键参数，nA）
  target_bandwidth_hz     目标带宽（Hz）
  supply                  供电，如 "+-5V" / "5V"
  sensor                  "three-electrode" / "two-electrode"
  vout_full_scale_V       满量程输出电压（V）

解析规则：
  * 电流：阿拉伯数字或简单中文数字 + 单位（皮安/纳安/微安/毫安/安，
    pA/nA/uA/μA/mA/A）。"10-100纳安" / "0-100纳安" 这类范围取最大值
    作满量程；"几十纳安" / "几百微安" 这类无确切数字的表述判为模糊。
  * 带宽：数字 + 单位（Hz/赫兹、kHz/千赫、MHz/兆赫）。
  * 供电："±5V" / "+-5V" / "正负5V" / "双电源5V" -> "+-5V"；
    "单5V" / "单电源5V" -> "5V"；只写 "5V供电" 按单电源 5V 计并记假设。
  * 体系："三电极" -> three-electrode；"两电极"/"二电极" -> two-electrode。

缺省与追问（红线）：
  * 满量程电流是关键参数：缺失或模糊时解析结果 ok=False，
    必须向用户追问，绝不静默猜一个值就往下跑。
  * 带宽、供电、体系、满量程输出电压缺失时可用默认值，
    但必须在 assumptions 里逐条写明默认值是什么、为什么这样取。
  * 供电若解析为非 "+-5V"，会记一条 warning：v1 生成链路
    （generate.js_flags_noconnect）仍按 ±5V 接法画电源符号，
    单电源接法尚未实现，须在报告里写明，不得静默按 ±5V 出板。
"""
import re

# ---------------- 单位换算（到基本单位） ----------------
_CURRENT_UNITS = [
    # 先列长词，避免 "纳安" 被 "安" 抢先匹配
    ("皮安", 1e-12), ("pA", 1e-12),
    ("纳安", 1e-9), ("纳安培", 1e-9), ("nA", 1e-9),
    ("微安", 1e-6), ("微安培", 1e-6), ("μA", 1e-6), ("uA", 1e-6), ("µA", 1e-6),
    ("毫安", 1e-3), ("毫安培", 1e-3), ("mA", 1e-3),
    ("安培", 1.0), ("安", 1.0), ("A", 1.0),
]
_BANDWIDTH_UNITS = [
    ("兆赫", 1e6), ("MHz", 1e6),
    ("千赫", 1e3), ("kHz", 1e3),
    ("赫兹", 1.0), ("赫", 1.0), ("Hz", 1.0),
]

_CN_DIGITS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}

DEFAULT_BANDWIDTH_HZ = 1000.0
DEFAULT_SUPPLY = "+-5V"
DEFAULT_SENSOR = "three-electrode"
DEFAULT_VOUT_V = 1.0


def _cn_number(token: str):
    """简单中文数字 -> float，只覆盖“十/百/千 + 一~九”这类常见写法。

    "十"->10，"二十"->20，"一百"->100，"五十"->50，"二百"->200，
    "一千"->1000。含“几”或无法解析时返回 None（由调用方判模糊）。
    """
    if not token or "几" in token:
        return None
    total = 0
    cur = 0
    seen = False
    for ch in token:
        if ch in _CN_DIGITS:
            cur = _CN_DIGITS[ch]
            seen = True
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            total += (cur if cur else 1) * unit
            cur = 0
            seen = True
        else:
            return None
    total += cur
    return float(total) if seen else None


def _num_token_pattern():
    return r"(?:\d+(?:\.\d+)?|[一二三四五六七八九十百千两]+)"


def _to_float(token: str):
    try:
        return float(token)
    except ValueError:
        return _cn_number(token)


def _unit_alternation(units):
    # 按长度降序，避免短单位抢先（如 "安" 抢 "纳安"）
    names = sorted((u for u, _ in units), key=len, reverse=True)
    return "|".join(re.escape(n) for n in names)


def _unit_factor(token: str, units):
    for name, factor in units:
        if token == name:
            return factor
    return None


def _find_quantities(text: str, units, kind: str):
    """在 text 里找“数字+单位”量。

    返回 (values, ambiguous_phrases)：values 为解析出的数值（已换算到
    基本单位，范围取最大值）；ambiguous_phrases 为“几十/几百+单位”
    这类无确切数字的表述。找到的量会从文本中抠掉，避免重复计数。
    """
    alt = _unit_alternation(units)
    num = _num_token_pattern()
    # 范围："10-100纳安" / "10到100纳安" / "10~100纳安"，取最大值
    range_re = re.compile(
        rf"(?P<a>{num})\s*(?:-|~|到|至|–|—)\s*(?P<b>{num})\s*(?P<unit>{alt})")
    values = []
    spans = []
    for m in range_re.finditer(text):
        a, b = _to_float(m.group("a")), _to_float(m.group("b"))
        f = _unit_factor(m.group("unit"), units)
        if a is not None and b is not None and f is not None:
            values.append(max(a, b) * f)
            spans.append(m.span())
    # 单个量
    single_re = re.compile(rf"(?P<n>{num})\s*(?P<unit>{alt})")
    masked = text
    for start, end in reversed(spans):
        masked = masked[:start] + " " * (end - start) + masked[end:]
    for m in single_re.finditer(masked):
        v, f = _to_float(m.group("n")), _unit_factor(m.group("unit"), units)
        if v is not None and f is not None:
            values.append(v * f)
    # 模糊量："几十纳安" / "几百微安" / "几纳安"
    amb_re = re.compile(rf"几(?:十|百|千)?\s*(?P<unit>{alt})")
    ambiguous = [m.group(0) for m in amb_re.finditer(text)]
    return values, ambiguous


def _find_supply(text: str):
    """返回 (supply, how)：how 说明是怎么解析出来的，供 assumptions 用。"""
    m = re.search(r"[±＋﹢+-]\s*(\d+(?:\.\d+)?)\s*[Vv伏]", text)
    if m:
        return f"+-{m.group(1)}V", f"文本含 ±{m.group(1)}V"
    m = re.search(r"正负\s*(\d+(?:\.\d+)?)\s*[Vv伏]", text)
    if m:
        return f"+-{m.group(1)}V", f"文本含 正负{m.group(1)}V"
    m = re.search(r"双电源\s*(\d+(?:\.\d+)?)\s*[Vv伏]", text)
    if m:
        return f"+-{m.group(1)}V", f"文本含 双电源{m.group(1)}V"
    m = re.search(r"(\d+(?:\.\d+)?)\s*[Vv伏]\s*双电源", text)
    if m:
        return f"+-{m.group(1)}V", f"文本含 {m.group(1)}V双电源"
    m = re.search(r"单电源\s*(\d+(?:\.\d+)?)\s*[Vv伏]", text)
    if m:
        return f"{m.group(1)}V", f"文本含 单电源{m.group(1)}V"
    m = re.search(r"单\s*(\d+(?:\.\d+)?)\s*[Vv伏]", text)
    if m:
        return f"{m.group(1)}V", f"文本含 单{m.group(1)}V"
    m = re.search(r"(\d+(?:\.\d+)?)\s*[Vv伏]\s*供电", text)
    if m:
        return f"{m.group(1)}V", f"文本只写 {m.group(1)}V供电，未说明双/单电源，按单电源计"
    return None, ""


def _find_vout(text: str):
    m = re.search(
        r"(?:满量程输出|输出电压|输出)\s*(\d+(?:\.\d+)?)\s*[Vv伏]", text)
    if m:
        return float(m.group(1))
    return None


def parse_natural_language(text: str) -> dict:
    """解析中文自然语言需求，返回可 JSON 序列化的结果字典。

    字段：
      text        原始文本（原样保留）
      ok          是否可往下跑（满量程电流确切且无歧义）
      params      可往下跑时的结构化参数；ok=False 时为 None
      assumptions 解析时做的假设（含默认值），逐条写明
      questions   缺失/模糊时需要追问用户的问题；ok 时为空
      warnings    非致命提醒（如供电非 ±5V 但生成仍按 ±5V）
    """
    text = (text or "").strip()
    assumptions: list[str] = []
    questions: list[str] = []
    warnings: list[str] = []

    if not text:
        return {"text": text, "ok": False, "params": None,
                "assumptions": [], "questions": ["需求是空的：请说清要测多大的电流，例如“测 ±100 纳安”"],
                "warnings": []}

    # ---- 满量程电流（关键参数，不许静默猜）----
    currents, amb_currents = _find_quantities(text, _CURRENT_UNITS, "current")
    distinct = sorted(set(currents))
    full_scale_a = None
    if amb_currents:
        questions.append(
            f"电流写得太模糊：{amb_currents[0]} 没有确切数字，请给一个满量程值，例如“±100 纳安”或“满量程 1 毫安”")
    elif not distinct:
        questions.append("没找到电流大小：请给一个满量程电流，例如“测 ±100 纳安”或“满量程 1 毫安”")
    elif len(distinct) > 1:
        questions.append(
            f"电流有多个不同数值（{distinct}），分不清哪个是满量程：请只给一个满量程值，例如“满量程 100 纳安”")
    else:
        full_scale_a = distinct[0]

    # ---- 目标带宽（缺失可用默认值，须记假设）----
    bws, amb_bws = _find_quantities(text, _BANDWIDTH_UNITS, "bandwidth")
    distinct_bw = sorted(set(bws))
    if amb_bws:
        questions.append(f"带宽写得太模糊：{amb_bws[0]} 没有确切数字，请给一个带宽，例如“带宽 1kHz”")
        bandwidth_hz = None
    elif not distinct_bw:
        bandwidth_hz = DEFAULT_BANDWIDTH_HZ
        assumptions.append(
            f"未写带宽，默认目标带宽 {DEFAULT_BANDWIDTH_HZ:g} Hz（案例 1 同款默认值）；如需别的带宽请说明")
    elif len(distinct_bw) > 1:
        questions.append(f"带宽有多个不同数值（{distinct_bw}），请只给一个目标带宽，例如“带宽 1kHz”")
        bandwidth_hz = None
    else:
        bandwidth_hz = distinct_bw[0]

    # ---- 供电（缺失可用默认值，须记假设）----
    supply, how = _find_supply(text)
    if supply is None:
        supply = DEFAULT_SUPPLY
        assumptions.append(
            f"未写供电，默认 {DEFAULT_SUPPLY} 供电；如需别的供电请说明")
    if supply != DEFAULT_SUPPLY:
        warnings.append(
            f"供电解析为 {supply}（{how}），但 v1 生成链路仍按 ±5V 接法画电源符号"
            "（generate.js_flags_noconnect 写死 +5V/-5V），单电源接法尚未实现；"
            "本轮若继续跑，出的是 ±5V 的板子，请确认后再用")

    # ---- 体系（缺失默认三电极，须记假设）----
    if "两电极" in text or "二电极" in text:
        sensor = "two-electrode"
    elif "三电极" in text or "three-electrode" in text.lower():
        sensor = "three-electrode"
    else:
        sensor = DEFAULT_SENSOR
        assumptions.append("未写电极体系，默认三电极体系；如是两电极请说明")

    # ---- 满量程输出电压（缺失默认 1.0V，须记假设）----
    vout = _find_vout(text)
    if vout is None:
        vout = DEFAULT_VOUT_V
        assumptions.append(f"未写满量程输出电压，默认 {DEFAULT_VOUT_V:g} V")

    ok = full_scale_a is not None and bandwidth_hz is not None and not questions
    params = None
    if ok:
        params = {
            # 单位换算的浮点误差（如 100*1e-9*1e9=100.00000000000001）
            # 在此修约到 6 位小数，避免下游按 == 比对失败。
            "full_scale_current_nA": round(full_scale_a * 1e9, 6),
            "target_bandwidth_hz": round(bandwidth_hz, 6),
            "supply": supply,
            "sensor": sensor,
            "vout_full_scale_V": vout,
        }
    return {"text": text, "ok": ok, "params": params,
            "assumptions": assumptions, "questions": questions,
            "warnings": warnings}


def to_case(parsed: dict, name: str = "nl-text",
            project_name: str = "EChemNLText") -> dict:
    """把解析通过的结果转成 run_case.py 能跑的案例字典。

    parsed["ok"] 必须为 True，否则抛 ValueError（不让含糊参数进链路）。
    """
    if not parsed.get("ok") or not parsed.get("params"):
        raise ValueError(
            f"解析未通过，不能转案例：questions={parsed.get('questions')}")
    p = parsed["params"]
    return {
        "name": name,
        "project_name": project_name,
        "description": f"自然语言输入：{parsed['text']}",
        "sensor": p["sensor"],
        "full_scale_current_nA": p["full_scale_current_nA"],
        "target_bandwidth_hz": p["target_bandwidth_hz"],
        "supply": p["supply"],
        "vout_full_scale_V": p["vout_full_scale_V"],
    }


def parse_with_llm(text: str, client=None, api_key=None, request_fn=None):
    """大模型解析接口（已接 DeepSeek，见 `echem_agent/llm_parse.py`）。

    默认走 DeepSeek（模型 deepseek-chat，key 从环境变量 DEEPSEEK_API_KEY
    读）。key 未设置、网络失败或返回不合规时抛 `llm_parse.DeepSeekError`
    （明确失败，不返回假结果）；调用方（`run_case.py --llm deepseek`）
    捕获后会明确记录并回落到规则版解析。client 参数保留兼容，当前不用。
    """
    from echem_agent.llm_parse import parse_with_deepseek

    return parse_with_deepseek(text, api_key=api_key, request_fn=request_fn)
