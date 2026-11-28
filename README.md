# 鼠标练习

委托截图分析和本地 Agent 演示见 [Agent 运行说明](AGENT.md)。

双击 `Start-Mouse-Trainer.cmd` 打开窗口，点击「开始 / 继续」。每轮显示 100 个随机位置的静止小球，每个球限一次点击，窗口按收到的点击坐标计数。Esc 或「暂停」可停止当前练习。切出练习窗口也会自动暂停，回到窗口后可点击「开始 / 继续」。

## Alt / F 键鼠练习

双击 `Start-Keyboard-Practice.cmd`。选择一个场景，点击「开始 / 重试」。窗口底部记录实际收到的 Alt、F 和目标点击次数。「人物无 F 交互提示」会持续等待，可点暂停结束。按 Esc、点击暂停或切出窗口，会停止操作并释放工具按住的键。这些场景使用本地练习窗口的按钮和提示。

## 环境和鼠标验收

项目环境位于 `E:\Anaconda\Anaconda3\envs\mouse-trainer`。训练和识别需要 RTX 4060 上的 CUDA。首次训练或重新验收时，在 PowerShell 中运行以下命令。

```powershell
Set-Location -LiteralPath 'E:\game tool'
$mouseConda = 'E:\Anaconda\Anaconda3\Scripts\conda.exe'
$mouseEnv = 'E:\Anaconda\Anaconda3\envs\mouse-trainer'
& $mouseConda run --no-capture-output --prefix $mouseEnv python -B -s -E locator.py verify
& $mouseConda run --no-capture-output --prefix $mouseEnv python -B -s -E locator.py train
& $mouseConda run --no-capture-output --prefix $mouseEnv python -B -s -E mouse_trainer.py --benchmark
& $mouseConda run --no-capture-output --prefix $mouseEnv python -B -s -E mouse_trainer.py --benchmark --baseline
& $mouseConda run --no-capture-output --prefix $mouseEnv python -B -s -E verify_keyboard.py
```

验收时让练习窗口保持在前台。模型保存在 `artifacts/ball_locator.pt`，模型和颜色定位基线的验收记录分别保存在 `artifacts/practice.json` 和 `artifacts/baseline.json`。两项验收默认使用相同顺序的目标。点空或 2 秒内没点中均计为失败。键鼠测试的原生输入记录保存在 `artifacts/keyboard-verification.json`。
