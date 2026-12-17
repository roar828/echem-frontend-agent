"""大模型解析：DeepSeek Chat Completions API -> 结构化 TIA 参数。

状态（2026-12-17）：已真实验证——DeepSeek key 已存进安全存储（连接
custom.deepseek），本机已调通一次真实 DeepSeek API。默认解析仍是规则版
（`nl_parse.parse_natural_language()`）；只有显式 `--llm deepseek` 时
才走本模块，失败时明确记录并回落到规则版，不静默。

只用 Python 标准库（urllib），不新增依赖。API key 优先从环境变量
`DEEPSEEK_API_KEY` 读；无环境变量时走已存凭证的调用助手
（`~/workspace/custom-connectors/custom.deepseek/bin/deepseek_chat.py`，
凭证由 dynamic_credentials 换入）。key 绝不写进代码、文件或报告。

调用：POST https://api.deepseek.com/chat/completions
  模型：deepseek-chat
  body：{"model": "deepseek-chat",
         "messages": [{"role": "system", ...}, {"role": "user", ...}],
         "temperature": 0, "response_format": {"type": "json_object"}}
  认证：Authorization: Bearer <DEEPSEEK_API_KEY>

校验（不合理就报错，不静默猜值）：
  * 模型只返回一个 JSON 对象，字段：
      full_scale_current_nA（必填，数字，>0）、
      target_bandwidth_hz（数字，>0；缺失用 1000 Hz 默认并记假设）、
      supply（字符串，如 "+-5V" / "5V"；缺失默认 "+-5V" 并记假设）、
      sensor（"three-electrode" / "two-electrode"；缺失默认三电极并记假设）、
      vout_full_scale_V（数字，>0；缺失默认 1.0 V 并记假设）。
  * 合理性范围（超出即报错，属模型幻觉/单位错）：电流 0.001 nA–1e10 nA
    （即 1 pA–10 A）、带宽 1 Hz–10 MHz、满量程输出电压 0.01–10 V；
    供电须匹配 `+-数字V` 或 `数字V`（± 会归一化为 +-）；体系只能是
    上述两个取值。满量程电流缺失/为 null 时不猜：返回 ok=False 并给追问，
    与规则版红线一致。
  * 返回值形状与 `nl_parse.parse_natural_language()` 一致（text/ok/
    params/assumptions/questions/warnings），另加 source="deepseek"、
    model="deepseek-chat"，便于报告写明解析来源。
"""
import json
import os
import re
import subprocess
import urllib.error
import urllib.request

from echem_agent.nl_parse import (
    DEFAULT_BANDWIDTH_HZ,
    DEFAULT_SENSOR,
    DEFAULT_SUPPLY,
    DEFAULT_VOUT_V,
)

DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"
# 已存凭证的调用助手（custom.deepseek 连接）：无环境变量 key 时走它，
# 凭证由 dynamic_credentials 换入，绝不经环境变量、参数或文件。
DEEPSEEK_HELPER = os.path.expanduser(
    "~/workspace/custom-connectors/custom.deepseek/bin/deepseek_chat.py")

# 合理性范围：超出即判模型返回不合规，报错不静默猜值
CURRENT_NA_MIN = 0.001    # 1 pA
CURRENT_NA_MAX = 1e10      # 10 A
BANDWIDTH_HZ_MIN = 1.0
BANDWIDTH_HZ_MAX = 10e6    # 10 MHz
VOUT_V_MIN = 0.01
VOUT_V_MAX = 10.0

