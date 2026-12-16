#!/usr/bin/env python3
"""不依赖 pytest 的单测运行器：直接调用 tests/test_rules.py 里的 test_* 函数。

用法：python3 run_tests.py
本机未装 pytest 时用这个；装了 pytest 也可继续用 `python3 -m pytest tests/ -q`。
只跑纯 Python 的选型 / 体检规则，不需要 JLCEDA 客户端。
"""
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))

import test_llm_parse  # noqa: E402
import test_nl_parse  # noqa: E402
import test_rules  # noqa: E402
import test_selection_ranges  # noqa: E402
import test_simulate  # noqa: E402


def main():
    modules = (test_rules, test_nl_parse, test_simulate, test_selection_ranges,
               test_llm_parse)
    fns = sorted(
        (f"{m.__name__}.{name}", fn)
        for m in modules for name, fn in vars(m).items()
        if name.startswith("test_") and callable(fn)
    )
    failed = 0
    for name, fn in fns:
        try:
            fn()
        except Exception:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
        else:
            print(f"PASS {name}")
    print(f"\n{len(fns) - failed}/{len(fns)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
