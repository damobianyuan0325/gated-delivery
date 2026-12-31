---
name: gated-delivery
metadata:
  version: "3.3.0"
description: 为软件实现、缺陷修复和性能改动建立可重复的验证路径，按真实行为完成交付。也用于项目维护巡检。只读调查与简单可逆编辑按实际风险处理。
---

# 验证驱动交付

小而可逆的改动，找准改动点，直接做完并从用户入口验证。只读任务只交付事实与未证项。沿用项目记录，工具按需选用。

1. **先定结果。** 复用项目的取舍原则，明确用户要得到什么、哪个结果不能变差。跨模块先查输入、交接、失败状态和独立预期。能查实的先查，关键取舍或授权未决只暂停依赖部分。
2. **有分歧先验证。** 对影响方案的假设，用真实样本做最小可逆试验。保护项优先，证据不足就保留原方案。
3. **先跑通主流程。** 用实际代码和环境验证最短路径，再按依赖和风险补齐必做项。只把阻断交付或破坏保护的发现纳入本轮，其他留待办。独立工作可并行，共享写入先认领再串行。
4. **交付后能复查。** 保留缺陷原错和正常对照。按最终改动复验全部必做结果，说明证据层级和缺口。超时先查原任务，停止没有新证据的重复。复发先查为何漏检，把可判定的规则放到最早能拦住它的检查里。

合入、安装、外发与生产操作各自遵循授权。自动检查只证明其实际断言。

## 按当前任务查阅

| 需要解决的问题 | 参考 |
| --- | --- |
| 找入口、准备环境或复用一次验收 | [项目验证入口](references/harness.md) |
| 多模块、关键取舍或既有能力复用 | [需求澄清与复用](references/requirements-and-reuse.md) |
| 修复轮次、交接与续做 | [交付控制](references/delivery-control.md) · [多轮复验](references/recheck.md) |
| 并行任务与统一合入 | [认领与复核](references/handoff.md) |
| 同类漏检、评估技能改动 | [复盘](references/failure-and-recheck.md) · [匿名对照](references/blind-evaluation.md) |
| 性能对照或故障重放 | [交替测量](references/performance.md) · [隔离重放](references/fault-replay.md) |
| 证据层级、独立评审或验收覆盖 | [验收与证据](references/acceptance-evidence.md) |
| 按需、定时、PR 或发布后巡检 | [维护巡检](references/maintenance-review.md) |
| 外部来源、回退或外发诊断 | [外部证据](references/external-evidence.md) |
| 页面、代理、时间与标签 | [Web 与时间](references/web-and-time.md) |
| SQL、事务、缓存、锁与大 JSON | [持久化与 SQL](references/storage-and-sql.md) |
| 队列、持续容量、补发及退出清理 | [异步运行](references/async-runtime.md) |
| 复制、发布、进程与恢复 | [发布与恢复](references/release-and-recovery.md) |
| 资金、资源额度与正式运行身份 | [策略与资金](references/strategy-and-funds.md) |
| 网络/RPC 超时、能力与备用路径 | [网络诊断](references/network-rpc-diagnosis.md) |

详细任务可摘取 [交付账本](assets/gate-plan.md) 和 [项目工作约定](assets/project-harness.md)。需要结构化凭据时按 [JSON 示例](assets/delivery-plan.example.json) 调用 [执行器](scripts/run_check.py) 和 [核验器](scripts/check_delivery.py)。计划里的命令是数据，实际执行以调用方明确授权的命令为准。

[设计原则](references/design-principles.md) · [版本记录](CHANGELOG.md)