SYSTEM_PROMPT = (
    "你是一个电化学传感前端设计助手。把用户用中文说的传感需求解析成 JSON，"
    "只返回一个 JSON 对象，不要解释、不要 markdown、不要代码块。\n"
    "字段（数字一律用数值，不要带单位字符串）：\n"
    "- full_scale_current_nA：满量程电流，单位纳安（nA），必填；"
    "1 微安=1000 nA，1 毫安=1000000 nA；用户没给确切数字时写 null，不要猜。\n"
    "- target_bandwidth_hz：目标带宽，单位赫兹（Hz）；1 kHz=1000 Hz；"
    "用户没写时写 null。\n"
    "- supply：供电字符串，如 \"+-5V\" 或 \"5V\"；用户没写时写 null。\n"
    "- sensor：\"three-electrode\"（三电极）或 \"two-electrode\"（两电极）；"
    "用户没写时写 null。\n"
    "- vout_full_scale_V：满量程输出电压，单位伏特（V）；用户没写时写 null。\n"
    "示例：{\"full_scale_current_nA\": 100, \"target_bandwidth_hz\": 1000, "
    "\"supply\": \"+-5V\", \"sensor\": \"three-electrode\", "
    "\"vout_full_scale_V\": 1.0}"
)


class DeepSeekError(Exception):
    """DeepSeek 解析失败：无 key、网络错、返回不合规，均为明确失败。"""


def _extract_json(content: str):
    """从模型返回文本里抠出 JSON 对象。

    允许模型包一层 ```json 代码块；其余情况直接 json.loads。抠不出
    或解析失败时抛 DeepSeekError，不返回猜出来的结果。
    """
    text = (content or "").strip()
    if not text:
        raise DeepSeekError("DeepSeek 返回内容为空")
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        raise DeepSeekError(f"DeepSeek 返回不是合法 JSON：{e}（原文前 200 字：{content[:200]!r}）")
    if not isinstance(obj, dict):
        raise DeepSeekError(f"DeepSeek 返回的 JSON 不是对象：{type(obj).__name__}")
    return obj


def _normalize_supply(value):
    """供电归一化：'±5V'/'＋-5V' -> '+-5V'；不合格式的抛错。"""
    if not isinstance(value, str):
        raise DeepSeekError(f"供电须为字符串，实际为 {type(value).__name__}：{value!r}")
    s = value.strip().replace("±", "+-").replace("＋", "+").replace(" ", "")
    if not re.fullmatch(r"\+?-?\d+(?:\.\d+)?[Vv]", s) and \
            not re.fullmatch(r"\d+(?:\.\d+)?[Vv]", s):
        raise DeepSeekError(f"供电格式不合规：{value!r}（应为 '+-5V' 或 '5V' 这类）")
    # 统一成 '+-5V' / '5V'（大写 V）
    m = re.fullmatch(r"(\+?-?)(\d+(?:\.\d+)?)[Vv]", s)
    sign, num = m.group(1), m.group(2)
    return f"{'+-' if sign else ''}{num}V"


