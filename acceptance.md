# 嘉立创 EDA 热身赛 · 电化学前端 Agent —— 验收表
# 截止：2027-02-12（报名立项与作品提交）

## 案例 1：nA 级微电流 TIA 前端生成 + 体检通过 ✅ 已跑通
- 输入：`cases/case1-nano.json`（三电极，满量程 ±100 nA，目标带宽 1 kHz，±5 V）
- 预期：
  - [x] 选型：OPA2134（C87361）+ 反馈电阻 10 MΩ + 补偿电容 15 pF，均带 C 编号
  - [x] 原理图网表：U1 OUTA=OUT、-INA=IN、+INA=GND、V-=-5V、V+=+5V；R1/C1 均为 IN/OUT
  - [x] 原理图 DRC：无 error/fatal；仅 SHOWDANDLING（网络符号引脚）降级为提示
  - [x] 转 PCB：3 器件落下，网表与原理图一致；自动布局 + 画板框 + 自动布线，飞线 4→0
  - [x] PCB DRC：0 违规，passed=true
  - [x] 导出：Gerber zip（含真实走线）+ PCB/SCH BOM xlsx（均含 U1/R1/C1 三行及 C 编号）
- 实际结果（2026-12-16 10:23 跑通，`runs/case1-nano-20261216-102108/report.json`，verdict=pass，9 条体检 0 fail）：
  - 选型：OPA2134UA/2K5（C87361）+ RC0603JR-0710ML 10 MΩ（C141675）+ 0603CG150J500NT 15 pF（C91703），带宽 1061 Hz ≥ 1000 Hz
  - 仿真双验证（优化 2，`runs/case1-nano-sim-20261216-115830/report.json`，verdict=pass）：
    Python 仿真带宽 1061 Hz（与公式偏差 -0.0%），ngspice 1061 Hz；
    输入折合噪声 1.61 pA rms，占满量程 0.0016%；Cin=100 pF 时相位裕度 90.0 度
  - 工程：`/home/hatch/LCEDA-Pro/projects/EChemCase1/`，P2.esch2 234,304 字节，PCB1.epcb2 140,586 字节
  - 原理图 DRC：仅 3 条 SHOWDANDLING warn（已降级为提示），strict passed=false 属预期
  - 布线后飞线 4→0，PCB DRC 0 违规 passed=true，铜线 23 段
  - 导出：`EChemCase1_Gerber` 14,923 字节（zip 内容，14 个文件，GTL D01 20 段；注意文件名本身无 .zip 后缀）+ PCB BOM 6,960 字节 + SCH BOM 6,955 字节（均含 U1/R1/C1 三行及 C 编号）

## 案例 2：故意埋坑工程，体检能报出并定位 ✅ 已跑通（预期 verdict=fail）
- 输入：`cases/case2-bad.json`（在案例 1 基础上埋坑）
- 埋坑清单：
  1. 反馈电容缺失（C1 不放）→ 规则 `rf_cf_match` 应报“无补偿电容，带宽/稳定性无法保证”
  2. 参比电极（+INA）悬空不接 GND → 网表规则应报“+INA 未接参考地”
  3. BOM 器件缺 C 编号（用无 supplierId 的通用电阻）→ 规则 `bom_complete` 应报缺编号
- 预期：体检报告逐条给出规则名、定位（位号/网络）、严重度；DRC/网表复核不通过，
  且不导出制造包（或明确标注未通过）。
- 实际结果（2026-12-16 10:30 跑通，`runs/case2-bad-20261216-102831/report.json`，verdict=fail，9 条体检 5 fail）：
  - 埋坑真实落地（非编造）：C1 未放置、未连线；+INA 未连 GND（网表 `+INA=''`）；R1 用 OFFLINE 库内
    无 supplierId 的通用电阻 `Res_0603`（supplierId=None，R0603，引脚纵向 (120,190)/(120,230)）
  - 逐条报出（规则名 / 定位 / 严重度）：
    - [fail] `RF_CF_MATCH` / C1：反馈电容缺失：无补偿电容，TIA 带宽/稳定性无法保证
    - [fail] `NETLIST_TIA` / U1：U1 引脚 +INA 接 ''，预期 'GND'
    - [fail] `NETLIST_TIA` / C1：C1 不在网表中
    - [fail] `REF_INPUT` / U1.+INA：参比电极输入 +INA 接 ''，未接参考地 GND
    - [fail] `BOM_COMPLETE` / R1：R1 缺立创编号（supplierId=None）
    - 另有原理图 DRC [warn] `CHECKFLOATPIN`（U1 引脚 3 悬空，佐证参比电极悬空）；其余 2 条 SHOWDANDLING 降级为 info
  - 止步控制：verdict=fail 后未转 PCB、无 pcb_drc，`export_blocked=true`，`exports={}`（exports/ 目录为空），
    未导出 Gerber/BOM
  - 工程：`/home/hatch/LCEDA-Pro/projects/EChemCase2/`（仅原理图阶段，284K）
