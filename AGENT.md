# 星铁日常截图分析和本地 Agent 练习

双击 `Start-Local-Agent.cmd`，选一个起始页面，点「开始」。工具会截图、识别状态、点击本地练习窗口，再截图确认结果。可以用 `Esc`、暂停按钮或切换窗口停止。星铁实机界面通过保存的无损 PNG 截图输入分析入口，原生键鼠输入仅绑定本地 Tkinter 练习窗口。

## 四层模块结构

- **观察层（`observer.py`）**：两阶段客观页面路由 + 分支精定位（支持 `delegation`、`hsr_delegation_sim`、`daily_training` 三个观察 profile），不耦合业务状态跳转。
- **决策层（`policy.py`）**：声明式 `WorkflowSpec` 状态机，内置 `legacy`（旧 4 步委托）、`hsr_delegation`（新版持续委托）、`hsr_sim`（大世界 `Alt`/`F` 入场 + 新版委托全链路）与 `daily_training`（星际和平指南 · 每日实训多步自环）。
- **工具执行层（`executor.py` + `practice_input.py`）**：通过 `InputBackend` 协议分离真实 Win32 前台后端（`PracticeWindowInput`，保持 `GetForegroundWindow` 与 `owns_point` 强校验不变）与沙箱无头仿真后端（`SimulatedInputBackend`），由非阻塞步进器 `ActionExecutor` 统一驱动光标观察、左 `Alt` 显光标、`F` 交互与安全释放按键。严禁合成 `VK_ESCAPE`。
- **结果验证层（`verifier.py`）**：集合后继状态校验、动作上限控制、同框无进展 MAD 熔断，以及结构化 `trace.json` 报告。

## PowerShell 运行方式

```powershell
Set-Location -LiteralPath 'E:\game tool'
$agentConda = 'E:\Anaconda\Anaconda3\Scripts\conda.exe'
$agentEnv = 'E:\Anaconda\Anaconda3\envs\mouse-trainer'

# 1. 离线单图 / 目录分析（--workflow 支持 delegation / hsr_delegation / hsr_sim / daily_training）
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E gui_agent.py inspect 'E:\game tool\picture' --compare
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E gui_agent.py inspect 'E:\game tool\picture' --workflow daily_training

# 2. 留出集批量验收（自动读取 cases.json 中的可选 workflow 字段，缺省 delegation）
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E gui_agent.py evaluate 'E:\game tool\game_screenshots\holdout\cases.json'

# 3. 合成测试集生成（--workflow 支持 legacy / daily_training）
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E gui_agent.py fixtures --workflow daily_training --seed 20261127

# 4. 本地闭环演示与双轨基准（--workflow 支持 legacy / hsr_sim / daily_training）
# 4a. 真实前台窗口原生键鼠基准（需练习窗口处于真实交互桌面前台）
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E gui_agent.py demo --workflow legacy --benchmark
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E gui_agent.py demo --workflow hsr_sim --benchmark
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E gui_agent.py demo --workflow daily_training --benchmark

# 4b. 沙箱无头真 VLM 闭环基准（使用真实 CUDA LocalVision + 内存靶场，不依赖前台焦点）
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E gui_agent.py demo --workflow hsr_sim --headless-benchmark

# 5. 纯内存四层契约与 10 场景执行器虚拟时钟自检
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E verify_architecture.py
```

在宿主机真实桌面可直接双击 `Run-Foreground-Benchmarks.cmd`，依次在前台跑完键鼠（10 场景）、100 球及 3 套 `demo --benchmark` 并把全部 JSON 报告写入 `artifacts\foreground-suite\`。

## 实图标注工具（生成 `cases.json`）

双击 `Start-Label-Cases.cmd`（默认委托 `delegation`），或命令行按任务指定 `--workflow`：

```powershell
# 标注委托实图
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E label_cases.py 'E:\game tool\game_screenshots\holdout'

# 标注每日实训实图（自动写入 "workflow": "daily_training"）
& $agentConda run --no-capture-output --prefix $agentEnv python -X utf8 -B -s -E label_cases.py 'E:\game tool\game_screenshots\daily_holdout' --workflow daily_training
```

支持数字键 `1–6` 选状态、鼠标左键拖框（自动换算原图像素坐标）、`A/D` 切图、`C` 清空框、`S` 保存。

## 怎么看结果

视觉模型回答「当前是什么页面、按钮在哪」。`Policy` 根据观察结果决定允许的动作与期望后继集合。`Executor` 在焦点与按键保护下发送输入。`Verifier` 用新截图核对状态转移并写出 `trace.json`（含 `workflow`、`execution_mode`、`cursor_mode`、`used_alt` 等审计字段）。

实机评估 `cases.json` 格式示例（委托省略 `workflow` 字段，每日实训包含 `"workflow": "daily_training"`）：

```json
{
  "kind": "game",
  "workflow": "daily_training",
  "cases": [
    {"image": "01.png", "state": "card_claimable", "box": [438, 1147, 686, 1219]},
    {"image": "02.png", "state": "daily_completed", "box": null}
  ]
}
```

- 委托状态集：`entry`、`claimable`、`reward`、`dispatch`、`in_progress`、`unknown`。
- 每日实训状态集：`entry`、`card_claimable`、`chest_claimable`、`reward`、`daily_completed`、`unknown`。

运行时使用 Conda 环境内的 llama.cpp CUDA 版和 Qwen2.5-VL-3B 的 Q4_K_M 权重，推理服务只监听本机 `127.0.0.1`。验收报告里的显存峰值是采样到的整张显卡总占用。
