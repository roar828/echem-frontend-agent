# EChem Front-End Agent（电化学前端 Agent）

#嘉立创EDA AI生态热身赛

一句话：让没有硬件背景的化学 / 环境科研人员，用自然语言说清传感需求，
生成一块三电极电化学传感前端板，并在下单前自动体检模拟前端的坑。
自然语言解析已支持（规则版）：自由文本 → 结构化参数 → 生成 → 体检 → 导出，
全链路已真实跑通（见下文“自然语言输入”）；解析边界见 `echem_agent/nl_parse.py`
的模块说明：规则覆盖 nA/uA/mA、Hz/kHz、±供电与三/两电极关键词，
满量程电流缺失或模糊（如“几十纳安”）时明确追问、不静默猜值；大模型解析已真实验证（DeepSeek，见下文“DeepSeek 接入（已真实验证）”），默认仍为规则版。
优化 3 已支持多运放自动挑型（OPA2134/TL072/LF353）、多量程切换评估
（100 nA/10 uA/1 mA 三档）与去耦/地检查（见下文“多运放、多量程与去耦（优化 3）”）。

## 比赛

嘉立创 EDA「AI 驱动硬件开发工具生态热身赛」，报名立项与作品提交截止 **2027-02-12**。
赛道：AI Agent 赛道。作品须实质接入嘉立创 EDA CLI 或 `.eprj3` 工程数据，
为赛事期间新立项开发，GitHub 公开仓库 + 中文 README + 目标验收表 + 至少 3 个
可运行测试案例 + 演示视频，并保留真实连续开发记录。

## 最小可完赛版本（v1）

输入：自然语言需求（如“三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电”），
由 `echem_agent/nl_parse.py`（规则版，纯标准库）解析为传感器类型 / 电流满量程 /
目标带宽 / 供电方式；也可直接给 JSON 参数文件（`cases/*.json`）。
Agent 经嘉立创 EDA Pro 客户端 CLI（`lceda-pro`，V4.1.128，OFFLINE 本地库）
真实操作工程：

1. 选型：低偏置电流运放 + 反馈电阻 / 补偿电容，带立创编号（C 编号精确校验）。
2. 生成：跨阻放大（TIA）+ 恒电位控制参考原理图，布局布线。
3. 体检：确定性领域规则（见 `echem_agent/checks.py`），AI 只解释、不编造数值。
4. 导出：DRC 清零后导出 Gerber / BOM 制造包。

## 用法

```bash
# 自然语言输入（规则版解析）：与案例 1 同等参数，自由文本 → 参数 → 生成全链路
python3 run_case.py --text "三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电"
# 也可以从文本文件读入：python3 run_case.py --text-file 需求.txt
# 大模型解析（DeepSeek，已真实验证 2026-12-17）：先走 deepseek-chat（实际返回 deepseek-flash），失败时明确记录并回落到规则版
#   python3 run_case.py --text "三电极，测 ±100 nA，带宽 1kHz，±5V" --llm deepseek
#   验证报告 runs/nl-text-20261217-063511/report.json（verdict=pass，parse_source="deepseek"）
# 模糊输入（例：“电流大概几十纳安”）会明确追问、不启动 CLI，退出码 2

# 案例 1：nA 级微电流 TIA（JSON 参数版，需本机已装 JLCEDA Pro 4.1.128 Linux 客户端，
# 见 docs/cli-test-note.md；全程 OFFLINE，不登录）
python3 run_case.py cases/case1-nano.json

# 只跑纯 Python 的选型 / 体检规则 / 自然语言解析 / 仿真验证单测（不用客户端；本机未装 pytest 时用自带运行器）
python3 run_tests.py  # 73 项：选型与体检规则 9 项 + 自然语言解析 18 项 + 仿真验证 8 项 + 选型与量程 22 项 + DeepSeek 解析 16 项
# 已装 pytest 时也可：python3 -m pytest tests/ -q

# 只跑选型 + 仿真验证（不用客户端；写 runs/<案例名>-sim-<时间戳>/report.json）
python3 run_sim.py cases/case1-nano.json
# 案例 1：仿真带宽 1061 Hz（与公式偏差 -0.0%，ngspice 交叉验证 1061 Hz），
# 输入折合噪声 1.61 pA rms，占满量程 0.0016%，verdict=pass
```