- 实现说明：`run_case.py` 埋坑分支（`--bury` 预留已接线）+ `generate.py` 的 `js_wire_tia(include_c1=False)` /
  `js_flags_noconnect(connect_gnd=False)`；脚本退出码为 1 属预期（verdict=fail）。

## 案例 3：mA 级量程切换版本 ✅ 已跑通
- 输入：`cases/case3-milli.json`（三电极，满量程 ±1 mA，目标带宽 10 kHz，±5 V）
- 预期选型：Rf = 1 V / 1 mA = 1 kΩ；Cf ≈ 16 nF（取 15 nF 标称，带宽 ≈ 10.6 kHz）；
  其余链路与案例 1 相同：网表正确、PCB DRC 0 违规、Gerber/BOM 齐全。
- 实际结果（2026-12-16 10:32 跑通，`runs/case3-milli-20261216-103008/report.json`，verdict=pass，9 条体检 0 fail）：
  - 选型：OPA2134UA/2K5（C87361）+ RC0603JR-071KL 1 kΩ（C14676）+ CL10B153KB8NNNC 15 nF（C296713），
    均在 OFFLINE 库内按 C 编号精确校验，无需改用接近值、无偏差（Cf 上限 15.92 nF，取 E12 15 nF，带宽 10610 Hz ≥ 10000 Hz；
    偏置失调占满量程 0.0000005%）
  - 仿真双验证（优化 2，`runs/case3-milli-sim-20261216-115830/report.json`，verdict=pass）：
    Python 仿真带宽 10609 Hz（与公式偏差 -0.0%），ngspice 10610 Hz；
    输入折合噪声 2.65 nA rms，占满量程 0.0003%；Cin=100 pF 时相位裕度 90.0 度
  - 工程：`/home/hatch/LCEDA-Pro/projects/EChemCase3/`，P2.esch2 232,811 字节，PCB1.epcb2 141,178 字节
  - 原理图网表：U1 OUTA=OUT、-INA=IN、+INA=GND、V-=-5V、V+=+5V；R1 1=IN/2=OUT；C1 两端为 IN/OUT
    （注：该电容符号引脚 1/2 方向与案例 1 相反，C1 1=OUT、2=IN；属无极性器件引脚互换，电气连接正确，
    已修 `checks.py`/`run_case.py` 按网络集合比对 R1/C1，并补单测 `test_netlist_swapped_c1_pins`）
  - 原理图 DRC：仅 3 条 SHOWDANDLING warn（已降级为提示），strict passed=false 属预期
  - 布线后飞线 4→0，PCB DRC 0 违规 passed=true，铜线 26 段
  - 导出：`EChemCase3_Gerber` 14,974 字节（zip 内容，14 个文件，GTL 含 22 处 D01 走线；文件名本身无 .zip 后缀）
    + PCB BOM 6,967 字节 + SCH BOM 6,961 字节（两个 BOM 均含 OPA2134/C87361/C14676/C296713）

## 优化 2：仿真验证（带宽 / 噪声，公式 + 仿真双验证）✅ 已跑通（2026-12-16）
- 模块：`echem_agent/simulate.py`（纯 Python 标准库；另用本机已装的 ngspice 42
  做 .ac 交叉验证，ngspice 不可用时自动退到纯 Python 并写明）
- 运放噪声参数来源：TI 数据手册 SBOS058B 典型值 @1kHz（en=8 nV/√Hz，
  in=3 fA/√Hz，GBP 8 MHz），已补进 `selection.py` 的 `OPAMPS` 表；
  嘉立创 EDA 自带仿真无 CLI 入口，本机未用（见模块说明）。
- 模型：单极点运放（A0=120 dB，极点 GBP/A0）+ 闭环跨阻节点方程；
  噪声用闭环传递数值积分（测量带 0.1 Hz–10×f-3dB），分项给出
  Rf 热噪声 / 运放 en / 运放 in 的贡献。
- 阈值：带宽偏差 >20% 报 warning；噪声占满量程 >1% 报 fail、>0.3% 报 warning；
  Cin=100 pF 敏感性分析的相位裕度 <45 度报 warning、<30 度报 fail。
- 单测：`tests/test_simulate.py` 8 项，`python3 run_tests.py` **35/35 通过**
  （原 27 项 + 仿真 8 项；含 ngspice 交叉验证、噪声阈值触发、GBP 不足触发带宽 warning）
