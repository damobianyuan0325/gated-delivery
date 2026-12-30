# 验证驱动交付 · Gated Delivery

**Gated Delivery 是一套面向编程代理的开源技能。** 它帮助代理先定可观察的交付结果，用项目原有入口跑通主流程，再根据风险验证失败路径和完成边界。适用于软件实现、缺陷修复、性能改动与中断续做。

当前源码版本 **3.3.0** 增加了技能指引的匿名对照、多人交接核对与性能测量。小改动仍然只需定位、完成和直接验证。[版本记录](skills/gated-delivery/CHANGELOG.md) · [GitHub 正式发布](https://github.com/damobianyuan0325/gated-delivery/releases/latest) · [MIT 许可](LICENSE)

## 安装和使用

从 Release 下载源码包并核对 SHA-256，或通过 Git 获取对应的版本标签。使用本仓库的安装器生成计划、备份旧版并安装。Codex 用户在新会话输入 `$gated-delivery`。 [安装、更新与回退](docs/installation.md)

可以这样开始一次任务。

> 请使用 $gated-delivery 完成这次改动。先找出从用户入口到结果的最短路径，写清怎样验收。先跑通核心行为，再补本轮必做的失败路径，报告实际运行结果、证据和待验项。

例如，为现有 CLI 增加状态过滤时，先验证真实命令能输出匹配结果，同时保留原默认行为。再核空结果与非法参数，依实际输出判断完成。

## 主要能力

| 能力 | 怎么用 |
| --- | --- |
| 需求与范围 | 小而可逆的改动直接做和验。跨模块任务先厘清入口、交接、关键失败及验收，再按价值、风险和依赖推进。 |
| 真实入口验证 | 复用现有 UI、CLI、接口、测试或 CI。缺陷保留原失败，修复后在可比条件下复验，记录实际覆盖层级。 |
| 有限推进和续做 | 从可用主流程开始，分清必做、受阻和后续。保留可接手的范围和证据，停止无法增加事实的重复尝试。 |
| 从反馈改进 | 追查首次漏检原因，优先把同类问题变成项目里的最小回归检查。适合共用的改进经过旧错与正常行为对照，保留回退依据。 |
| 模板和核验工具 | 提供交付账本与验证合同。可选执行器和核验器核对运行命令、结果与验收证据，业务结论依赖实际断言和真实入口。 |

[技能入口](skills/gated-delivery/SKILL.md) · [条件性专题](docs/skill-map.md) · [可执行验证合同](docs/verification-contract.md)

## 什么时候用新工具

- **想删一条冗长指引。** 拿同样的历史任务，隐藏新旧版本，让独立评审者判定是否漏项、越界或多做了无关工作。再撤掉单条指引复测。[匿名对照](skills/gated-delivery/references/blind-evaluation.md)
- **几个人同时改代码。** 先检查文件和独占资源有没有重复认领，交接时核实评审和检查对应最终组合的提交。[认领与合入](skills/gated-delivery/references/handoff.md)
- **要证明更快或更可靠。** 交替运行新旧版本，同时核对结果和资源预算。遇到并发漏检时按原顺序重放旧错。[性能对照](skills/gated-delivery/references/performance.md) · [故障重放](skills/gated-delivery/references/fault-replay.md)

## 维护巡检

Gated Delivery 支持按需巡检，也可由项目已有的定时任务、PR 或发布事件触发。先取指定提交的文件范围，再按项目记录追踪重复问题，形成能复跑的最小检查。宿主负责触发，复现与验证由项目的现有入口提供。 [维护巡检与接入](skills/gated-delivery/references/maintenance-review.md)

## 本地验证

```sh
python3 scripts/check_repo.py --public
python3 -m unittest discover -s tests -v
```

仓库检查会沿技能脚本目录内的静态导入检查核验器与执行器的依赖边界。测试覆盖本仓库的确定性检查和安装恢复。接入实际项目时，交付结论由对应项目入口、配置、数据和验收证据决定。 [方法与资料边界](docs/method-scope.md) · [公开检查清单](docs/publication.md)

## 参考资料与致谢

感谢 Lauren Tan（X 上的 **@poteto**）在 X、AI Engineer 和 pstack 公开指南中分享的实践。Gated Delivery 借鉴了真实入口验证、将重复问题固化成检查、按风险控制评审深度等思路。 [逐条来源与对应设计](docs/sources.md)
