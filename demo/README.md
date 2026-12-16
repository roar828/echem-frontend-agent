# 演示视频：分段清单与成片

参赛话题：#嘉立创EDA AI生态热身赛（发布视频时须完整保留在简介中）

成片：`echem-agent-demo.mp4`，277.3 秒（4 分 37 秒），1280×720@10fps，h264 / yuv420p，
无音频（无配音、无音乐），中文标题卡 + 画面字幕说明。剪辑脚本 `build_film.py`，
分段录制驱动 `record_seg.sh`（终端 :98 + GUI :99 双屏，ffmpeg x11grab 10fps）。

## 分段（成片内顺序与时长）

| # | 内容 | 来源素材 | 成片内时间 | 时长 |
|---|---|---|---|---|
| 0 | 标题卡：电化学前端 Agent / 嘉立创 EDA 热身赛 · AI Agent 赛道演示 | 生成卡片 | 0:00–0:03 | 3.0s |
| 1 | 开场：仓库目录 + README 头 | `raw/seg1_intro_term.mp4` 全段 | 0:03–0:15 | 12.2s |
| 2 | 卡片：案例 1 · 自然语言 → nA 级 TIA 前端 | 生成卡片 | 0:15–0:18 | 3.0s |
| 3 | 案例 1：`--text "三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电"`，报告 `runs/nl-text-20261216-124621`，verdict=pass，14 条体检 13 pass+1 info，OPA2134+10MΩ+15pF，带宽 1061Hz，PCB DRC 0 违规，铜线 41 条，Gerber 16,014B，BOM 7,056/7,051B | `raw/seg2_case1_term.mp4` [0:20] 1x + [20:180] 8x + [455:470.8] 1x | 0:18–1:14 | 55.8s |
| 4 | 卡片：案例 3 · 量程切换 | 生成卡片 | 1:14–1:17 | 3.0s |
| 5 | 案例 3：`--text "三电极，满量程1毫安，带宽10kHz，±5V供电"`，报告 `runs/nl-text-20261216-131219`，verdict=pass，14 条体检 13 pass+1 info，OPA2134+1kΩ+15nF，带宽 10610Hz，PCB DRC 0 违规，铜线 49 条，Gerber 16,127B，BOM 7,033/7,028B | `raw/seg3_case3_term.mp4` [0:20] 1x + [20:180] 8x + [692:707.5] 1x | 1:17–2:12 | 55.5s |
| 6 | 卡片：案例 2 · 故意埋坑 | 生成卡片 | 2:12–2:15 | 3.0s |
| 7 | 案例 2：`cases/case2-bad.json`，报告 `runs/case2-bad-20261216-125708`，verdict=fail（预期），12 条体检 5 pass/5 fail/1 info/1 warn，export_blocked=true，exports 为空 | `raw/seg4_case2_term.mp4` [0:15] 1x + [15:165] 8x + [265:280.5] 1x | 2:15–3:05 | 49.3s |
| 8 | 卡片：案例 4 · 10 uA + LF353 + 去耦电容 | 生成卡片 | 3:05–3:08 | 3.0s |
| 9 | 案例 4：`cases/case4-range-10ua.json`，报告 `runs/case4-range-10ua-20261216-130156`，verdict=pass，14 条体检 13 pass+1 info，LF353DR+100kΩ+150pF，带宽 10610Hz，Gerber 12,071B，BOM 7,026/7,020B | `raw/seg5_case4_term.mp4` [0:20] 1x + [20:180] 8x + [560:576] 1x | 3:08–4:04 | 56.0s |
| 10 | 卡片：编辑器实景 / 案例 4 工程：原理图页 P2 | 生成卡片 | 4:04–4:07 | 3.0s |
| 11 | 编辑器实景：嘉立创 EDA 客户端里真实打开的 EChemCase4 原理图页 P2（U1 LF353 / R1 / C1 / 去耦 C2 C3） | `raw/seg7_editor_gui.mp4` [54:68] 1x | 4:07–4:21 | 14.0s |
| 12 | 收尾：acceptance 标题 + 运行目录 + 单测尾巴 | `raw/seg6_outro_term.mp4` 全段 | 4:21–4:34 | 13.2s |
| 13 | 结束卡：验收：4 个案例 · 单测 57/57 通过 | 生成卡片 | 4:34–4:37 | 3.0s |

合计 277.3 秒。中间生成过程均标注“中间生成过程 ×8 加速播放”。

## 原始分段录像（`raw/`，不进仓库，见 .gitignore）

- `seg1_intro_term.mp4` 12.2s；`seg2_case1_term.mp4` 470.8s / gui 461.8s；
  `seg3_case3_term.mp4` 707.5s / gui 698.2s；`seg4_case2_term.mp4` 280.5s；
  `seg5_case4_term.mp4` 576.0s；`seg6_outro_term.mp4` 13.2s；
  `seg7_editor_term.mp4` / `seg7_editor_gui.mp4` 各 98.4s。
- 各案例段的 gui 画面全程只显示编辑器开始页（CLI 驱动的会话不切换视图），
  故成片只用终端画面；编辑器实景另用 `show_editor.py` 单独录制。
- 案例 3 首录失败一次（`runs/nl-text-20261216-125431`，`Schematic1.ecfg` 未同步），
  已修 `run_case.py`（60 秒等不到图页文件则重建工程再试一次），重录通过；
  失败报告保留在 `runs/` 里作连续开发记录。

## 编辑器实景怎么录到的（`show_editor.py`，诚实记录）

- 直接 `lceda-pro open --path <EChemCase4.eprj3>` 开出唯一可见窗口（不用常驻 GUI，
  其开始页窗口会盖住工程窗口），再把 invoke 切到该窗口的会话。
- `openDocument` 打开原理图“页” UUID 不稳定：会话刚打开时常报
  `documentUuidOrTabId 必须为非空字符串`，循环重试（最多 6 次，间隔 3 秒）后成功，
  tabId `7437907305daedb2@0d569241…`；原理图父文档 UUID 打不开。
- **PCB 页打不开**：`openDocument` 对 PCB UUID 始终报错（3 次重试均失败），
  生产运行 `runs/case4-range-10ua-20261216-130156/step-20-import-pcb.json` 里
  同样报该错（`imported: true` 不受影响）。因此成片只有原理图页的编辑器画面，
  没有 PCB 画面；PCB 的证据只用终端（DRC 0 违规、铜线数）与导出的 Gerber/BOM，
  片中不出现“下面看 PCB”这类台词。