## 自然语言解析（规则版，2026-12-16 新增）

- 模块：`echem_agent/nl_parse.py`（纯标准库，无第三方依赖），测试：
  `tests/test_nl_parse.py`（18 项，`run_tests.py` 全过）。
- 覆盖：nA/uA/mA、Hz/kHz、±供电、三/两电极、范围取最大值（“0-100纳安”取 100nA）、
  简单中文数字（“一百纳安”）。
- 缺省：带宽/供电/体系/满量程输出电压缺失时用默认值（1kHz、±5V、三电极、1V），
  逐条记进报告的 `nl_parse.assumptions`。
- 红线：满量程电流缺失或模糊时解析 `ok=False`，`run_case.py --text` 明确打印追问、
  不启动 CLI、退出码 2，报告 `verdict=parse_failed`；绝不静默猜关键参数。
- 真实跑通：`runs/nl-text-20261216-105828/report.json`（`verdict=pass`，
  `nl_parse` 含原始文本与解析结果；选型 OPA2134 + 10MΩ + 15pF，带宽 1061Hz，
  PCB DRC 0 违规，Gerber 14,952 字节 + 两份 BOM）；模糊输入的追问报告见
  `runs/nl-text-20261216-105824/report.json`（`verdict=parse_failed`）。
- 边界：规则版只认已列出的单位与关键词写法，不理解同义词、口语化表达
  （如“测得很小很小的电流”）和复杂句式；供电若解析为非 ±5V 会记 warning——
  v1 生成链路仍按 ±5V 接法画电源符号，单电源接法尚未实现；
  大模型解析已真实验证（DeepSeek，`echem_agent/llm_parse.py`，模型 deepseek-chat，
  实际返回 deepseek-flash——deepseek-chat 是 2026-07-24 退役的旧别名，现由 Flash 承接）：
  `parse_with_llm()` 委托给它，key 优先从环境变量 `DEEPSEEK_API_KEY` 读，
  无环境变量时走已存凭证的调用助手（见 acceptance.md“DeepSeek 接入”一节）；
  2026-12-17 全链路真实跑通（`runs/nl-text-20261217-063511/report.json`，
  verdict=pass，`parse_source="deepseek"`，未回落；本次 ngspice 交叉验证未跑），
  默认解析仍为规则版，只有显式 `--llm deepseek` 时才走大模型，失败时明确记录并回落到规则版。

## 仿真验证（优化 2，2026-12-16 新增）

- 模块：`echem_agent/simulate.py`（纯 Python 标准库），输入取自选型结果
  （Rf/Cf/运放参数），输出写进 `report.json` 的 `simulation` 一节。
  带宽不再只有公式值：公式带宽 1/(2πRfCf) 与仿真带宽双验证。
- 两条路径：① 纯 Python：单极点运放模型（A0=120 dB，极点 GBP/A0）+
  闭环跨阻节点方程做 AC 扫频（-3dB 点、相位裕度初估），闭环传递数值积分
  做噪声初估（Rf 热噪声 / 运放 en / 运放 in，分项给出，折合到满量程占比）；
  ② ngspice 42（本机 `/usr/bin/ngspice` 已装，实测可用）：同一单极点宏模型
  的 SPICE 网表做 `.ac` 扫描，交叉验证 -3dB 点；ngspice 不可用时自动退到
  纯 Python 并写明。嘉立创 EDA 自带仿真无 CLI 入口，本机未用。
  运放噪声参数取自 TI 数据手册 SBOS058B 典型值 @1kHz（en=8 nV/√Hz，in=3 fA/√Hz）。
