# 通用方法与项目知识

本仓库只分发 [gated-delivery](../skills/gated-delivery/SKILL.md)。对外使用名称为“验证驱动交付”，技能标识保持稳定。

| 维护位置 | 内容 | 不能由此推定 |
|---|---|---|
| 通用技能 | 结果定义、独立预期、执行反馈、失败处理、证据与恢复原则 | 项目业务门槛、生产权限或后台调度已经获准 |
| 各项目的约定、技能与配置 | 领域术语、真实输入、参数、数据契约及运行入口 | 可以把该项目的规则施加到其它项目 |

工程任务只读本次需要的领域知识；普通分析不因使用技能而被强制升级为完整研发流水线。安装器只接受本仓库的通用技能，目标中其它技能及链接保持不动。

Gated Delivery 以实际入口的可重复验证为主线，复杂场景按需读取专题。维护巡检可由项目已有任务、PR、发布事件或人工发起，并按提交范围复用项目证据。 [维护巡检](../skills/gated-delivery/references/maintenance-review.md)

原始材料、逐份学习记录及项目事故不进入通用分发。版本号、文件安装、实际任务效果和远端保护状态分别确认。

## 按需启用的检查

从[需求与取舍](../skills/gated-delivery/references/requirements-and-reuse.md)确定要解决的问题。修改决策指引才用[匿名评估](../skills/gated-delivery/references/blind-evaluation.md)。共享写入有冲突时用[认领与合入](../skills/gated-delivery/references/handoff.md)。对提速或漏检有明确问题时分别用[性能对照](../skills/gated-delivery/references/performance.md)或[故障重放](../skills/gated-delivery/references/fault-replay.md)。这些入口都不会启动后台代理或自动发布。
