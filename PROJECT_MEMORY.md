# 星铁委托与本地 Agent 项目交接

最后核对于 2026-11-28，中国标准时间。项目根目录为 `E:\game tool`。本文记录已验证的工作、关键踩坑教训、实现取舍和接续任务。启动命令和标注格式详见 [AGENT.md](AGENT.md)。

## 项目目标与当前进度

用户希望用《崩坏：星穹铁道》的重复日常作为练习题，**边做项目边学习多模态推理、结构化输出和 Agent 开发（每次变更需讲清属于观察、决策、工具执行还是结果验证）**。当前已完成**四层解耦架构**、**新版星铁持续委托全链路仿真（含大世界 `Alt` 显光标与 `F` 交互）**、第 2 个日常任务**「星际和平指南 · 每日实训」的开放真机校准、21 张独立实图留出集 round1 归档与通用机制升级后 100% 终验通关（`21/21` 状态、`11/11` 按钮、`0` 误报）**，并已通过 `exebox` 沙箱无头真 VLM 闭环与宿主机真实桌面 5 项原生 Win32 前台物理键鼠终验。

- **新版星铁委托真实路径**：`entry（手机主菜单点右上「委托」） → claimable（委托页右下点黄色「领取奖励」） → reward（「获得物品」结算弹窗点底部「点击空白处关闭」） → in_progress（自动重置为 0/30小时继续派遣）`。大世界默认隐藏光标（按住左 `Alt` 显光标点左上菜单图标，或靠近交互物短按 `F`）。
- **每日实训真实路径**：`entry（手机主菜单点「指南」） → card_claimable（最左侧黄底「领取」卡片） ↔ reward（「获得物品」弹窗） → chest_claimable（顶部 100–500 实心金底 + 右上红点 `!` 活跃度礼盒） ↔ reward → daily_completed（500 活跃度全部领完，卡片显示「本日活跃度已满」，礼盒均为白底橙色对勾 ✓ 且无红点）`。
- **安全与沙箱双轨边界**：
  - 原生 Win32 键鼠输入（`practice_input.py`）**保持 100% 不变且只绑定自建练习窗口**（严格保持 `GetForegroundWindow() == self.window` 与 `owns_point(x, y)` 双重校验，严禁合成 `VK_ESCAPE`，严禁向真实游戏发送任何输入）。
  - 通过 `InputBackend` 协议解耦真实前台模式（`--benchmark`，绑定 `PracticeWindowInput`）与沙箱无头真 VLM 闭环模式（`--headless-benchmark`，绑定真实 CUDA `LocalVision` + `SimulatedInputBackend`），双轨均已实测全绿。

## 已完成的工作与验收

| 阶段 | 完成情况 |
| --- | --- |
| 纯内存四层架构与执行器契约 | [verify_architecture.py](verify_architecture.py) **全绿**：覆盖向后兼容导出、全部 8 套视觉 JSON Schema 顶层属性数 `≤ 3`（含 `DAILY_CARD_SCHEMA.button_texts.maxLength = 48`）、`28px` 网格与 `≥ 1024×28²` 缩放守恒、实心金底+红点礼盒核验与黄底按钮填色核验、4 套 `Policy` 状态表、`RunVerifier` 集合后继/动作预算/同框 MAD 熔断、`ActionExecutor` 虚拟时钟 **10 类光标/Alt/F/失焦/急停场景**，以及 `hsr_sim` / `daily_training` 陷阱与 `label_cases` 清单单测。 |
| 委托视觉推理（自建与实图零回退） | RTX 4060 运行预训练 Qwen2.5-VL-3B（Q4_K_M）。每日实训终验冻结后复测：**20 张独立自建留出集 20/20 状态、13/13 按钮、0 误报**（中位 `1758.35 ms`，峰值 `5007 MiB`）；**23 张独立实图留出集 23/23 状态、11/11 按钮、0 误报**（中位 `2567.3 ms`，峰值 `5472 MiB`，零回退）。 |
| 新版星铁委托全链路仿真（`hsr_sim`） | 16:10（`1760×1100`）仿真器覆盖大世界 `Alt` 显光标、大世界 `F` 交互、主菜单 `3×3` 密集邻格（真实触发 `refine_small_box`）、委托页橙色 `进行中`/`变更委托` 干扰、「获得物品」中部道具陷阱及 `规则说明` 阻挡弹窗。**无头真 VLM 闭环 6/6 + 2 安全项全绿**（峰值 `5004 MiB`）；**真实 Win32 前台物理键鼠闭环 6/6 + 2 安全项全绿**（`alt_reveal` / `tap_f` / 持 Alt 失焦释放全实测通过，`all_keys_released: true`，峰值 `5405 MiB`）。 |
| 每日实训（Batch 3A + Batch 3B `round1 → 终验` 全绿收官） | **开放校准**：基于 `picture_daily/`（3 张）与 `picture/`（10 张）完成真机礼盒核验后全绿；**首轮冻结盲测（已归档至 `real-daily-holdout-evaluation-round1/`）**：21 张真机独立留出集获 **21/21 状态、10/11 按钮、0 误报**（中位 `3935.7 ms`、均值 `4299.7 ms`、`daily_completed` `5714.2 ms`，外部诊断确认每日实训本页与结算弹窗全中，唯一 1 处失手为手机主菜单全屏 2× 缩放下「指南」偏高落到「短信」，且满活跃度页出现 `button_texts` 复读）。**观察层两项通用升级（全程未读取任何 `daily_holdout` 单图）**：升级 A 在 `main_menu` 分支引入右侧面板高清裁剪（`x: 0.58W–0.98W, y: 0.18H–0.96H`）+ 紧裁剪单格文字核验（无邻格串读）+ 3×3 邻域回退定位；升级 B 在 `DAILY_CARD_SCHEMA` 启用 `button_texts.maxLength = 48` 与 4 按钮上限。**冻结终验全部全绿**：`picture_daily/` **3/3**、`picture/` **10/10**、20 张合成留出集 **20/20 状态 / 14/14 按钮 / 0 误报**（中位 `4934.05 ms`，峰值 `5913 MiB`）、无头闭环 **5/5 + 2 安全项**（峰值 `5462 MiB`）、**21 张真实留出集 21/21 状态 / 11/11 按钮 / 0 误报（`passed: true`）**（中位 `5082.5 ms`、均值 `4371.7 ms`、峰值 `5482 MiB`；`daily_completed` 耗时 `5714.2 → 5140.9 ms`、`unknown` 峰值 `5888.4 → 5202.7 ms`）。 |
| 宿主机真实前台物理键鼠终验（Part B，[Run-Foreground-Benchmarks.cmd](Run-Foreground-Benchmarks.cmd)） | **全部 5 项一次性全绿（`PASS`）**：① 原生 `Alt`/`F`/失焦 **10/10** 全过；② 100 球原生点击 **100/100**（0 失误，中位 `85.1 ms`）；③ 前台 `legacy` **10/10 + 2 安全项全绿**（峰值 `5353 MiB`）；④ 前台 `hsr_sim` **6/6 + 2 安全项全绿**（峰值 `5405 MiB`）；⑤ 前台 `daily_training` **5/5 + 2 安全项全绿**（峰值 `5423 MiB`），全量 `keys_released: true`。 |

