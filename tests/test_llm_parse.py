"""DeepSeek 解析单测：全部用 stub 注入，不调真实 API、不需要 key。

覆盖：正常返回、带代码块的返回、返回不合规（非 JSON / 越界电流 /
缺 choices）、网络失败、无 key 报错、解析未通过回落、网络失败回落、
规则版直通。
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echem_agent import llm_parse, nl_parse
from echem_agent.llm_parse import DeepSeekError, parse_with_deepseek, parse_with_fallback

TEXT = "三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电"
GOOD_CONTENT = (
    '{"full_scale_current_nA": 100, "target_bandwidth_hz": 1000, '
    '"supply": "+-5V", "sensor": "three-electrode", "vout_full_scale_V": 1.0}'
)


def _stub(content, model="deepseek-chat"):
    def fn(payload, api_key):
        assert payload["model"] == model, payload
        assert api_key == "test-key", "key 应原样传给请求函数"
        assert payload["messages"][0]["role"] == "system", payload
        assert payload["messages"][1]["content"] == TEXT, payload
        return {"choices": [{"message": {"content": content}}]}
    return fn


def test_llm_deepseek_ok():
    r = parse_with_deepseek(TEXT, api_key="test-key", request_fn=_stub(GOOD_CONTENT))
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 100, r
    assert r["params"]["target_bandwidth_hz"] == 1000, r
    assert r["params"]["supply"] == "+-5V", r
    assert r["params"]["sensor"] == "three-electrode", r
    assert r["params"]["vout_full_scale_V"] == 1.0, r
    assert r["source"] == "deepseek" and r["model"] == "deepseek-chat", r


def test_llm_deepseek_fenced_json():
    """模型包一层 ```json 代码块也能抠出 JSON。"""
    r = parse_with_deepseek(TEXT, api_key="test-key",
                            request_fn=_stub("```json\n" + GOOD_CONTENT + "\n```"))
    assert r["ok"], r
    assert r["params"]["full_scale_current_nA"] == 100, r


def test_llm_deepseek_defaults_recorded():
    """缺失的可选字段用默认值并逐条记假设（与规则版一致）。"""
    content = '{"full_scale_current_nA": 1000, "target_bandwidth_hz": null, "supply": null, "sensor": null, "vout_full_scale_V": null}'
    r = parse_with_deepseek(TEXT, api_key="test-key", request_fn=_stub(content))
    assert r["ok"], r
    assert r["params"]["target_bandwidth_hz"] == 1000, r
    assert r["params"]["supply"] == "+-5V", r
    assert r["params"]["sensor"] == "three-electrode", r
    assert r["params"]["vout_full_scale_V"] == 1.0, r
    assert len(r["assumptions"]) == 4, r


def test_llm_deepseek_missing_current_asks():
    """满量程电流缺失：不猜值，ok=False 并给追问。"""
    content = '{"full_scale_current_nA": null, "target_bandwidth_hz": 1000, "supply": "+-5V", "sensor": "three-electrode", "vout_full_scale_V": 1.0}'
    r = parse_with_deepseek(TEXT, api_key="test-key", request_fn=_stub(content))
    assert not r["ok"], r
    assert r["params"] is None, r
    assert r["questions"], r


def test_llm_deepseek_non_json_raises():
    try:
        parse_with_deepseek(TEXT, api_key="test-key", request_fn=_stub("这不是 JSON"))
    except DeepSeekError:
        pass
    else:
        raise AssertionError("返回非 JSON 应抛 DeepSeekError")


def test_llm_deepseek_out_of_range_raises():
    """电流越界（如 1e12 nA）属模型幻觉/单位错：报错，不静默用。"""
    content = '{"full_scale_current_nA": 1000000000000, "target_bandwidth_hz": 1000, "supply": "+-5V", "sensor": "three-electrode", "vout_full_scale_V": 1.0}'
    try:
        parse_with_deepseek(TEXT, api_key="test-key", request_fn=_stub(content))
    except DeepSeekError:
        pass
    else:
        raise AssertionError("电流越界应抛 DeepSeekError")


def test_llm_deepseek_bad_sensor_raises():
    content = '{"full_scale_current_nA": 100, "target_bandwidth_hz": 1000, "supply": "+-5V", "sensor": "四电极", "vout_full_scale_V": 1.0}'
    try:
        parse_with_deepseek(TEXT, api_key="test-key", request_fn=_stub(content))
    except DeepSeekError:
        pass
    else:
        raise AssertionError("体系不合规应抛 DeepSeekError")


def test_llm_deepseek_missing_choices_raises():
    def fn(payload, api_key):
        return {"choices": []}
    try:
        parse_with_deepseek(TEXT, api_key="test-key", request_fn=fn)
    except DeepSeekError:
        pass
    else:
        raise AssertionError("响应缺 choices 应抛 DeepSeekError")


def test_llm_deepseek_network_error_raises():
    def fn(payload, api_key):
        raise ConnectionError("模拟断网")
    try:
        parse_with_deepseek(TEXT, api_key="test-key", request_fn=fn)
    except DeepSeekError as e:
        assert "断网" in str(e) or "调用失败" in str(e), e
    else:
        raise AssertionError("网络失败应抛 DeepSeekError")


def test_llm_deepseek_no_key_uses_helper_or_raises():
    """无环境变量 key：走已存凭证的调用助手；助手不可用时明确报错。"""
    import echem_agent.llm_parse as llm_mod
    old = os.environ.pop("DEEPSEEK_API_KEY", None)
    old_helper = llm_mod.DEEPSEEK_HELPER
    llm_mod.DEEPSEEK_HELPER = "/nonexistent/deepseek_chat.py"
    try:
        parse_with_deepseek(TEXT)
    except DeepSeekError as e:
        assert "助手" in str(e), e
    else:
        raise AssertionError("助手不可用时应抛 DeepSeekError")
    finally:
        llm_mod.DEEPSEEK_HELPER = old_helper
        if old is not None:
            os.environ["DEEPSEEK_API_KEY"] = old


def test_llm_parse_with_llm_delegates():
    """nl_parse.parse_with_llm 已委托给 DeepSeek：助手不可用时明确报错。"""
    import echem_agent.llm_parse as llm_mod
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


def test_llm_fallback_on_network_error():
    """网络失败 -> 回落到规则版，来源与原因都写明。"""
    def fn(payload, api_key):
        raise ConnectionError("模拟断网")
    parsed, source, reason = parse_with_fallback(
        TEXT, llm="deepseek", request_fn=fn, api_key="test-key")
    assert source == "rule", parsed
    assert parsed["ok"], parsed
    assert parsed["params"]["full_scale_current_nA"] == 100, parsed
    assert parsed["parse_source"] == "rule", parsed
    assert reason and "回落" in reason, reason
    assert parsed["llm_fallback_reason"] == reason, parsed


def test_llm_fallback_on_bad_response():
    """返回不合规 -> 回落到规则版。"""
    parsed, source, reason = parse_with_fallback(
        TEXT, llm="deepseek", request_fn=_stub("不是 JSON"), api_key="test-key")
    assert source == "rule", parsed
    assert parsed["ok"], parsed
    assert reason and "回落" in reason, reason


def test_llm_fallback_on_unresolved():
    """DeepSeek 未给出确切电流 -> 回落到规则版（规则版同样追问则 ok=False）。"""
    content = '{"full_scale_current_nA": null, "target_bandwidth_hz": 1000, "supply": "+-5V", "sensor": "three-electrode", "vout_full_scale_V": 1.0}'
    parsed, source, reason = parse_with_fallback(
        "电流大概几十纳安，带宽1kHz", llm="deepseek",
        request_fn=_stub(content), api_key="test-key")
    assert source == "rule", parsed
    assert not parsed["ok"], parsed
    assert reason and "回落" in reason, reason


def test_llm_fallback_ok_uses_deepseek():
    """DeepSeek 正常返回时不回落，来源就是 deepseek。"""
    parsed, source, reason = parse_with_fallback(
        TEXT, llm="deepseek", request_fn=_stub(GOOD_CONTENT), api_key="test-key")
    assert source == "deepseek", parsed
    assert parsed["ok"], parsed
    assert parsed["parse_source"] == "deepseek", parsed
    assert reason is None, reason


def test_llm_fallback_rule_passthrough():
    """llm=None 时只走规则版，不碰 DeepSeek。"""
    parsed, source, reason = parse_with_fallback(TEXT, llm=None)
    assert source == "rule", parsed
    assert parsed["ok"], parsed
    assert parsed["parse_source"] == "rule", parsed
    assert reason is None, reason
