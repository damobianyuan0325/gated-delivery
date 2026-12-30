# 性能对照

只有在交付需要证明提速时使用。先固定工作量、环境、两个修订、最低有效改善幅度和不能变差的结果。功能仍由[真实入口](harness.md)验收。时间更短却漏算数据的候选应拦下。

用同一套测量方法，按基线 A、候选 B、候选 B、基线 A 顺序执行。每轮分别比较前两次和后两次，减轻先后顺序偏差。冷启动和预热后各用独立文件，每次都按同一条件准备。事先约定轮数，保存全量原始记录，包括慢样本和失败。失败或测量中断时保留原因，不能补一个快样本顶替。

## 只读比较

从技能目录运行 `python3 scripts/compare_performance.py RUNS.json`。输入文件最大 1 MiB，下面的示例用临时文件演示两轮模拟数据，不执行项目基准。

```sh
python3 - <<'PY'
import json, subprocess, sys, tempfile
from pathlib import Path

plan = dict(baseline='old', candidate='new', rounds=2, min_gain_pct=10,
            min_correct=100, max_peak_kib=8192, runs=[])
for seq, revision in enumerate(['old', 'new', 'new', 'old'] * 2, 1):
    plan['runs'].append(dict(seq=seq, revision=revision, workload='batch-7',
        environment='host-1', cache='warm', items=100, correct=100,
        elapsed_us=1000 if revision == 'old' else 850, peak_kib=6000))
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'runs.json'
    path.write_text(json.dumps(plan), encoding='utf-8')
    subprocess.run([sys.executable, 'scripts/compare_performance.py', path], check=True)
PY
```

- `workload` 绑定输入批次和验证口径，`environment` 绑定机器、依赖和运行参数。每次按实际顺序编号 `seq`，记录真实修订、缓存状态 `cold` 或 `warm`、相同的输入总数 `items` 以及按独立标准判对的 `correct` 数量。
- 数量、耗时（微秒）、峰值内存（KiB）和目标降幅（1 至 99 的整数百分比）均为整数。至少两轮。计划外轮次、顺序错误、混用条件、缺失或无效字段会返回 `invalid`，退出码 2。
- 两版都须达到最低正确数，候选在每对中都不能少算且峰值内存不得超过预算。违反时返回 `blocked`。质量和预算合格但有任何一对耗时降幅不足时返回 `inconclusive`。二者退出码均为 1，可用输出里的序号回查原样本。
- 每对都达标才返回 `stable_gain`，退出码 0。该结果仅描述本组观测。工具无法鉴别原始记录的真实性、识别被删后重新编号的样本或证明统计显著性。涉及特定错误、尾延迟或总成本时，另核对应约束，不能用汇总正确数和单项耗时替代。