核心验收产物：[总验收报告](artifacts/agent-verification.json)、[每日实训 21 张实图终验](artifacts/real-daily-holdout-evaluation/evaluation.json)、[每日实训 21 张实图首轮盲测归档](artifacts/real-daily-holdout-evaluation-round1/evaluation.json)、[每日实训开放真机回归](artifacts/daily-debug-v2/summary.json)、[每日实训合成集终验](artifacts/final-eval-synthetic-daily/evaluation.json)、[委托实图留出零回退终验](artifacts/final-reg-real-delegation/evaluation.json)、[委托自建终验](artifacts/final-reg-synthetic-delegation/evaluation.json)、[无头 daily_training](artifacts/final-headless-daily/demo-evaluation.json)、[无头 hsr_sim](artifacts/final-headless-hsr-sim/demo-evaluation.json)、[无头 legacy](artifacts/final-headless-legacy/demo-evaluation.json)、[前台键鼠终验](artifacts/foreground-suite/keyboard-verification.json)、[前台 100 球终验](artifacts/foreground-suite/mouse-regression.json)、[前台 legacy 终验](artifacts/foreground-suite/demo-legacy/demo-evaluation.json)、[前台 hsr_sim 终验](artifacts/foreground-suite/demo-hsr-sim/demo-evaluation.json)、[前台 daily_training 终验](artifacts/foreground-suite/demo-daily/demo-evaluation.json)。

## 环境、数据集目录与运行入口

- **硬件与环境**：Windows，NVIDIA GeForce RTX 4060 Laptop GPU（约 8 GiB 显存，实测整卡峰值约 5.0–6.0 GiB）。Conda 位于 `E:\Anaconda\Anaconda3\Scripts\conda.exe`，环境为 `E:\Anaconda\Anaconda3\envs\mouse-trainer`。Python 3.12，PyTorch `2.11.0+cu128`，球心模型 `artifacts/ball_locator.pt`。
- **本地视觉运行时**：Conda 环境 `share\local-gui-agent` 下 `llama-server.exe`（llama.cpp `b12751` CUDA 12.4）+ `Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf` + `mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf`，仅绑定 `127.0.0.1` 随机端口并启用临时 Bearer Key。
- **数据集防泄露约定**：
  - `picture/`（10 张）与 `picture_daily/`（3 张，含 `9_18_33`、`9_18_58`、`9_19_12`）：真机开放调试集，允许用于错例分析与校准。
  - `game_screenshots/holdout/`（委托 23 张）与 `game_screenshots/daily_holdout/`（每日实训 21 张）：真机独立留出集，严禁打开单图调参，仅允许 `evaluate` 读取汇总指标。
  - **隐私提醒**：真实截图含游戏 `UID`，公开仓库前须排除 `picture/`、`picture_daily/`、`game_screenshots/` 与实图 `artifacts/`。

