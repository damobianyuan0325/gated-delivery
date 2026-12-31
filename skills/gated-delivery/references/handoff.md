# 多人并行时的认领与合入

只在确实要并行修改并交接代码时使用。单人小改动沿用原检查。先确认需求和最小主路径，再让各自能独立验收的任务并行。文件、编辑器、端口、数据库和证据目录都可能争用。共用写入口时按顺序交接，完成或暂停后由负责人明确释放。无需为此新建调度服务。

## 开工前认领

由一个协调人维护当前批次的认领快照。下面的例子假定本地目标为 main，工作目录为技能根，REPO 是实际项目根，OUT 是仓库外新建的本次记录目录。

```sh
TARGET=refs/heads/main
BASE=$(git -C "$REPO" rev-parse --verify "$TARGET")
cat > "$OUT/claims.json" <<EOF
{"target":"$TARGET","base":"$BASE","lander":"queue",
 "tasks":[{"id":"A","owner":"dev1","paths":["app"],"resources":["editor"]},
          {"id":"B","owner":"dev2","paths":["tests"]}],
 "checks":["suite","smoke"]}
EOF
python3 -B scripts/check_handoff.py --repo "$REPO" --target "$TARGET" --plan "$OUT/claims.json"
```

只登记写入权。路径按仓库相对路径逐项写明，目录覆盖子项，重命名要认领新旧两端。使用统一身份和资源名，别名在录入前归一。预检保守拒绝路径嵌套、大小写或 Unicode 等价的重复认领和重复资源。资源独占按名称判断。结果 `claims_checked` 仅表示这份快照内部无冲突，需把输出的 `plan_sha256` 存入独立记录。协调人须串行更新同一份登记，工具不加锁。

## 交给唯一合入人

用包含整批变更的提交作为本地 HEAD。让未参与实现的人独立查看原始目标、差异和实际证据，避免互相提示结论。只因能复现且影响交付的错误要求返工，未核实的关键保护继续阻断。若合在一起失败，先隔离有问题的子集，再对最终组合重验。

从可信评审和 CI 记录整理以下结构的 proof.json。用真实值替换示例，所有 head 填同一个完整候选提交 ID。executed 只计实际执行的有效检查，跳过和空跑均不计。

```json
{"plan_sha256":"<保存的摘要>","head":"<提交>","lander":"queue",
 "review":{"by":"peer","head":"<提交>","approved":true,"evidence":"review-8"},
 "checks":[{"id":"suite","head":"<提交>","passed":true,"executed":15,"evidence":"run-31"},
           {"id":"smoke","head":"<提交>","passed":true,"executed":1,"evidence":"run-32"}]}
```

```sh
python3 -B scripts/check_handoff.py --repo "$REPO" --target "$TARGET" \
  --plan "$OUT/claims.json" --proof "$OUT/proof.json" --plan-sha256 "$SAVED_SHA256"
```

核对状态为 `handoff_checked`，只交接输出中的确切提交。计划中的全部检查必须逐项通过，实际变更路径须在认领范围内。目标基线、认领范围或候选变化后，保留旧记录并重新核对受影响的组合。合入人仍须按项目授权和分支保护，在真实写入时确认目标未移动。

[检查器](../scripts/check_handoff.py)只读本地 Git 提交与两个 JSON 快照（各至多 1 MiB）。它不检查工作区未提交内容、不更新远端引用、不验证身份真实性或证据 ID 背后的内容、不自动合并或发布。请从真实系统核对这些事实。验收仍遵循[验收与证据](acceptance-evidence.md)。