- 独立运行器：`python3 run_sim.py cases/case1-nano.json`（不启动 EDA 客户端），
  产物 `runs/<案例名>-sim-<时间戳>/report.json`（selection + simulation 两节）；
  `run_case.py` 全链路也在选型后写入同一 `report["simulation"]` 节，不改动原验收 verdict。
- 案例 1（nA 级）：`runs/case1-nano-sim-20261216-115830/report.json`，verdict=pass
  - 公式带宽 1061 Hz；Python 仿真带宽 1061 Hz（偏差 -0.0%）；ngspice 带宽 1061 Hz
    （与 Python 偏差 +0.00%，DC 增益 140.0 dB = 10 MΩ，701 点）
  - 输入折合噪声 1.61 pA rms，占满量程 0.0016%（输出总量 16.15 µV rms：
    Rf 热噪声 16.08 µV 主导，en 0.82 µV，in 1.19 µV）
  - Cin=100 pF 敏感性：带宽 1062 Hz，相位裕度 90.0 度，噪声占满量程 0.0017%
- 案例 3（mA 级）：`runs/case3-milli-sim-20261216-115830/report.json`，verdict=pass
  - 公式带宽 10610 Hz；Python 仿真带宽 10609 Hz（偏差 -0.0%）；ngspice 带宽 10610 Hz
    （与 Python 偏差 +0.00%，DC 增益 60.0 dB = 1 kΩ，701 点）
  - 输入折合噪声 2.65 nA rms，占满量程 0.0003%（输出总量 2.65 µV rms：
    en 2.60 µV 主导，Rf 热噪声 0.51 µV，in 可忽略）
  - Cin=100 pF 敏感性：带宽 10609 Hz，相位裕度 90.0 度，噪声占满量程 0.0003%
- 仿真边界（已写进 `simulate.py` 与每份报告的 `boundaries`）：
  - 理想模型：单极点运放，未含压摆率、输出摆幅、失调温漂、电源抑制
  - 未含寄生参数：走线/焊盘电容电感、Rf/Cf 容差与温度系数、连接器与线缆
  - 白噪声模型：未含 1/f 噪声（数据手册无转角频率），低频段噪声会被低估
  - Cin 为假设值（基线 0，敏感性分析 100 pF），未实测传感器 + 线缆电容
  - 未实际打板：仿真通过不等于实测通过，打板后须以实测电流阶跃与噪声谱复核

## 优化 1：自然语言解析（规则版）✅ 已跑通（2026-12-16）
- 模块：`echem_agent/nl_parse.py`（纯标准库，无第三方依赖；大模型解析未接入，
  `parse_with_llm()` 明确抛 NotImplementedError）
- 单测：`tests/test_nl_parse.py` 18 项 + 选型/体检规则 9 项，`python3 run_tests.py` **27/27 通过**
  （覆盖 nA/uA/mA、kHz/Hz、缺带宽、缺供电、模糊量程、范围取最大值、中文数字、两电极、
  满量程输出电压、完全缺电流、大模型接口未接入）
- 真实 CLI 跑通：`runs/nl-text-20261216-105828/report.json`（`verdict=pass`）
  - 输入：`--text "三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电"`（与案例 1 同等参数）
  - `report.json` 的 `nl_parse` 含原始文本与解析结果
    （`full_scale_current_nA: 100.0`、`target_bandwidth_hz: 1000.0`、`supply: "+-5V"`、
    `sensor: three-electrode`；假设：未写满量程输出电压，默认 1 V）
  - 选型：OPA2134UA/2K5（C87361）+ 10MΩ（C141675）+ 15pF（C91703），带宽 1061 Hz
  - 9 条体检 0 fail，PCB DRC 0 违规，铜线 22 段
  - 导出：`EChemNLText_Gerber` 14,952 字节 + PCB BOM 6,964 字节 + SCH BOM 6,959 字节
  - 工程：`/home/hatch/LCEDA-Pro/projects/EChemNLText/`
- 模糊输入追问（未启动 CLI）：`runs/nl-text-20261216-105824/report.json`
  （`verdict=parse_failed`，退出码 2）
  - 输入：`--text "电流大概几十纳安，带宽1kHz，±5V"` → 追问“电流写得太模糊：几十纳安
    没有确切数字，请给一个满量程值”
- 解析边界（已写进 README 与 `nl_parse.py` 模块说明）：
  - 只认已列出的单位与关键词写法，不理解同义词、口语化表达和复杂句式
  - 带宽/供电/体系/满量程输出电压缺失时用默认值（1kHz、±5V、三电极、1V）并记假设
  - 供电若解析为非 ±5V 会记 warning：v1 生成链路仍按 ±5V 接法画电源符号，单电源接法尚未实现
  - 大模型解析未接入

