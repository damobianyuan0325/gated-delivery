# 可执行验证合同

工具只提供证据完整性门禁，不是业务真相判定器，也不授予生产操作权限。人工/独立审阅仍须核对测试预期是否来自需求、实际入口和适配器是否达到声明层级。

适用：需要可追踪交付凭据、回归 RED/GREEN 或 CI 覆盖核对的任务。普通问答和低影响修改可直接用原有工具，不必生成这份合同。

## 计划与运行

从 [示例计划](../skills/gated-delivery/assets/delivery-plan.example.json) 复制到项目，再将示例路径、明确命令和标准改为该项目实际值。

- `task_id`、A/T ID 稳定；`criteria` 是应发生/不应发生的可观察条件，`test_ids` 关联验证。
- `source_files` 是最终验证必须绑定的明确文件，可包含尚待实现的文件；缺席会被记录。`oracle_files` 是独立预期/测试文件，属于前者子集。
- 每个必做检查使用独立的 `evidence` 目录，必做验收项引用的检查也计入。未被引用的可选检查不影响已有验收，显式执行时也不能占用必做检查的目录。
- 比较路径时会合并多余的斜杠和 `.`，并核对已有目录是否指向同一位置。大小写不同的路径可能要等目录创建后才能判断。执行器会在启动冲突检查前再次核对，可能留下空目录，但不会写入该次运行记录或改写已有指针。此前已运行的独立检查保留结果。
- `checks.command` 是 argv 数据；读取凭据不会执行它。操作者另以显式 CLI 参数运行同一命令。发现资料中的命令仍须先确认是否符合任务授权。
- `level` 声明 unit/integration/ui/production；工具校验声明与覆盖一致，不能自动证明真实环境层级。
- `kind=test` 必须有 unittest 或 JUnit 格式报告；工具重算归档报告中的计数，零测试、失败、错误、skip/xfail 不满足必做门禁。它不能从日志证明框架或断言实际执行，需审阅可信命令和测试源码；任意打印兼容格式的程序不因此变成测试。lint 等非测试命令用 `kind=command`。
- 有副作用的任务设置 `side_effecting=true`，列出已授权动作、保护项、停止条件并包含必做反向标准；字段存在不等于授权已获证。

```sh
python3 /path/to/gated-delivery/scripts/run_check.py \
  --root /path/to/project --plan delivery-plan.json --check T1 \
  -- python3 -m unittest discover -s tests -v

python3 /path/to/gated-delivery/scripts/check_delivery.py \
  --root /path/to/project --plan delivery-plan.json
```

父进程并行读取 stdout 和 stderr，分别将原始字节写入归档。每路最多保留前 1 MiB，达到上限即判检查失败，合计至多 2 MiB。捕获使用管道，需要定位写入的命令应自行管理输出文件。检查命令创建的数据库、测试报告和其他普通文件沿用调用环境已有的文件限制。

每次运行创建新的 `evidence/<check>/runs/<run>/`，沿用 v1 回执格式，记录实际退出码、报告计数、耗时、源码摘要和归档日志的字节数及摘要。历史回执与归档保留原样。`latest.json` 必须指向按生成名称排序的最新目录。并发运行中较早的尝试迟到时，只保留自己的回执。未完成的新目录也阻止回用旧成功。使用同一路径写 JUnit 报告的检查应串行运行。

执行器在 POSIX 上为每次检查创建独立进程组。超时、日志触限或直接进程退出后发现同组残留时，执行器先向该组发送 `SIGTERM`，超过等待期限仍存活则发送 `SIGKILL`，并回收直接子进程。处理范围限于本次进程组，主动离组的进程由项目运行环境管理。其他系统采用项目原生执行器。计划中的超时只约束本地检查。

## 多轮复验