- 阈值：仿真带宽与公式偏差 >20% 报 warning；噪声占满量程 >1% 报 fail、
  >0.3% 报 warning；Cin=100 pF 敏感性分析的相位裕度 <45 度报 warning、
  <30 度报 fail，均给出改进建议（换运放、改 Rf/Cf、减小输入电容）。
- 跑通结果（verdict 均为 pass，详见 `acceptance.md`“优化 2”）：
  - 案例 1（nA 级）：仿真带宽 1061 Hz（与公式偏差 -0.0%），ngspice 1061 Hz；
    输入折合噪声 1.61 pA rms，占满量程 0.0016%（Rf 热噪声主导）；
    Cin=100 pF 时相位裕度 90.0 度。
  - 案例 3（mA 级）：仿真带宽 10609 Hz（与公式偏差 -0.0%），ngspice 10610 Hz；
    输入折合噪声 2.65 nA rms，占满量程 0.0003%（运放 en 主导）；
    Cin=100 pF 时相位裕度 90.0 度。
- 仿真边界（写进每份报告的 `boundaries`）：理想单极点模型，未含压摆率/
  摆幅/温漂/电源抑制；未含寄生参数与器件容差；白噪声模型，未含 1/f 噪声
  （低频段噪声会被低估）；Cin 为假设值（基线 0，敏感性分析 100 pF），
  未实测传感器 + 线缆电容；未实际打板，仿真通过不等于实测通过。
- 测试：`tests/test_simulate.py`（8 项），`python3 run_tests.py` 共 57/57 通过；
  另可用 `python3 run_sim.py cases/caseX.json` 单独跑仿真验证（不启动客户端）。

## 多运放、多量程与去耦（优化 3，2026-12-16 新增）

- 运放表（`selection.py` 的 `OPAMPS`，OFFLINE 库内按 C 编号精确校验）：
  OPA2134UA/2K5（C87361，Ib 5 pA，en 8 nV/√Hz，GBP 8 MHz）、
  TL072IDR（C6962，Ib 65 pA，en 18 nV/√Hz，GBP 3 MHz）、
  LF353DR（C7918，Ib 50 pA，en 25 nV/√Hz 保守值，GBP 4 MHz）；
  参数均为数据手册典型值（来源见代码注释）。任务候选的 LMP7721、OPA140/OPA2140、
  OPA380、ADA4530-1 在 OFFLINE 库内搜不到；AD8606/OPA2376 在库但最高供电 5.5 V，
  不适用 ±5 V，已排除。
- 自动挑型 `select_opamp()`：偏置失调占满量程 <1%、GBP ≥ 目标带宽×100、
  最高供电 ≥ 设计供电，过门者挑偏置最小、并列挑 GBP 最高；挑不到就明确报错，
  不静默回落 OPA2134；`run_case` 在 case 未指定运放时用它。
  三档自动挑型都挑 OPA2134（偏置最小）；OPA2134 缺货时挑 LF353。
- 多量程：100 nA/10 uA/1 mA 三档（Rf 10M/100k/1k，Cf 15pF/150pF/15nF），
  逐档仿真带宽 1061/10609/10609 Hz、噪声占满量程 0.0016%/0.0006%/0.0003%，
  开关 ADG719（Ron 2.5 Ω、漏电流 ±0.01 nA，ADI Rev.D 典型值）的 Ron 误差与漏电流占比
  均达标；TS5A23159 对照在 100 nA 档漏电流占比 4.2% 判 fail，并建议改用跳线/继电器
  或更低漏电流开关。体检新增 `RANGE_SWITCH` 规则。
- 去耦与地：运放电源引脚加去耦电容 C2/C3（各 100 nF 0603，CL10B104KB8NNNC C1591），
  C2 跨 +5V/GND、C3 跨 -5V/GND；体检新增 `GND_DECOUPLE` 规则（接法、C 编号、
  距运放原点距离 ≤800 mil，报告写明“原点距离代理、非焊盘中心距”）；
  v1 无数字部分，模拟/数字地划分记 info 并写明边界。