## 优化 3：扩覆盖面（多运放、多量程、去耦与地划分）✅ 已跑通（2026-12-16）

### 多运放选型表（`selection.py` 的 `OPAMPS`，全部 OFFLINE 库内按 C 编号精确校验）

| 运放 | 器件名（C 编号） | Ib 典型值 | en @1kHz | GBP | AOL 典型值 | 最高供电 |
|---|---|---|---|---|---|---|
| OPA2134 | OPA2134UA/2K5（C87361） | 5 pA | 8 nV/√Hz | 8 MHz | 120 dB | ±18 V |
| TL072 | TL072IDR（C6962） | 65 pA | 18 nV/√Hz | 3 MHz | 106 dB | ±18 V |
| LF353 | LF353DR（C7918） | 50 pA | 25 nV/√Hz（保守值，见下） | 4 MHz | 100 dB | ±18 V |

- 参数来源（均为数据手册典型值，代码注释已注明）：OPA2134 TI SBOS058B；
  TL072 TI SLOS080N Rev.N（Ib 65 pA typ / max 200 pA，en 18 nV/√Hz，GBP 3 MHz，AVD 200 V/mV=106 dB）；
  LF353 TI SNOSBH3F Rev.F（Ib 50 pA typ / max 200 pA，en 特性栏 25 nV/√Hz、交流特性表 @1kHz 为 16 nV/√Hz，
  代码取保守值 25 并注释，GBP 4 MHz typ，AVOL 100 V/mV=100 dB）。
- 候选方向先用 CLI `lib_Device.search` 实测：任务候选的 LMP7721、OPA140/OPA2140、OPA380、ADA4530-1
  在 OFFLINE 库内搜不到精确型号（未入库、不编 C 编号）；AD8606（C459905）、OPA2376（C46316）
  库内存在但最高供电 5.5 V，不适用 ±5 V（10 V）已排除。
- 三款均通过三档门限（偏置失调 <1%、GBP ≥ 目标带宽×100、最高供电 ≥ 设计供电 10 V），
  故自动挑型在三档都挑偏置最小的 OPA2134；OPA2134 被 exclude 时挑 LF353（50 pA < TL072 65 pA）。
- 自动挑型 `select_opamp()`：门限为偏置失调占满量程 <1%、GBP ≥ 目标带宽×100、
  最高供电总电压 ≥ 设计供电；过门者挑偏置最小、并列挑 GBP 最高；挑不到就 `raise ValueError`
  并写明各候选原因，不静默回落 OPA2134；支持 `exclude` 挑备选。
  `select_tia()` 签名默认 `opamp="OPA2134"` 保持向后兼容；`run_case` 在 case 未指定 `opamp` 时用自动挑型。
- TL072 的库符号为分体子件（实测教训，见下“符号教训”）：自动挑型默认只考虑 v1 可放置运放
  （`placeable_only=True`），TL072 在候选里标为不通过（“库符号为分体子件，v1 生成链路暂不支持放置”）；
  仅选型/仿真参考时可用 `placeable_only=False`。

### 多量程切换（`selection.py` 的 `RANGE_TABLE` + `SWITCH_MODELS`，`simulate.py` 的 `switch_impact()`/`evaluate_ranges()`）

| 档 | 满量程 | Rf | Cf | 目标带宽 | 仿真带宽 | 噪声占满量程 | 开关 Ron 误差 | 开关漏电流占比 | 判定 |
|---|---|---|---|---|---|---|---|---|---|
| 100 nA | ±100 nA | 10 MΩ | 15 pF | 1 kHz | 1061 Hz | 0.0016% | 0.0000% | 0.0300% | pass |
| 10 uA | ±10 uA | 100 kΩ | 150 pF | 10 kHz | 10609 Hz | 0.0006% | 0.0025% | 0.0003% | pass |
| 1 mA | ±1 mA | 1 kΩ | 15 nF | 10 kHz | 10609 Hz | 0.0003% | 0.2500% | 0.0000% | pass |

- 开关模型（假设值，数据手册 25°C 典型值，代码注释已注明来源）：主模型 ADG719（ADI Rev.D，
  VDD=5V：Ron 2.5 Ω typ / max 4 Ω，导通/关断漏电流 ±0.01 nA typ）；
  对照模型 TS5A23159（TI SCDS201F/H，V+=5V：Ron 0.9 Ω typ，导通漏电流 0.2 nA typ，
  关断漏电流 2 nA typ / max ±20 nA）。