def _validate_and_build(text: str, obj: dict) -> dict:
    """校验模型返回的 JSON，建成与规则版同形的解析结果。

    数值越界、类型错误、字段不合规 -> 抛 DeepSeekError；
    满量程电流缺失/null -> ok=False + 追问（红线，不猜值）；
    其余字段缺失/null -> 用默认值并逐条记假设（与规则版一致）。
    """
    assumptions: list[str] = []
    questions: list[str] = []
    warnings: list[str] = []

    current = obj.get("full_scale_current_nA")
    if current is None:
        questions.append("DeepSeek 未给出确切的满量程电流：请给一个满量程值，例如“测 ±100 纳安”或“满量程 1 毫安”")
        full_scale_nA = None
    else:
        if isinstance(current, bool) or not isinstance(current, (int, float)):
            raise DeepSeekError(f"满量程电流须为数字，实际为 {type(current).__name__}：{current!r}")
        if not (CURRENT_NA_MIN <= current <= CURRENT_NA_MAX):
            raise DeepSeekError(
                f"满量程电流超出合理范围：{current} nA（合理范围 {CURRENT_NA_MIN:g}–{CURRENT_NA_MAX:g} nA，即 1 pA–10 A）")
        full_scale_nA = round(float(current), 6)

    bw = obj.get("target_bandwidth_hz")
    if bw is None:
        bandwidth_hz = DEFAULT_BANDWIDTH_HZ
        assumptions.append(f"DeepSeek 未写带宽，默认目标带宽 {DEFAULT_BANDWIDTH_HZ:g} Hz")
    else:
        if isinstance(bw, bool) or not isinstance(bw, (int, float)):
            raise DeepSeekError(f"目标带宽须为数字，实际为 {type(bw).__name__}：{bw!r}")
        if not (BANDWIDTH_HZ_MIN <= bw <= BANDWIDTH_HZ_MAX):
            raise DeepSeekError(
                f"目标带宽超出合理范围：{bw} Hz（合理范围 {BANDWIDTH_HZ_MIN:g}–{BANDWIDTH_HZ_MAX:g} Hz）")
        bandwidth_hz = round(float(bw), 6)

    supply_raw = obj.get("supply")
    if supply_raw is None:
        supply = DEFAULT_SUPPLY
        assumptions.append(f"DeepSeek 未写供电，默认 {DEFAULT_SUPPLY} 供电")
    else:
        supply = _normalize_supply(supply_raw)
    if supply != DEFAULT_SUPPLY:
        warnings.append(
            f"供电解析为 {supply}，但 v1 生成链路仍按 ±5V 接法画电源符号"
            "（generate.js_flags_noconnect 写死 +5V/-5V），单电源接法尚未实现；"
            "本轮若继续跑，出的是 ±5V 的板子，请确认后再用")

    sensor_raw = obj.get("sensor")
    if sensor_raw is None:
        sensor = DEFAULT_SENSOR
        assumptions.append("DeepSeek 未写电极体系，默认三电极体系")
    else:
        if sensor_raw not in ("three-electrode", "two-electrode"):
            raise DeepSeekError(f"电极体系不合规：{sensor_raw!r}（只能是 three-electrode 或 two-electrode）")
        sensor = sensor_raw

    vout = obj.get("vout_full_scale_V")
    if vout is None:
        vout_v = DEFAULT_VOUT_V
        assumptions.append(f"DeepSeek 未写满量程输出电压，默认 {DEFAULT_VOUT_V:g} V")
    else:
        if isinstance(vout, bool) or not isinstance(vout, (int, float)):
            raise DeepSeekError(f"满量程输出电压须为数字，实际为 {type(vout).__name__}：{vout!r}")
        if not (VOUT_V_MIN <= vout <= VOUT_V_MAX):
            raise DeepSeekError(
                f"满量程输出电压超出合理范围：{vout} V（合理范围 {VOUT_V_MIN:g}–{VOUT_V_MAX:g} V）")
        vout_v = float(vout)

    ok = full_scale_nA is not None and not questions
    params = None
    if ok:
        params = {
            "full_scale_current_nA": full_scale_nA,
            "target_bandwidth_hz": bandwidth_hz,
            "supply": supply,
            "sensor": sensor,
            "vout_full_scale_V": vout_v,
        }
    return {"text": text, "ok": ok, "params": params,
            "assumptions": assumptions, "questions": questions,
            "warnings": warnings, "source": "deepseek", "model": DEEPSEEK_MODEL}


def _helper_request(payload: dict, _api_key=None) -> dict:
    """经已存凭证的助手调 DeepSeek（无环境变量 key 时用）。

    凭证由助手内部的 dynamic_credentials 换入，不经本进程的环境变量、
    参数或文件；helper 失败时把 stderr 摘要包成 DeepSeekError。
    """
    try:
        proc = subprocess.run(
            ["python3", DEEPSEEK_HELPER],
            input=json.dumps(payload).encode("utf-8"),
            capture_output=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise DeepSeekError(f"DeepSeek 调用助手失败：{type(e).__name__}: {e}")
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "ignore").strip()[-300:]
        raise DeepSeekError(f"DeepSeek 调用助手退出码 {proc.returncode}：{err}")
    try:
        return json.loads(proc.stdout.decode("utf-8"))
    except json.JSONDecodeError as e:
        raise DeepSeekError(f"DeepSeek 调用助手返回不是合法 JSON：{e}")


