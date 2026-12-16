#!/bin/bash
# 烟雾测试段：只显示仓库目录与 README 头，不启动 EDA
cd ~/workspace/goals/eda-agent/work/echem-agent || exit 1
clear
echo "=== EChem Front-End Agent ==="
ls
echo "--- README ---"
head -8 README.md
sleep 6
echo "=== smoke test done ==="
sleep 2