- 开关影响计算：每档一只开关串联 Rf、共 3 只一次导通一只；Ron 串联进反馈回路计相对误差
  （Ron/Rf，1 mA 档 0.25% 仍 pass）；总漏电流 = 导通漏电流 +（档数-1）× 关断漏电流，
  折合为满量程占比；阈值：Ron 误差 >0.5% warn、>1.0% fail，漏电流占比 >1.0% fail。
- nA 档最敏感：TS5A23159 对照在 100 nA 档漏电流占比 4.2% 判 fail，并给出
  “改用跳线/继电器或更低漏电流开关”的建议（单测已验）；ADG719 三档全 pass。
- 体检新增 `RANGE_SWITCH` 规则：逐档判定带宽/噪声/Ron/漏电流，任一档不达标即 fail 并写明哪一档。

### 去耦与地划分（`run_case.py` 链路新增 C2/C3，`checks.py` 的 `check_ground_decoupling()` 真检查）

- 去耦电容：C2/C3 各 100 nF 0603，CL10B104KB8NNNC（C1591，X7R ±10% 50V，OFFLINE 库精确校验）；
  C2 跨 +5V/GND 靠近 U1 的 V+ 引脚，C3 跨 -5V/GND 靠近 V- 引脚；放置坐标 C2(300,215)、C3(150,140)，
  均纵向（rot90→rot0 校验重试），连线前读回真实引脚坐标再连（复用 C1 的纵向校验逻辑）。
- 网表与 PCB 网表比对已纳入 C2/C3：C2 两端 {+5V, GND}、C3 两端 {-5V, GND}，无极性按网络集合比对。
  电源/地网络纳入自动布线 classes（新增 `PWR` 类：+5V/-5V/GND，线宽 20，优先级 5），
  布线后飞线仍为 0（案例 1：8→0；案例 4：8→0）。
- 距离检查（PCB 器件原点距离代理，阈值 >800 mil warn、>1500 mil fail，报告写明“原点距离代理、非焊盘中心距”）：
  - 案例 4：C2 距 U1 原点 200 mil、 C3 距 U1 原点 182 mil，均 pass
  - 案例 1 回归（终版代码）：C2 距 U1 原点 240 mil、 C3 距 U1 原点 277 mil，均 pass
    （自动布局每次位置略有不同，首轮回归为 158/243 mil，同样 pass）
- 模拟/数字地划分：v1 最小前端无数字部分（无 MCU/ADC、无 DGND 网络），检查结果记 info 并写明适用边界，
  不编造不存在的数字地；后续加入数字部分时须单点接地并复查 DGND 回流。
- 体检新增 `GND_DECOUPLE` 规则：去耦电容存在且 C 编号齐全、接法正确、距离达标才 pass；
  体检总数由 9 条增至 14 条：新增 3 条 RANGE_SWITCH + 4 条 GND_DECOUPLE
  （原 1 条 info 增至 5 条：C2/C3 接法 2 条、地划分 info 1 条、距离 2 条）；
  SCH_DRC 本轮 0 违规记 1 条 pass（原轮 3 条 SHOWDANDLING warn 各记 1 条 info，故少 2 条）；
  其余 5 条（RF_CF_MATCH、NETLIST_TIA、REF_INPUT、BOM_COMPLETE、PCB_DRC）不变。

### 案例 4：10 uA 量程 + LF353 新运放 + 去耦电容 ✅ 已跑通

- 输入：`cases/case4-range-10ua.json`（三电极，满量程 ±10 uA，目标带宽 10 kHz，±5 V，显式指定 `opamp: "LF353"`）
- 实际结果（2026-12-16 12:27 跑通，`runs/case4-range-10ua-20261216-122727/report.json`，verdict=pass，14 条体检 13 pass + 1 info，0 fail）：
  - 选型：LF353DR（C7918）+ RC0603JR-07100KL 100 kΩ（C100048）+ CL10B151KB8NNNC 150 pF（C170148）+
    去耦 CL10B104KB8NNNC（C1591）×2，带宽 10610 Hz ≥ 10000 Hz，偏置失调占满量程 0.0005%
  - 仿真：Python 带宽 10609 Hz（与公式偏差 -0.0%），ngspice 10610 Hz（与 Python 偏差 +0.00%）；
    输入折合噪声 95.96 pA rms，占满量程 0.0010%；Cin=100 pF 时相位裕度 89.9 度
  - 网表：U1 用 LF353 库引脚名（1OUT=OUT、1IN-=IN、1IN+=GND、VCC-=-5V、VCC+=+5V，
    2IN+/2IN-/2OUT 未用标 No-Connect），R1/C1 两端 IN/OUT，C2 {+5V, GND}、C3 {GND, -5V}（引脚互换，集合比对通过）
  - 原理图 DRC 0 违规（strict passed=true）；转 PCB 后飞线 8→0；PCB DRC 0 违规 passed=true，铜线 47 段
  - 去耦距离：C2-U1 200 mil、C3-U1 182 mil，均 ≤800 mil pass
  - 导出：`EChemCase4_Gerber` 16,198 字节（14 个文件，GTL 含真实走线）+ PCB BOM 7,027 字节 + SCH BOM 7,021 字节
    （两份 BOM 均含 LF353/C7918 与 CL10B104/C1591，已由 `_verify_exports` 校验）
  - 工程：`/home/hatch/LCEDA-Pro/projects/EChemCase4/`

