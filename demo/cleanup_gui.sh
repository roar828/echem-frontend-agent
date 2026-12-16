#!/bin/bash
# 清理演示录制残留的嘉立创 EDA GUI 与 Xvfb（方括号写法避免 pkill 匹配到自身 shell）
pkill -f '[l]ceda-pro' 2>/dev/null
sleep 2
pkill -f 'Xvfb :9[89]' 2>/dev/null
sleep 1
pgrep -af '[l]ceda-pro|Xvfb :9' || echo "已清理干净"
