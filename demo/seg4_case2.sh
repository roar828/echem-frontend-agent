#!/bin/bash
# 第4段：案例2——埋坑 -> 逐条报错 -> 止步（预期 fail）
cd ~/workspace/goals/eda-agent/work/echem-agent || exit 1
clear
echo "====== 案例2：故意埋坑（反向证明体检真拦得住） ======"
echo "埋的3个坑：① 反馈电容缺失  ② 参比电极悬空  ③ 反馈电阻没有立创编号"
echo ""
echo '$ python3 run_case.py cases/case2-bad.json'
echo ""
python3 run_case.py cases/case2-bad.json
RC=$?
echo ""
echo "--- 结论（退出码 $RC，预期为 1） ---"
D=$(ls -td runs/case2-bad-* | head -1)
echo "报告目录：$D"
python3 -c "
import json
d=json.load(open('$D/report.json'))
print('verdict =', d['verdict'], ' export_blocked =', d.get('export_blocked'))
cs=d.get('checks',[])
print('体检条数 =', len(cs), ' pass =', sum(1 for c in cs if c.get('level')=='pass'), ' fail =', sum(1 for c in cs if c.get('level')=='fail'))
for c in cs:
    if c.get('level')=='fail':
        print(' [fail]', c.get('rule'), '/', c.get('location'), ':', c.get('message'))
"
echo "--- 导出目录（应为空，未导出制造文件） ---"
ls -la "$D/exports"
sleep 6