### 符号教训：TL072 库符号为分体子件（2026-12-16 实测，勿重蹈）

- 案例 4 初版指定 TL072，跑到未用引脚断言处失败（退出码 1，报告
  `runs/case4-range-10ua-20261216-122108/report.json`，verdict=error）：
  TL072 的库符号是分体子件 `TL072IDR.1`，只含 A 通道 5 引脚（OUT1/IN1-/IN1+/VCC-/VCC+，
  坐标 (240,200)/(160,210)/(160,190)/(200,160)/(200,240)），与 OPA2134 符号几何不同，
  无 +INB/-INB/OUTB 引脚可标 No-Connect。
- 修复：案例 4 改用 LF353——其库符号为单体 8 引脚（`LF353DRG4.1`），引脚坐标与 OPA2134 符号完全一致，
  只是引脚名不同（1OUT/1IN-/1IN+/VCC-/2IN+/2IN-/2OUT/VCC+，2026-12-16 单独探查实测）。
  为此在 `OPAMPS` 表加 `pin_names` 映射（逻辑名 → 库引脚名）与 `placeable_in_v1` 标志；
  `checks.check_netlist()`/`check_ref_input()` 接受引脚名映射比对，`run_case.py` 按映射找未用引脚并在选型后
  对不可放置运放直接报错；TL072 仍保留在选型表（选型/仿真可用），自动挑型默认排除。
- 单测已覆盖：LF353 引脚名映射网表通过、不用映射则必须 fail、TL072 默认不可挑（`placeable_only=False` 时才回候选）。

### 回归（2026-12-16，终版代码重跑，新时间戳目录，不覆盖旧报告）

- 案例 1：`runs/case1-nano-20261216-123349/report.json`，verdict=pass，14 条体检 0 fail；
  选型仍为 OPA2134（自动挑型，偏置失调 0.005%），Gerber 15,998 字节 + 两份 BOM（7,051/7,046 字节），
  PCB DRC 0 违规，铜线 47 段；原验收结论（`runs/case1-nano-20261216-102108/`）一字未动。
- 案例 2：`runs/case2-bad-20261216-123805/report.json`，verdict=fail（符合预期），12 条体检 5 fail，
  同样 5 条失败（RF_CF_MATCH、C1 缺失、+INA 悬空、REF_INPUT、BOM 缺 C 编号），止步未导出，退出码 1；
  首轮重试曾因 GUI 桥接启动抖动（doctor 未连通）失败一次，属环境抖动、与代码无关，重试后正常。
  原验收结论（`runs/case2-bad-20261216-102831/`）一字未动。

### 演示录制重跑（2026-12-16，为录演示视频新跑，结论与原验收一致）

- 案例 1（`--text` 自然语言版）：`runs/nl-text-20261216-124621/report.json`，verdict=pass，
  14 条体检 13 pass + 1 info，OPA2134 + 10 MΩ + 15 pF，带宽 1061 Hz，PCB DRC 0 违规，
  铜线 41 条，Gerber 16,014 字节 + 两份 BOM（7,056/7,051 字节）。
- 案例 3（`--text` 自然语言版）：`runs/nl-text-20261216-131219/report.json`，verdict=pass，
  14 条体检 13 pass + 1 info，OPA2134 + 1 kΩ + 15 nF，带宽 10610 Hz，PCB DRC 0 违规，
  铜线 49 条，Gerber 16,127 字节 + 两份 BOM（7,033/7,028 字节）。首录
  `runs/nl-text-20261216-125431` 报错（`Schematic1.ecfg` 未同步，FileNotFoundError），
  已修 `run_case.py`（60 秒等不到图页文件则重建工程再试一次），重录通过；失败报告保留。
- 案例 2：`runs/case2-bad-20261216-125708/report.json`，verdict=fail（符合预期），
  12 条体检 5 pass/5 fail/1 info/1 warn，`export_blocked=true`，exports 为空。