## 代码地图与核心工程经验

| 文件 | 所属层 / 职责 |
| --- | --- |
| `observer.py` | **观察层**：两阶段客观路由 + `delegation` / `hsr_delegation_sim` / `daily_training` 三套观察管线，所有 Schema 顶层属性 `≤ 3`，所有送入图像满足 `≥ 1024×28²` 且 `28px` 网格对齐；每日实训含主菜单右侧面板高清裁剪与紧裁剪单格文字核验（`_locate_and_verify_guide_tile` / `_verify_single_menu_tile`）、`DAILY_CARD_SCHEMA.button_texts` `maxLength = 48` 复读阻断、按钮实心黄底核验（`_has_yellow_button_fill`）、礼盒实心金底+红点角标核验（`_is_claimable_chest_visual`）及进度条红点回退定位（`_find_leftmost_bar_red_badge`）。 |
| `policy.py` | **决策层**：声明式 `WorkflowSpec`（`legacy` / `hsr_delegation` / `hsr_sim` / `daily_training`）与纯函数 `decide()`，按工作流动态推导 `suggested_action` 与期望后继状态集。 |
| `executor.py` | **工具执行层**：`InputBackend` 协议、`SimulatedInputBackend`、非阻塞步进 `ActionExecutor`（光标观察/左 `Alt` 显光标/`F` 交互/按键释放）、`configure_gui_process` 与 `install_alt_menu_guard`。 |
| `verifier.py` | **结果验证层**：集合后继校验、动作预算、同框无进展 MAD（`< 24 px` 且 `MAD < 2.0`）熔断，统一 `trace.json` 报告。 |
| `hsr_simulator.py`、`daily_simulator.py` | 纯内存 16:10 仿真靶场（不含 Tkinter/MSS），分别还原新版委托 6 态 5 陷阱与每日实训多步自环及 20 张合成测试集。 |
| `gui_agent.py`、`agent_demo.py` | CLI 与向后兼容导出门面、`DemoWindow`（真实 Win32 前台视图）与 `--headless-benchmark` 无头真 VLM 闭环调度。 |
| `label_cases.py`、`Run-Foreground-Benchmarks.cmd` | 支持 `--workflow` 的本地拖框标注工具，以及宿主机真实桌面一键 5 项前台验收脚本。 |
| `local_vision.py`、`practice_input.py`、`keyboard_practice.py`、`locator.py`、`mouse_trainer.py` | 底层推理服务、原生 Win32 强校验输入、键鼠与小球基线（保持不变）。 |

**关键工程经验（避免回退踩坑）：**
1. **3B 模型单次 Schema 严格 `≤ 3` 字段、先抄文字再判别并加长度封顶**：避免长提示词和诱导示例；对 `button_texts` 等开放抄写字段在 JSON Schema 中加 `maxLength: 48`（`llama-server b12751` 原生按 Unicode 字符数强制生效），从语法层杜绝「本日活跃度已满」页面上的复读截断。
2. **「定位」与「文字核验」的裁剪视野分离**：在手机主菜单等密集网格上，先用大视野右侧面板裁剪（`x: 0.58W–0.98W, y: 0.18H–0.96H`）避免左侧立绘稀释分辨率；单格 OCR 核验必须用紧垫边（`~0.25×` 宽高），防止把上方「合成/短信」拉入视野造成串读；仅当紧裁剪核验不符时，再展开 `3×3` 邻域避开错格重定位并再次紧裁剪核验。
3. **真机已领礼盒 vs 待领礼盒的客观区分**：真机已领节点是「白底圆圈 + 橙色对勾 ✓（约 32% 暖色但无红点角标、白底占比 66%）」；待领节点是「实心金底（≥56%）+ 黑色礼盒 + 右上角高饱和红色 `!` 角标」。单靠暖色阈值会误报，必须用实心金底 + 低白底 + 右上角红点联合核验。
4. **所有送入 `vision.complete` 的图像对齐 `≥ 1024×28²` 与 `28` 倍数**：防止 `llama-server` 内部暗中缩放导致坐标越界。
5. **跨任务路由严格正交隔离**：`delegation` 与 `daily_training` 共享无诱导 Stage 1，由 Python 侧白/黑名单分流，保持 `_observe_delegation` 零改动，确保 23 张委托实图留出集稳定 23/23 + 11/11 零回退。

## 下一次对话从这里继续

1. **可选：宿主机刷新前台报告**：本次两项观察层通用升级已更新 [observer.py](observer.py) 且全部离线/留出/无头闭环均已 100% 全绿；若希望同步刷新 `artifacts/foreground-suite/demo-daily/`，在宿主机真实桌面再次双击运行 [Run-Foreground-Benchmarks.cmd](Run-Foreground-Benchmarks.cmd) 即可。
2. **多日常串联与后续扩展**：`委托`（23/23 + 11/11）与 `每日实训`（21/21 + 11/11）双真实任务均已闭环收官，下一步可在 `Policy` 之上增加轻量 `RoutineScheduler` 串联「先委托、再每日实训」多任务队列，或继续扩充第 3 个日常流程。
