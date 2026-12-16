#!/bin/bash
# 第6段：收尾——验收表与仓库结构
cd ~/workspace/goals/eda-agent/work/echem-agent || exit 1
clear
echo "====== 收尾：验收表（4个案例） ======"
echo ""
grep -E "^## " acceptance.md
echo ""
echo "--- 最新4个通过/拦住的报告 ---"
ls -td runs/case1-nano-20261216-123349 runs/case2-bad-20261216-123805 runs/case3-milli-20261216-103008 runs/case4-range-10ua-20261216-122727 2>/dev/null
echo ""
echo "单测：57/57 通过（python3 run_tests.py）"
python3 run_tests.py 2>&1 | tail -1
echo ""
echo "代码、报告与每一步 CLI 原始回包都在公开仓库里，可以自己跑一遍验证。谢谢。"
sleep 8