- 案例 4：`runs/case4-range-10ua-20261216-130156/report.json`，verdict=pass，
  14 条体检 13 pass + 1 info，LF353DR + 100 kΩ + 150 pF，带宽 10610 Hz，
  PCB DRC 0 违规，Gerber 12,071 字节 + 两份 BOM（7,026/7,020 字节）。
- 演示成片：`demo/echem-agent-demo.mp4`，277.3 秒，4 个案例 + 编辑器实景（案例 4 原理图页 P2），
  分段清单见 `demo/README.md`。编辑器实景只含原理图页：PCB 页用 `openDocument` 打不开
  （生产运行 step-20 同样报错），PCB 的证据只用终端与 Gerber/BOM。

### 单测

- `tests/test_selection_ranges.py` 新增 22 项，`python3 run_tests.py` **57/57 通过**
  （规则 9 + 自然语言 18 + 仿真 8 + 选型量程 22；`run_tests.py` 模块列表已同步）；
  覆盖：新运放表/±5V、默认向后兼容、TL072/LF353 选型、自动挑型（nA 挑低偏置、mA 挑 GBP、
  exclude 挑 LF353、带宽/偏置无候选报错、TL072 默认不可挑）、3 档表、ADG719 全 pass、
  nA 漏电流最敏感、TS5A23159 在 100 nA 档 4.2% fail 且建议含继电器/跳线、RANGE_SWITCH 汇总/空 info、
  去耦 ok/缺电容 fail/缺 C 编号 fail、距离阈值 pass/warn/fail 及原点代理措辞、无位置 info、
  LF353 引脚名映射。

### 优化 3 边界（已写进代码注释与报告）

- 开关 Ron/漏电流为数据手册 25°C 典型值假设，非最大值；高温/批次漏电流会显著增大，nA 档尤甚。
- 多量程切换为选型 + 仿真 + 体检评估，开关器件未在原理图/PCB 放置，v1 板仍单档固定 Rf。
- 去耦距离为 PCB 器件原点距离代理，非焊盘中心距；自动布局每次位置略有不同，距离数值以各次报告为准。
- v1 无数字部分，模拟/数字地划分仅 info，未实现 DGND 检查。
- 单电源接法未实现；未实际打板，仿真/DRC 通过不等于实测通过。
- LF353 的 en 取保守值 25 nV/√Hz（交流特性表 @1kHz 为 16 nV/√Hz），已注释。
- OPA2140 等任务候选在 OFFLINE 库内不存在；AD8606/OPA2376 在库但 5.5 V 上限已排除——不是未查，是查过不用。
- TL072 库符号分体，v1 生成链路不放置（见“符号教训”）；如需用 TL072 上板，须另做分体符号接线。

## DeepSeek 接入 ✅ 已真实验证（2026-12-17）

- 状态：**已实现且已真实验证**。报名立项已于 2026-12-17 14:20 通过审核，
  厂商栏填了 9 家计划接入，首家 DeepSeek（模型 deepseek-chat）已验证；
  其余 8 家仍为计划接入、未验证。提交作品时须有可复现的运行记录，
  本节即为 DeepSeek 的验证记录。
- 模块：`echem_agent/llm_parse.py`（新增，纯标准库 urllib，不新增依赖）
  - 调 DeepSeek Chat Completions API（`https://api.deepseek.com/chat/completions`，
    模型 `deepseek-chat`，temperature=0，`response_format: {"type": "json_object"}`）；
    prompt 要求只返回一个 JSON 对象（满量程电流 nA、带宽 Hz、供电、电极数、输出电压 V）。
  - key 优先从环境变量 `DEEPSEEK_API_KEY` 读；无环境变量时走已存凭证的
    调用助手（`~/workspace/custom-connectors/custom.deepseek/bin/deepseek_chat.py`，
    凭证由 dynamic_credentials 换入，连接 custom.deepseek），不写进代码、文件或报告；
    助手不可用时抛 `DeepSeekError`，不调接口、不返回假结果。
  - 模型别名注意：代码里写 `deepseek-chat`，API 实际返回的 model 为
    `deepseek-flash`——`deepseek-chat` 是 2026-07-24 退役的旧别名，
    现由 DeepSeek-V4.1-Flash 承接，按 Flash 价格计费，调用不用改也能跑。
  - 校验：模型返回须为 JSON 对象；满量程电流必填且在 0.001 nA–1e10 nA
    （1 pA–10 A）内，带宽 1 Hz–10 MHz，输出电压 0.01–10 V，供电须匹配
    `+-数字V`/`数字V`，体系只能是 three-/two-electrode；越界/类型错/
    结构不合规都抛 `DeepSeekError`，不静默猜值。满量程电流缺失/null 时
    返回 ok=False 并给追问（与规则版红线一致）。其余字段缺失时用默认值
    并逐条记假设（带宽 1 kHz、供电 ±5V、三电极、输出 1 V）。
  - 返回值与规则版同形（text/ok/params/assumptions/questions/warnings），
    另加 source="deepseek"、model="deepseek-chat"。
  - `nl_parse.parse_with_llm()` 已改为委托给本模块（不再抛 NotImplementedError）；
    助手不可用时抛 `DeepSeekError`（`tests/test_nl_parse.py` 与
    `tests/test_llm_parse.py` 的旧“无 key 报错”单测已同步改写为助手不可用时报错）。
