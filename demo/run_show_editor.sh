#!/bin/bash
# 手动跑一次 show_editor.py 看报错（不用 pkill -f 自杀式写法）
pkill -f '[l]ceda-pro' 2>/dev/null
pkill -f 'Xvfb :9' 2>/dev/null
sleep 1
cd ~/workspace/goals/eda-agent/work/echem-agent || exit 1
timeout 90 python3 demo/show_editor.py 2>&1
echo "EXIT=$?"
