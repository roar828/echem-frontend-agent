#!/bin/bash
# 第7段：编辑器实景——案例4工程的原理图页与 PCB（真实 GUI 画面）
cd ~/workspace/goals/eda-agent/work/echem-agent || exit 1
clear
echo "====== 编辑器实景：案例4 EChemCase4 ======"
echo "原理图页 P2（U1 LF353 / R1 / C1 / 去耦 C2 C3）-> PCB（5 器件、布线、板框）"
echo "画面来自嘉立创 EDA 客户端真实打开的工程，不是截图拼的。"
echo ""
python3 demo/show_editor.py
sleep 2