- 入口：`run_case.py` 新增 `--llm deepseek`（只与 `--text` / `--text-file` 联用，
  与案例 JSON 联用时 argparse 直接报错）。`llm_parse.parse_with_fallback()`：
  先走 DeepSeek，失败（无 key、网络错、返回不合规）或返回 ok=False 时明确
  记录回落原因并走规则版；报告 `nl_parse` 里写 `parse_source`（rule/deepseek）
  与 `llm_fallback_reason`，解析失败的报告 verdict 仍为 parse_failed。
- 单测：`tests/test_llm_parse.py` 新增 16 项，全部用 stub 注入，不调真实 API：
  正常返回、带 ```json 代码块的返回、4 项默认值记录、电流缺失追问、非 JSON 报错、
  电流越界报错、体系不合规报错、响应缺 choices 报错、网络失败报错、助手不可用报错、
  `parse_with_llm` 委托、网络失败回落、返回不合规回落、未通过回落、正常不回落、
  规则版直通。`python3 run_tests.py` **73/73 通过**
  （原 57 项 + DeepSeek 16 项；无 key 干跑 `parse_with_fallback(..., llm='deepseek')`
  已验证回落到规则版并给出 100 nA 解析）。
- 真实验证（2026-12-17，已跑通，复现命令）：
  1. 只跑解析，不启动客户端：
     `python3 -c "from echem_agent.llm_parse import parse_with_deepseek; print(parse_with_deepseek('三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电'))"`
     （走已存凭证的调用助手，不用在环境变量里放 key）
     结果 ok=True，params 与规则版一致：100 nA / 1000 Hz / +-5V /
     三电极 / 1.0 V（输出电压为默认假设，模型未写时记假设）；
     本次调用 usage：prompt 111 + completion 43 = 154 tokens，
     API 返回 model 为 `deepseek-flash`。
  2. 全链路实测（启动 EDA 客户端，约 2–3 分钟）：
     `python3 run_case.py --text "三电极体系，测 ±100 nA 的微电流，带宽 1 kHz，±5 V 供电" --llm deepseek`
     报告 `runs/nl-text-20261217-063511/report.json`：
     verdict=pass，`nl_parse.parse_source="deepseek"`、
     `llm_fallback_reason=null`（未回落，DeepSeek 解析全程生效）；
     选型 OPA2134UA/2K5（C87361）+ 10 MΩ（C141675）+ 15 pF（C91703），
     带宽 1061 Hz；14 项检查 13 pass + 1 info（地划分为 info，v1 无数字部分）；
     PCB DRC 0 违规；Gerber 16,148 字节 + PCB BOM 7,055 字节 + SCH BOM 7,051 字节；
     Python 仿真带宽 1061 Hz，输入折合噪声占满量程 0.0016%。
  3. 边界（诚实记录）：本次全链路仿真只跑了 Python 仿真，
     ngspice 交叉验证**未跑**（报告 simulation.method 写
     “python-ac+noise (ngspice 未跑)”，原因是本机未装 ngspice），
     不要写成 ngspice 已验证；如需补，装好 ngspice 后用 `run_sim.py` 重跑。
  4. 回落实测（可选，未做）：去掉已存凭证再跑同一条命令，预期回落到规则版、
     `parse_source="rule"` 且 `llm_fallback_reason` 写明原因；单测里
     网络失败/返回不合规的回落路径已覆盖（stub 注入）。
- 边界：DeepSeek 解析只负责把自由文本转成结构化参数，下游选型/体检/仿真/
  生成链路不变；模型幻觉由范围校验兜底，但校验拦不住“数值在合理范围内
  却是错的”这种情况（例如把 100 nA 听成 100 uA），关键参数仍建议人工核对
  报告里的 params 再跑全链路；key 的余额与调用费用由 DeepSeek 账号侧承担，
  本项目不记录 key、不代管余额。
- 原案例结论未动：案例 1/2/3/4 的验收结论、单测 57 项原有部分均未改动，
  本节只新增 DeepSeek 前置实现一节。
