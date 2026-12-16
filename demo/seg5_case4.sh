#!/bin/bash
# 第5段：案例4——10uA量程 + LF353新运放 + 去耦电容
cd ~/workspace/goals/eda-agent/work/echem-agent || exit 1
clear
echo "====== 案例4：10uA量程 + LF353 + 去耦电容 ======"
echo '$ python3 run_case.py cases/case4-range-10ua.json'
echo ""
python3 run_case.py cases/case4-range-10ua.json
echo ""
echo "--- 结论 ---"
D=$(ls -td runs/case4-range-10ua-* | head -1)
echo "报告目录：$D"
python3 -c "
import json
d=json.load(open('$D/report.json'))
print('verdict =', d['verdict'])
s=d.get('selection',{})
print('选型：', s.get('opamp_part'), 'Rf =', s.get('rf_label'), ' Cf =', s.get('cf_label'), ' 带宽 =', round(s.get('bandwidth_hz',0)), 'Hz')
cs=d.get('checks',[])
print('体检条数 =', len(cs), ' pass =', sum(1 for c in cs if c.get('level')=='pass'), ' fail =', sum(1 for c in cs if c.get('level')=='fail'), ' info =', sum(1 for c in cs if c.get('level')=='info'))
print('PCB DRC =', d.get('pcb_drc',{}).get('passed'))
"
echo "--- 导出文件 ---"
ls -la "$D/exports"
sleep 6