- 新案例：`cases/case4-range-10ua.json`（10 uA + LF353 + 去耦，目标带宽 10 kHz），
  报告 `runs/case4-range-10ua-20261216-122727/report.json`（verdict=pass，14 条体检 13 pass + 1 info）：
  LF353DR（C7918）+ 100 kΩ（C100048）+ 150 pF（C170148）+ 去耦 C1591×2，带宽 10610 Hz，
  仿真 Python 10609 Hz / ngspice 10610 Hz，噪声占满量程 0.0010%，
  去耦距离 C2-U1 200 mil、C3-U1 182 mil，PCB DRC 0 违规，Gerber 16,198 字节 + 两份 BOM。
- 符号教训：TL072 的库符号是分体子件（`TL072IDR.1`，仅 A 通道 5 引脚），v1 生成链路不放置；
  LF353 的库符号是单体 8 引脚、引脚坐标与 OPA2134 一致（引脚名不同，已做引脚名映射），
  故案例 4 用 LF353。TL072 仍在选型表（选型/仿真可用），自动挑型默认排除不可放置运放。
- 边界：开关参数为 25°C 典型值假设（非最大值）；开关未上板，v1 板仍单档固定 Rf；
  去耦距离为原点代理；v1 无数字部分；单电源接法未实现；未实际打板，
  仿真/DRC 通过不等于实测通过。详见 `acceptance.md`“优化 3”。

运行产物在 `runs/<案例名>-<时间戳>/`：每步 CLI 原始回包（`step-*.json`）、
`report.json`（验收结论）、`exports/`（Gerber zip、BOM xlsx）。
`runs/` 里含中间失败的调试轮次（未删改，属连续开发记录）；验收以
`acceptance.md` 点名的 4 个最新成功目录为准。
`report.json` / `acceptance.md` 里的绝对路径（`/home/hatch/...`）是本机实测证据，
换机器重跑后路径会变，属预期。代码仅依赖 Python 标准库，无第三方依赖；
开源协议见 `LICENSE`（MIT）。

## 验收表

见 `acceptance.md`。案例 1 / 2 / 3 / 4 均已跑通（案例 2 预期 verdict=fail）；
4 个案例的报告见 `runs/case1-nano-20261216-102108/`、`runs/case2-bad-20261216-102831/`、
`runs/case3-milli-20261216-103008/`、`runs/case4-range-10ua-20261216-122727/`。

## 报名与演示

- 报名立项文案草稿（未提交）：`docs/registration-draft.md`
- 演示视频（已剪出，2026-12-16）：`demo/echem-agent-demo.mp4`，277.3 秒（4 分 37 秒），1280×720，无配音、无音乐；4 个案例 + 编辑器实景（案例 4 原理图页 P2），分段清单见 `demo/README.md`，脚本见 `docs/demo-script.md`
- CLI 实测摘要（本机跑通记录）：`docs/cli-test-note.md`

## 已验证的绕法（血泪，勿删）

- CLI 只认常驻 GUI + Xvfb（`Xvfb :99` + `ELECTRON_DISABLE_SANDBOX=1`），
  单独 `open --headless` 的会话随进程退出而消失。
- 选型走 OFFLINE 本地库 + `supplierId`（C 编号）精确校验，禁用模糊首条直取；
  半离线在线查库在本机出口代理下全灭（见 cli-test2/RESULT.md）。
- 器件一次放到位（最终位置 / 旋转直接 `add`），禁用 `update` 改旋转，
  每次写后用网表复核 Device / Footprint 非空。
- 布线前先画板框：Polyline、层 11、首尾闭合，尺寸 = 布局后器件包围盒 + ≥150 mil 余量。
- 导出前先激活对应文档；BOM 不用 filter；禁用 `saveFile`，用 arrayBuffer/base64 回传写盘。
- 原理图 DRC 里“终点为网络符号引脚的 SHOWDANDLING”降级为提示，不计入不通过；
  未用引脚自动标 No-Connect。
