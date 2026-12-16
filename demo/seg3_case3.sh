#!/bin/bash
# 第3段：案例3——量程切换（自然语言，mA级）
cd ~/workspace/goals/eda-agent/work/echem-agent || exit 1
clear
echo "====== 案例3：量程切换（同一Agent，换参数即可） ======"
echo '$ python3 run_case.py --text "三电极，满量程1毫安，带宽10kHz，±5V供电"'
echo ""
python3 run_case.py --text "三电极，满量程1毫安，带宽10kHz，±5V供电"
echo ""
echo "--- 结论 ---"
D=$(ls -td runs/nl-text-* | head -1)
echo "报告目录：$D"
python3 -c "
import json
d=json.load(open('$D/report.json'))
print('verdict =', d['verdict'])
s=d.get('selection',{})
print('选型：', s.get('opamp_part'), 'Rf =', s.get('rf_label'), ' Cf =', s.get('cf_label'), ' 带宽 =', round(s.get('bandwidth_hz',0)), 'Hz')
cs=d.get('checks',[])
print('体检条数 =', len(cs), ' pass =', sum(1 for c in cs if c.get('level')=='pass'), ' fail =', sum(1 for c in cs if c.get('level')=='fail'))
print('PCB DRC =', d.get('pcb_drc',{}).get('passed'))
"
echo "--- 导出文件 ---"
ls -la "$D/exports"
sleep 6
