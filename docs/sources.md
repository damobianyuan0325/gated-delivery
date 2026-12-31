# 参考资料与致谢

感谢 Lauren Tan（X 上的 @poteto，也称“土豆姐”）分享如何让编程代理从实际运行中取得反馈。Gated Delivery 借鉴了三点。用用户真实走过的入口验证结果，把反复出现的问题变成可复跑的检查，以及按改动风险决定评审深度。本项目将这些做法用于自己的需求拆解、交付记录、复验和权限边界。 [Lauren Tan 的 X 主页](https://x.com/poteto)

## X 文章与公开帖子

- **Loops You Can Trust**（2026 年 6 月 24 日）。用可比环境复现问题，保留修复前后证据，再让流程承担更多工作。对应本项目的同入口复验和证据层级。 [原文](https://x.com/poteto/status/2069824386283319343)
- **The Complete Guide to pstack，第 1、2 篇**（2026 年 8 月 31 日、9 月 9 日，UTC）。先建立能运行和检查结果的路径，再研究未知、试做关键方案。对应本项目按风险准备验证，以及在实质争议处做最小试验。 [第 1 篇](https://x.com/poteto/status/2094457600259842065) · [第 2 篇](https://x.com/poteto/status/2097732320606507506)
- **关于对抗式评审的回顾**（2026 年 11 月 3 日）。讨论泛化评审如何引入噪声和无关改动。本项目据此把独立评审用于实质争议和敏感改动，要求发现能复现并影响当次结果。 [原帖](https://x.com/poteto/status/2117437607940681849)
- **Samwise**（2026 年 12 月 5 日，UTC）。Lauren 介绍用 pstack 定期巡检，产品页另列传入 PR 和按需仓库检查。启发了本项目将三种触发接到同一巡检流程，并用实际反例把重复问题转成可复跑的检查。来源提供功能说明，具体实现和效益数据未公开。 [原帖](https://x.com/poteto/status/2129302748898484386) · [公开镜像](https://www.nitter.gq/poteto/status/2129302748898484386) · [产品页](https://x.ai/bot/XVhPCRTLUKviN4Lr4-AlP)

- **验证与质量**。Lauren [讨论代理开发中的测试](https://x.com/poteto/status/2135926240011817284)，并[强调交付加速需要守住质量](https://x.com/poteto/status/2137227225854365799)。[具体的压测、集成和故障测试例子](https://x.com/Gegam245074/status/2136093905758069029)来自她[赞同的讨论](https://x.com/poteto/status/2136162362193306034)。对应按失效方式选择检查，报告可比耗时与漏检。
- **检查前移**。在 [Lauren 的原建议](https://x.com/poteto/status/2134680206749352047)上，[Addy Osmani 的展开](https://x.com/addyosmani/status/2137071457217786299)提出先证明新增检查能抓住旧错。对应本项目的并发回归和合法对照。
- **主动发现与行动授权**。[Grok Bot 产品说明](https://x.com/bot/status/2135787538702860373)描述主动发现待办并在行动前询问。这里复用已获授权的项目巡检和只读建议，不连接消息平台或代为执行。

- **决策指引与可执行检查**（2026 年 12 月 28 日，UTC）。Lauren [介绍设计原则、项目目标与实证研究](https://x.com/poteto/status/2137630422595231887)，并[说明将可判定规则前移](https://x.com/poteto/status/2137671948754923576)。对应本项目的取舍、验收底线与最小试验。
- **多人协作与技能评估**（12 月 29–30 日，UTC）。[项目图解](https://x.com/poteto/status/2137749795133354178)讨论独立评审、盲评指引、故障注入与交替测量，[分工图](https://x.com/poteto/status/2138126085673914706)展示先认领和主分支统一写入。本文借鉴可观察的方法。检查脚本为本项目独立实现，保留每个项目原有合入流程和授权。图中速度与提交量属于作者案例。

## 演讲与视频

- **All Code Is Slop (Except Mine)**（AI Engineer CODE，2026 年 11 月 11 日）。演讲约 05:00 讨论如何用架构和检查拦住反复出现的问题，约 09:40 展示如何用功能地图定位用户路径，并让代理在运行中的应用里取得证据。对应本项目的最小回归防线和真实入口验收。 [主办方视频与逐字稿](https://ai.engineer/talks/O_zcc6Xl12g-all-code-is-slop-except-mine) · [YouTube](https://www.youtube.com/watch?v=O_zcc6Xl12g)
- **The Rise of AI Coworkers**（Y Combinator，2026 年 11 月 14 日）。Lauren Tan 与 Roman Ugarte 参与访谈。约 40:25 讨论让代理实际运行代码、观察结果并处理问题。对应本项目从正常入口取得最短反馈，再补齐受影响的路径。 [YouTube 时间点](https://youtu.be/y1-9yeYLJUo?t=2425)

- **Syntax #1064**（2026 年 12 月 16 日）。[节目方文字稿](https://syntax.fm/show/1064/stop-writing-markdown-for-your-ai/transcript)约 07:02 讨论把单次故障写进通用规则的风险，约 13:04 讨论结构与间接依赖的约束。对应同因变体、正常对照和仓库导入检查。[访谈视频](https://www.youtube.com/watch?v=oUxt3qG3QvE)
- [AI Engineer 发布后排查片段](https://x.com/AIE/status/2136190183121002899)来自上列 CODE 演讲。发布版本比对与只读入口由本项目实现。

- **游戏开发回放**。[第三方上传的片段](https://www.youtube.com/watch?v=xCdCl-ghjx0&t=10892s)讨论共享编辑器争用，以及哪些独立任务适合并行。依据回放字幕，原直播与上传版本的对应关系未核实。
- [Marvin Builds 的英文解读](https://www.youtube.com/watch?v=SPoJJNgBi-U)与[刘老板讲 AI & IP 的中文解读](https://www.youtube.com/watch?v=HsOU7uK2wXE)是第三方观点。三项判断能力与评审工具的分工以上述作者原帖及图解为准。

## 开源文档

- **Grok Build**（固定到提交 `2bdd1d6`）。参考[复验时核对范围与上轮缺口](https://github.com/xai-org/grok-build/blob/2bdd1d6a6369de0e8c68132ea4539e9abd9e14a8/crates/codegen/xai-grok-shell/src/session/templates/goal_verifier_prompt.md)、[重复调用判断](https://github.com/xai-org/grok-build/blob/2bdd1d6a6369de0e8c68132ea4539e9abd9e14a8/crates/codegen/xai-grok-shell/src/session/acp_session_impl/turn.rs#L3881-L3958)与[原任务交接](https://github.com/xai-org/grok-build/blob/2bdd1d6a6369de0e8c68132ea4539e9abd9e14a8/crates/codegen/xai-grok-tools/src/implementations/grok_build/task/coordinator.rs#L1670-L1698)的设计。这里独立实现只读记录核对和回执定位，无需安装外部运行时。

- **pstack 使用指南**（固定到提交 `aa9d1df`）。任务路由帮助选择与目标匹配的流程，验证章节把完成条件、运行证据和性能对照分开。本项目采用自己的按需参考和验收约定。 [任务路由](https://github.com/cursor/plugins/blob/aa9d1dfec8a1e0a24e6cd71fb4f85d8ce66e75cb/pstack/docs/guide/02-poteto-mode.md) · [验证与交付](https://github.com/cursor/plugins/blob/aa9d1dfec8a1e0a24e6cd71fb4f85d8ce66e75cb/pstack/docs/guide/06-verify-and-ship.md)
- **pstack 的两次公开修订**（2026 年 11 月、12 月）。一项压缩多阶段计划的固定格式，同时保留依赖、运行和性能证据。另一项讨论先用代码或测试承接可判定约束，再评估要保留的指引。对应本项目将常用入口简化、把专项规则下沉，并用隔离对照验证修改。 [计划压缩](https://github.com/cursor/plugins/pull/1249) · [指引与评估](https://github.com/cursor/plugins/pull/1422)

这些来源是方法参考。外部案例中的交付量、时间和 token 观察属于原作者的场景。Gated Delivery 的软件、文档和验证范围以本仓库为准，本仓库采用 [MIT 许可](../LICENSE)。外链材料及其权利归各自作者或权利人。
