# Worktree 部分删除后的任务解绑修复

日期：2026-12-09

基准：`main` / `393f83e5862fe1c349e193960f4df1e55e66f62c`

状态：用户已明确批准应用修复、完成审查后提交推送。实现与新增测试已应用，
与通过独立审查的候选内容一致；应用后隔离完整回归 363 passed。
此前诊断文档提交 `5f3ea37` 的 Ubuntu / macOS CI 已通过；
修复提交须单独核验远端 SHA 和对应 CI，交付时报告实际结果。

## Bug 修复报告

- **现象（已确认）**：`remove_worktree` 成功删除工作树后，如果对应分支有未合并提交，
  或 Git 分支引用被锁定，函数返回
  `Worktree 'partial' removed, but branch deletion failed: ...`。
  此时目录和 Git 工作树注册已删除，分支仍在，但任务的 `worktree` 仍为 `partial`。
  重试返回 `Error: Worktree 'partial' does not exist`，不能解除这条过期绑定；
  任务也不能直接绑定新的工作树。
- **根因（已确认）**：
  1. `src/bareloop/worktree/index.py` 的 `remove_worktree` 先执行
     `git worktree remove`，随后才执行 `git branch -d`。
  2. 分支删除失败的分支直接 `return`，跳过后面的任务解绑循环。
     因而即使 TaskStore 可正常写入，绑定也不会更新。
  3. 重试时，前面的“路径及注册均不存在”检查提前返回，仍不会走到解绑循环。
  两项真实 Git 回归分别用未合并提交和临时 `.lock` 文件触发失败；
  均在确认目录已删除、分支仍存在后，因任务绑定未清除而失败。
- **修复（已应用）**：工作树删除成功后，先保存最终返回信息。
  分支删除失败时保存原有错误文本，继续在原有任务锁内完成解绑，然后返回该错误文本。
  工作树本身删除失败时仍立即返回；不增加强制删除，不改变函数参数、依赖和公开返回文本。
  保留下来的分支由用户后续检查，不因重试就删除。
  未采用强制删除分支或将失败改报成功的方案，以保留未合并提交和原有错误信息。
- **验证**：基准新增两例为 2 failed；候选定向 26 passed，
  应用后同内容源码全量 363 passed in 13.63s，详见下表。测试还检查未合并文件可从分支读取、
  旁边工作树及其任务文件不变、重试不会删除保留分支，
  原任务可以重新绑定另一个工作树。未在用户仓库中做删除复现。
- **同类排查**：搜索全部 `remove_worktree` 调用与导出，并检查
  `create_worktree`、`_rollback_created_worktree`、`TaskStore.save/list`。
  当前生产代码仅导出该函数，仓库内没有其他直接调用者；创建路径已有独立回滚逻辑。
  另有两项既有边界未纳入候选：TaskStore 读取或保存异常仍可能中断解绑；
  若与分支删除失败同时发生，该异常会替代分支失败提示。
  `show-ref` 失败目前不能区分“分支不存在”和其他 Git 错误。后续 GC 方案需另行处理。
- **预防**：两项真实 Git 回归随实现纳入本次修复，保留既有脏文件、
  手动锁定工作树和显式保留分支的测试。不要把这次修复当作所有删除阶段都能重试恢复。
- **回滚**：对本次独立修复提交执行 `git revert <修复提交 SHA>`；
  SHA 以交付记录为准，不使用诊断文档提交 `5f3ea37`。不还原用户其他修改。

## 改动与验收

实现和测试仅修改：

- `src/bareloop/worktree/index.py`：将分支删除失败的立即返回改为记录结果，
  在原有解绑循环结束后统一返回。
- `tests/test_worktree.py`：增加一个参数化测试，分别覆盖未合并分支与分支引用锁。
  复用现有临时仓库 fixture，不 mock Git 删除命令。

复现和验证均使用 macOS / Python 3.12.15。
源码通过 `git archive` 导出，无项目 `.git` 或 `.env`；
`PYTHONPATH` 指向对应副本，`BARELOOP_HOME` 指向临时目录。
复用已有依赖环境，未更改项目 `.venv`、依赖声明或系统配置。

| 验证对象 | 命令或操作 | 结果 |
| --- | --- | --- |
| 基准源码加新增回归 | `python -m pytest -q --tb=short tests/test_worktree.py -k unbinds_task_when_branch_deletion_fails` | 2 failed、24 deselected；均为残留绑定 |
| 候选定向回归 | `python -m pytest -q tests/test_worktree.py` | 26 passed in 3.26s |
| 候选完整回归 | `python -m pytest -q` | 363 passed in 12.22s |
| 应用后完整回归 | 同内容隔离源码中执行 `python -m pytest -q` | 363 passed in 13.63s |
| 候选静态检查 | `ruff check .`、`ruff format --check .` | 通过；首次发现一行超长，换行后复查通过 |
| 候选构建 | `uv build --offline --python 3.12 --out-dir <临时目录>` | sdist、wheel 成功 |
| 补丁适用性与应用 | 先 `git apply --check`，用户批准后应用并核验两文件 SHA-256 | 与已审候选一致 |
| 此前诊断文档交付的基准源码 | 独立副本中执行 `python -m pytest -q` | 361 passed in 13.29s |

上述测试均报告 2 条 `importlib.metadata` 的
`DeprecationWarning: Implicit None on return values is deprecated and will raise KeyErrors.`；
未屏蔽警告。未启动真实 Agent、调用模型或验证 Windows。
本地验证不能代替修复提交的托管 CI 结果。

独立只读审查比较了完整候选差异，未发现本候选新增问题；
另以 Python 3.14.8 执行定向测试，26 passed，并在内存加载基准实现再次确认两例失败。
审查方未独立重跑全套测试或构建；主责方应用补丁并完成完整回归。其提示的 TaskStore 异常、
Git 查询错误和历史悬空绑定限制已在本文保留。

下一步梳理 TaskStore 写入失败的恢复方案。本次修复仅处理分支删除失败时的任务解绑，
不自动修复已经遗留的绑定，也不实现自动 GC。已领取任务的 assignment 缓存仍由既有流程处理。