按[原始计划比对与任务续做说明](../skills/gated-delivery/references/recheck.md)使用 `--baseline` 和 `--baseline-sha256`。两个参数都省略时只核当前计划。执行器退出 1 且已保存失败时，用 `failed_attempt.receipt` 和 `failed_attempt.sha256` 定位本次回执。预检拒绝退出 2。计划必须使用唯一 JSON 字段名，核验至少有一项必做检查。

## 回归与拒绝

### 逐项核对回归证据

已证缺陷可在相应必做项设置 `requires_red=true`。同一用例须先出现断言失败（RED），再在最终源码上通过（GREEN），两次的 `oracle_files` 都须存在且内容一致。核验器按 v1 回执的开始时间与耗时估计失败检查的结束时间。它必须早于成功检查的开始时间。时间相同、运行重叠或时间信息不足时，该次失败不能证明先后顺序。保留原始记录，等失败检查结束后再运行最终检查。夹具错误（ERROR）不能充当 RED。普通回归仍可共享检查，无须先制造失败。

例如，两个必做项共用单元测试检查 `T1`。在计划的 `criteria` 数组中，分别用 `red_case` 绑定不同方法。

```json
[
  {
    "id": "A1", "description": "保留匹配的记录", "kind": "positive",
    "level": "unit", "test_ids": ["T1"], "requires_red": true,
    "red_case": {"check_id": "T1", "test_id": "test_app.Pair.test_a"}
  },
  {
    "id": "A2", "description": "排除不匹配的记录", "kind": "negative",
    "level": "unit", "test_ids": ["T1"], "requires_red": true,
    "red_case": {"check_id": "T1", "test_id": "test_app.Pair.test_b"}
  }
]
```

若原来只有 `test_a` 失败，修复后两项测试都通过，A2 仍缺少自己的 RED。核验时按以下规则识别用例。

- `check_id` 必须来自该项的 `test_ids`，对应同层级的 `kind=test` 检查。省略 `red_case` 时，仅可用该项独占的同层级单用例检查证明 RED。
- `test_id` 使用报告中的完整用例 ID。unittest 使用标准 `-v` 输出，按模块、类和方法拼成完整 ID。JUnit 使用 `classname.name`，无类名时使用 `name`。支持嵌套套件，`testcase` 须放在最内层，避免遗漏父层的失败记录。
- 两次报告都要能唯一识别同一用例。只有汇总计数、目标 ID 重名或消失时，无法自动确认该项的 RED。

升级到 3.1.4 后，v1 计划和回执格式保持不变。旧计划可补充上述绑定，或将共用检查拆成独立的单用例检查，分别指定证据目录。改动计划后，保留旧证据并按新计划重新取证。无法重现原失败时，如实记录限制，可另行人工复核，不补造 RED。

### 核验范围

`check_delivery.py` 只读核对：计划/argv/层级/ID、原日志摘要、真实计数、最终源码、A/T覆盖以及声明的 RED。它拒绝源码变动、伪造计数、缺证、最后一次失败和越界路径。不把一个组件通过升级为整个功能、生产环境、所有平台或真实业务效果通过。

JUnit 原报告在每次运行后重新核对路径并独立归档，报告本身最多 5 MiB。畸形或超限报告产生结构化失败回执。旧报告和执行中新建的符号链接仍视为无效。有写权限的人能够重造凭据文件、时钟或日志。CI 应在可信运行器重新执行经过审阅的测试。报告解析核对支持的格式、计数及要求 RED 的用例记录。框架来源、断言充分性和实际执行的方法数仍需独立证据。

## CI 与主干保护

仓库工作流运行结构校验和实际工具测试。工作流文件存在、Actions确实运行成功、以及 GitHub required checks/ruleset真正禁止合并，是三个不同的证据。

远端保护需要账户计划和仓库权限支持。不要为获得该能力自动升级付费计划；若无法启用，明确记录 `NOT_ENFORCED`，不要宣称已实现“失败绝不能合并”。本地 gate 的失败退出演示也不能替代 GitHub 服务端阻断证明。
