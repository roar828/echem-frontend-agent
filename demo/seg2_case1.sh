#!/bin/bash
# 第2段：案例1——自然语言输入 -> 生成 -> 体检 -> 导出（真实运行）
cd ~/workspace/goals/eda-agent/work/echem-agent || exit 1
clear
echo "====== 案例1：自然语言 -> nA级 TIA 前端 ======"
echo '$ python3 run_case.py --text "三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电"'
echo ""
python3 run_case.py --text "三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电"
echo ""
echo "--- 结论 ---"
D=$(ls -td runs/nl-text-* | head -1)
echo "报告目录：$D"
python3 -c "
import json,sys
d=json.load(open('$D/report.json'))
print('verdict =', d['verdict'])
cs=d.get('checks',[])
print('体检条数 =', len(cs), ' pass =', sum(1 for c in cs if c.get('level')=='pass'), ' fail =', sum(1 for c in cs if c.get('level')=='fail'), ' info =', sum(1 for c in cs if c.get('level')=='info'))
print('PCB DRC =', d.get('pcb_drc',{}).get('passed'))
"
echo "--- 导出文件 ---"
ls -la "$D/exports"
sleep 6
