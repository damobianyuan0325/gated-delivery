---
name: gated-delivery
metadata:
  version: "3.2.0"
description: 为软件实现、缺陷修复和性能改动建立可重复的验证路径，按真实行为完成交付。也用于项目维护巡检。只读调查与简单可逆编辑按实际风险处理。
---

# 验证驱动交付

先确定用户可观察的结果，再用项目的正常入口交付和验证。小而可逆且目标清楚时，确认改动点和一个直接检查即可动手。其他情形按影响拆解。

1. **确定本轮交付。** 找到真实入口和终点，写清必做、后续及不可违反的边界。跨模块、需求不清或难恢复时，先查每段的输入、依赖、交接和关键失败，再定可独立核对的验收预期。复用现有记录。能从源码、样本或可逆试验得到的事实先核实，关键业务或授权未决只阻断依赖它的部分。
2. **准备反馈。** 核对正在运行的源码或构建、命令与测试输入。使用已有检查和隔离数据，先确认关键入口可用。缺陷留原失败，性能变更取可比基线。前置受阻就暂停依赖它的动作，继续独立工作。
3. **先走通核心。** 接好最小完整路径并保护权限、数据和副作用。通过真实入口核对结果，再按价值、风险和依赖补齐剩余必做。新发现只有阻断已约定结果或触及关键保护才进入本轮，其余记现有待办。
4. **验收与收尾。** [多轮复验](references/recheck.md)先核原始范围和上轮缺口，有独立计划原件时带基线核验。用最终改动复跑关键行为和受影响回归。全部必做在要求层级通过才结案。留一处可续做的范围、结果、证据和阻断。等待超时先查原任务。同因无新增证据时换路或报告受阻，授权内继续其余单元。
5. **从真实问题改进。** 漏检、同类返工或反例证明规则有害时，用现有记录做[复盘与改进](references/failure-and-recheck.md)。优先在项目修复或加最窄的可执行检查。跨项目规则形成可验证的候选，按维护授权启用并保留回退依据。无新信号的任务正常结案。

只读调查交付事实和未证项。合并、安装共享技能、公开发布、生产部署、破坏性更改、真实资金或对外操作依适用授权。自动检查的结论以实际断言和运行层级为准。

## 按当前任务查阅

| 需要解决的问题 | 参考 |
| --- | --- |
| 找入口、准备环境或复用一次验收 | [项目验证入口](references/harness.md) |
| 多模块、关键取舍或既有能力复用 | [需求澄清与复用](references/requirements-and-reuse.md) |
| 多包依赖、修复轮次或续做 | [交付控制](references/delivery-control.md) |
| 证据层级、独立评审或验收覆盖 | [验收与证据](references/acceptance-evidence.md) |
| 按需、定时或按 PR 巡检并固化重复问题 | [维护巡检](references/maintenance-review.md) |
| 外部来源、回退或外发诊断 | [外部证据](references/external-evidence.md) |
| 页面、代理、时间与标签 | [Web 与时间](references/web-and-time.md) |
| SQL、事务、缓存、锁与大 JSON | [持久化与 SQL](references/storage-and-sql.md) |
| 队列、持续容量、补发及退出清理 | [异步运行](references/async-runtime.md) |
| 复制、发布、进程与恢复 | [发布与恢复](references/release-and-recovery.md) |
| 资金、资源额度与正式运行身份 | [策略与资金](references/strategy-and-funds.md) |
| 网络/RPC 超时、能力与备用路径 | [网络诊断](references/network-rpc-diagnosis.md) |

详细任务可摘取 [交付账本](assets/gate-plan.md) 和 [项目工作约定](assets/project-harness.md)。需要结构化凭据时按 [JSON 示例](assets/delivery-plan.example.json) 调用 [执行器](scripts/run_check.py) 和 [核验器](scripts/check_delivery.py)。计划里的命令是数据，实际执行以调用方明确授权的命令为准。

[设计原则](references/design-principles.md) · [版本记录](CHANGELOG.md)