def _default_request(payload: dict, api_key: str) -> dict:
    """默认的真实 HTTP 调用（urllib 标准库）。测试时用 request_fn 注入。"""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        DEEPSEEK_API_URL, data=data, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")[:300]
        raise DeepSeekError(f"DeepSeek API 返回 HTTP {e.code}：{body}")
    except urllib.error.URLError as e:
        raise DeepSeekError(f"DeepSeek API 网络错误：{e.reason}")
    except TimeoutError:
        raise DeepSeekError("DeepSeek API 调用超时（30 秒）")


def parse_with_deepseek(text: str, api_key=None, request_fn=None,
                        model: str = DEEPSEEK_MODEL) -> dict:
    """用 DeepSeek 解析中文自然语言需求。

    api_key 未传时从环境变量 DEEPSEEK_API_KEY 读；仍没有时抛
    DeepSeekError（不调接口、不返回假结果）。request_fn 供单测注入，
    签名 request_fn(payload, api_key) -> 已解析的 API 响应 dict。
    """
    text = (text or "").strip()
    if not text:
        return {"text": text, "ok": False, "params": None,
                "assumptions": [], "questions": ["需求是空的：请说清要测多大的电流，例如“测 ±100 纳安”"],
                "warnings": [], "source": "deepseek", "model": model}
    key = api_key or os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        # 无环境变量 key 时走已存凭证的调用助手；助手不可用时才报错。
        call = request_fn or _helper_request
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        try:
            resp = call(payload, None)
        except DeepSeekError:
            raise
        except Exception as e:
            raise DeepSeekError(f"DeepSeek API 调用失败：{type(e).__name__}: {e}")
        try:
            content = resp["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise DeepSeekError(f"DeepSeek 响应结构不合规（缺 choices[0].message.content）：{str(resp)[:300]!r}")
        obj = _extract_json(content)
        return _validate_and_build(text, obj)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    call = request_fn or _default_request
    try:
        resp = call(payload, key)
    except DeepSeekError:
        raise
    except Exception as e:
        raise DeepSeekError(f"DeepSeek API 调用失败：{type(e).__name__}: {e}")
    try:
        content = resp["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise DeepSeekError(f"DeepSeek 响应结构不合规（缺 choices[0].message.content）：{str(resp)[:300]!r}")
    obj = _extract_json(content)
    return _validate_and_build(text, obj)


def parse_with_fallback(text: str, llm=None, request_fn=None, api_key=None):
    """解析入口（供 run_case.py 用）：返回 (parsed, source, fallback_reason)。

    llm=None 或 "rule"：只走规则版，source="rule"。
    llm="deepseek"：先走 DeepSeek；DeepSeek 抛错（无 key、网络错、返回
    不合规）或返回 ok=False（关键参数缺失）时，明确记录回落原因后走
    规则版，source="rule"。回落原因写进报告，不静默。
    """
    from echem_agent.nl_parse import parse_natural_language

    if llm in (None, "rule"):
        parsed = parse_natural_language(text)
        parsed["parse_source"] = "rule"
        parsed["llm_fallback_reason"] = None
        return parsed, "rule", None
    if llm != "deepseek":
        raise ValueError(f"不支持的 --llm 取值：{llm!r}（只支持 deepseek）")
    try:
        parsed = parse_with_deepseek(text, api_key=api_key, request_fn=request_fn)
    except DeepSeekError as e:
        reason = f"DeepSeek 解析失败（{e}），已回落到规则版解析"
        parsed = parse_natural_language(text)
        parsed["parse_source"] = "rule"
        parsed["llm_fallback_reason"] = reason
        return parsed, "rule", reason
    if not parsed["ok"]:
        reason = "DeepSeek 解析未通过（{}），已回落到规则版解析".format(
            "; ".join(parsed["questions"]) or "关键参数缺失")
        rule_parsed = parse_natural_language(text)
        rule_parsed["parse_source"] = "rule"
        rule_parsed["llm_fallback_reason"] = reason
        return rule_parsed, "rule", reason
    parsed["parse_source"] = "deepseek"
    parsed["llm_fallback_reason"] = None
    return parsed, "deepseek", None
