"""自然语言解析单测：规则版 nl_parse，不依赖 JLCEDA 客户端。

覆盖：nA/uA/mA、kHz/Hz、缺带宽、缺供电、模糊量程、范围取最大值、
中文数字、两电极、满量程输出电压、完全缺电流。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echem_agent import nl_parse


def test_nl_case1_equivalent():
    """案例 1 的自然语言版：三电极 ±100nA、1kHz、±5V。"""
    r = nl_parse.parse_natural_language(
        "三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 100, r
    assert r["params"]["target_bandwidth_hz"] == 1000, r
    assert r["params"]["supply"] == "+-5V", r
    assert r["params"]["sensor"] == "three-electrode", r
    assert r["questions"] == [], r


def test_nl_heavy_metal_nano():
    """任务示例句：水中重金属，几十纳安是模糊的，改写为确切值应通过。"""
    r = nl_parse.parse_natural_language(
        "我要测水中重金属，电流大概100纳安，带宽1kHz左右，用±5V供电")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 100, r
    assert r["params"]["target_bandwidth_hz"] == 1000, r


def test_nl_microampere():
    r = nl_parse.parse_natural_language("三电极，测50微安，带宽500Hz，±5V")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 50000, r
    assert r["params"]["target_bandwidth_hz"] == 500, r


def test_nl_milliampere():
    r = nl_parse.parse_natural_language("满量程1毫安，带宽10kHz，±5V供电")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 1000000, r
    assert r["params"]["target_bandwidth_hz"] == 10000, r


def test_nl_half_milli_single_supply():
    """0.5毫安 + 单5V：解析通过，但须记 warning（生成仍按 ±5V）。"""
    r = nl_parse.parse_natural_language("满量程0.5毫安，带宽5kHz，单5V供电")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 500000, r
    assert r["params"]["target_bandwidth_hz"] == 5000, r
    assert r["params"]["supply"] == "5V", r
    assert r["warnings"], r  # 生成仍按 ±5V，须写明


def test_nl_hz_plain():
    r = nl_parse.parse_natural_language("测10微安，带宽100赫兹")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 10000, r
    assert r["params"]["target_bandwidth_hz"] == 100, r
    # 缺供电：默认 +-5V 且记假设
    assert r["params"]["supply"] == "+-5V", r
    assert any("供电" in a for a in r["assumptions"]), r


def test_nl_missing_bandwidth_defaults():
    r = nl_parse.parse_natural_language("测200纳安，三电极，±5V")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 200, r
    assert r["params"]["target_bandwidth_hz"] == 1000, r
    assert any("带宽" in a for a in r["assumptions"]), r


def test_nl_missing_supply_defaults():
    r = nl_parse.parse_natural_language("测1微安，带宽2kHz")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 1000, r
    assert r["params"]["target_bandwidth_hz"] == 2000, r
    assert any("供电" in a for a in r["assumptions"]), r


def test_nl_range_takes_max():
    r = nl_parse.parse_natural_language("电流范围0-100纳安，带宽1kHz，±5V")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 100, r


def test_nl_range_chinese_to():
    r = nl_parse.parse_natural_language("测10到100纳安，带宽1kHz")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 100, r


def test_nl_chinese_numeral():
    r = nl_parse.parse_natural_language("测一百纳安，带宽1kHz，±5V")
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 100, r


def test_nl_two_electrode():
    r = nl_parse.parse_natural_language("两电极，测1毫安，带宽10kHz，±5V")
    assert r["ok"], r
    assert r["params"]["sensor"] == "two-electrode", r
    assert r["params"]["full_scale_current_nA"] == 1000000, r


def test_nl_vout():
    r = nl_parse.parse_natural_language("满量程输出2V，测100纳安，带宽1kHz，±5V")
    assert r["ok"], r
    assert r["params"]["vout_full_scale_V"] == 2.0, r


def test_nl_ambiguous_tens_nano():
    """“几十纳安”无确切数字：不许静默猜，必须追问。"""
    r = nl_parse.parse_natural_language("电流大概几十纳安，带宽1kHz，±5V")
    assert not r["ok"], r
    assert r["params"] is None, r
    assert r["questions"], r
    assert any("纳安" in q or "电流" in q for q in r["questions"]), r


def test_nl_ambiguous_hundreds_micro():
    r = nl_parse.parse_natural_language("测几百微安，带宽1kHz")
    assert not r["ok"], r
    assert r["params"] is None, r
    assert r["questions"], r


def test_nl_missing_current():
    r = nl_parse.parse_natural_language("做个三电极前端，带宽1kHz")
    assert not r["ok"], r
    assert r["params"] is None, r
    assert r["questions"], r


def test_nl_to_case_rejects_unparsed():
    r = nl_parse.parse_natural_language("电流大概几十纳安，带宽1kHz")
    try:
        nl_parse.to_case(r)
    except ValueError:
        pass
    else:
        raise AssertionError("未通过的解析不应转成案例")


def test_nl_llm_not_connected():
    """大模型接口已接 DeepSeek；无环境变量 key 且调用助手不可用时明确报错。

    （2026-12-17 真实验证：key 已存进安全存储，无环境变量时走已存凭证的
    调用助手，真实调通；助手路径被指到不存在的位置时抛 DeepSeekError，
    不返回假结果。）
    """
    import os

    import echem_agent.llm_parse as llm_mod
    from echem_agent.llm_parse import DeepSeekError

    old = os.environ.pop("DEEPSEEK_API_KEY", None)
    old_helper = llm_mod.DEEPSEEK_HELPER
    llm_mod.DEEPSEEK_HELPER = "/nonexistent/deepseek_chat.py"
    try:
        nl_parse.parse_with_llm("测100纳安")
    except DeepSeekError:
        pass
    else:
        raise AssertionError("助手不可用时 parse_with_llm 应抛 DeepSeekError")
    finally:
        llm_mod.DEEPSEEK_HELPER = old_helper
        if old is not None:
            os.environ["DEEPSEEK_API_KEY"] = old
