# heatclock 🌡️⏰

**用 5 分钟温度日志，预测手机多久降频。**
**Predict when your phone will thermally throttle, from a few minutes of temperature log.**

手机测评都报「最高温度」，但真正决定游戏体验的是另一件事：**它还在往哪走、多久撞上温控墙**。一台 12 分钟到 43°C 就降帧的手机，和一台平衡温度只有 41°C、永远不降帧的手机，最高温可能只差 2 度，体验天差地别。

heatclock 把你的温度日志拟合成物理发热曲线（牛顿加热定律），回答三个问题：

1. **平衡温度是多少**——这个负载下它最终会烫到哪；
2. **多久撞墙**——几分钟后到达降频阈值（默认 43°C，可调）；
3. **散热背夹/限帧/拔充电线到底值不值**——`compare` 两份日志，或 `--what-if` 模拟少 20% 发热。

Reviews report peak temperature. What actually decides a gaming session is where the temperature is *heading* and *when it hits the throttle wall*. heatclock fits Newton's heating law to your log and predicts equilibrium temperature, time-to-throttle, and whether a cooler / fps cap / unplugging is worth it.

## 原理 / How it works

```
T(t) = T_eq + A · exp(-t / tau)
```

- `T_eq` 平衡温度：当前负载下最终稳定的温度；
- `tau` 热时间常数：走完 63% 温升要多久（机身热容与散热共同决定）；
- 给定 tau 后模型对 `(T_eq, A)` 是线性的，所以对 tau 做网格搜索 + 精确最小二乘，纯标准库、零依赖。

报告附带拟合质量（R²、RMSE、置信度）。日志太短、负载不稳（切菜单、加载、边充边玩状态变化）时它会直说置信度低，不装精确。

## 用法 / Usage

```bash
pip install git+https://github.com/Likjjau/heatclock.git
# or run from source: PYTHONPATH=src python -m heatclock.cli

heatclock analyze game.csv
heatclock analyze game.csv --threshold 44 --what-if 0.85 --what-if 0.7
heatclock compare bare.csv cooler.csv
heatclock analyze game.csv --json      # machine-readable
heatclock analyze game.csv --markdown  # paste into a review / forum post
```

示例输出 / Example:

```
== demo_bare.csv ==
log: 181 samples over 15.0 min, 31.9°C -> 44.4°C (max 44.4°C)
temp curve: ▁▁▁▁▂▂▂▃▃▃▃▃▄▄▄▄▅▅▅▅▆▆▆▆▆▆▆▆▇▇▇▇▇▇▇▇████████████
equilibrium (where it is heading): 47.8°C
thermal time constant tau: 9.7 min (~63% of the way there in one tau)
fit quality: R²=0.998, RMSE=0.14°C, confidence=high
reaches 43°C at ~11.7 min into the session
predicted temperature: 10min=42.1°C  30min=47.0°C  60min=47.7°C  120min=47.8°C
throttling detected: FPS 119 -> 97 (-18%) starting ~14.3 min at 44.0°C
```

没有日志？先跑演示数据 / No log handy? Generate the demo:

```bash
python examples/make_demo.py
heatclock compare demo_bare.csv demo_cooler.csv
```

## 日志从哪来 / Getting a log

任何能导出 CSV 的温度记录都行，列名自动识别（中英文均可）：

| 列 | 识别的名字 |
|---|---|
| 时间 | `time` `timestamp` `elapsed_s` `时间` …（秒 / epoch / 时钟时间） |
| 温度 | `temp` `battery_temp` `soc_temp` `电池温度` …（°C，或安卓的 0.1°C 单位如 435） |
| 帧率（可选） | `fps` `帧率` |
| 功耗（可选） | `power_w` `功耗` |

来源举例：Scene、PerfDog、电池记录类 App 的导出，或 `adb shell dumpsys battery` 循环采样自己记。建议：同一场景稳态跑 5–15 分钟（别切菜单），采样间隔 1–10 秒。

## `--what-if` 怎么读 / Reading what-if

`--what-if 0.8` = 「发热少 20% 会怎样」。平衡温升与发热功率成正比，所以 `T_eq' = 室温 + (T_eq - 室温) × 0.8`，tau 不变。这是**比较选项的估算**，不是承诺：0.8 这个数要你自己估或测（比如限帧 120→60 大约少多少功耗，看功耗列）。想知道散热背夹的真实效果，用 `compare` 实测两份日志，别靠猜。

## 局限 / Limitations

- 单热容模型：真实手机是多层热结构（SoC→均热板→机身→空气），长时预测是近似；
- 负载必须大致稳态，场景切换会弯曲线（置信度会降，报告会说）；
- 阈值因机型/传感器位置而异，43°C 是电池温度的常见降频点，SoC 温度请自设 `--threshold`；
- 预测的是温度，不是帧率；帧率估计来自日志内 FPS-温度趋势的外推，仅供参考。

## 开发 / Development

```bash
PYTHONPATH=src python -m pytest tests/ -q
```

MIT License © 2026 Lik
