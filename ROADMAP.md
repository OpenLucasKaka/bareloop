# BareLoop Roadmap

> 最后更新：2026-12-16

## 维护交付约定（2026-11-27）

维护改动通过相关测试和项目检查后，按功能创建原子提交并推送到 `origin/main`。
推送前同步远端进展，推送后核验提交 SHA 与对应 CI 状态；无实际改动时不创建空提交。
用户其他修改及未跟踪文件保留在工作区，不随维护提交一起上传。
下方历史记录中的“未提交或推送”描述的是各轮结束时的状态，不是当前交付规则。

本批维护改动已在独立工作区与远端 `0c1acae`（MCP 可选初始化）整合验证：
Python 3.12.15 全量 352 passed in 9.86s，Ruff Lint、格式与 sdist / wheel 构建通过。
构建出的 wheel 已验证 CLI 帮助、初始统计和中文 JSONL 导出，新增测试包含在 sdist 中。
离线构建首次被本机缓存访问限制阻止，获准使用现有缓存后通过；未新增依赖。
托管 CI 状态以推送后的对应提交为准，本地通过不代替远端结果。

## 状态说明

- idea：有想法，尚未确认
- planned：已确认，等待排期
- in_progress：正在开发
- done：已完成

## 社区任务列表 (Community Issues & Roadmap)

### 🌟 新手友好 (Good First Issue)
- [x] `done` **CLI 交互指令扩展** ([#19](https://github.com/OpenLucasKaka/bareloop/issues/19))：`/stats` 展示会话耗时、模型轮数、工具调用与 Provider Token 用量（包含定时任务）；`/compact` 在本地缩短旧工具结果；`/export` 将当前上下文导出为独立 UTF-8 JSONL 文件。
- [x] `done` **文件工具支持 `.bareloopignore`**：`run_glob` 与 `run_read` 按工作区加载通配符规则，默认忽略 `node_modules/`、`__pycache__/`、`.git/`，检查请求路径与符号链接目标；支持根目录锚定、目录规则与热更新，具体匹配语义见 README。
- [x] `done` **模型定价配置补充**：`evals/model-pricing.example.yaml` 增加 GPT-6 Astra、GPT-6.1 Sol、GPT-6 Luna、DeepSeek Flash 与 V4 Pro 五个官方托管 API 预设，附 2026-11-16 核价日期、来源及适用条件；中英文文档说明模型 ID 匹配、缓存／峰谷／长上下文等计费限制。

### 🛠️ 进阶工程优化 (Help Wanted)
- [ ] `planned` **大目录扫描剪枝**：已确认 `glob` 会遍历被忽略目录后再过滤结果；100 个依赖包的临时目录实验产生 402 次无用目录扫描。公共工具修改方案待用户确认，复现证据和验收条件见[诊断报告](docs/maintenance/2026-11-09-glob-pruning.md)。
- [ ] `planned` **Worktree 垃圾回收与自动清理 (GC)**：在会话结束或异常退出时，自动安全修剪过期的 Git Worktree 与临时分支。
- [x] `done` **Task 系统 DAG 成环检测** ([#20](https://github.com/OpenLucasKaka/bareloop/issues/20))：创建、保存任务时在锁内执行迭代 DFS，拒绝自依赖、间接成环和缺失依赖；抛出包含成环路径的 `TaskDependencyCycleError`，兼容长依赖链与并发修改。
- [x] `done` **macOS CI 回归配置**：保留现有 Ubuntu 任务及触发条件，新增独立的 macOS / Python 3.12 全量测试任务；使用锁定依赖安装。本地 macOS 验证通过，GitHub 托管 runner 尚待推送后验证，不代表 Windows 已受支持。
- [x] `done` **CI 格式与打包检查**：在 Ubuntu 任务中补充 `ruff format --check .` 和 `uv build`，将开发文档要求的格式校验、sdist / wheel 构建纳入 CI；复用现有工具，不新增依赖。
- [x] `done` **Task 文件锁进程回归基线**：使用独立 spawn 进程验证持锁互斥、正常退出嵌套锁、锁内异常和进程突然退出后的释放；正常／异常场景在持锁进程仍存活时检查释放，防止进程退出掩盖缺失的解锁逻辑。当前覆盖 Unix `fcntl` 行为，不代表 Windows 支持已完成。
- [x] `done` **Task 加锁失败恢复回归**：覆盖锁文件打开失败、系统加锁失败及加锁时中断；验证原异常、任务文件及 Worktree 绑定保留、已打开句柄关闭，并用真实锁探测验证恢复后的互斥、嵌套保存和退锁。
- [x] `done` **Task 保存失败回归保护**：在临时存储中模拟写入中途失败和文件替换失败，验证原任务及其他任务文件不变、错误继续传递、临时文件清理，以及恢复后的重试保存。为 Worktree 任务解绑失败恢复提供存储层验收基线。
- [x] `done` **Task 读取异常回归保护**：覆盖已枚举任务文件的损坏 JSON、非对象内容、ID 不匹配、无效状态和读取权限异常；要求列表明确报错，保留文件及其他任务，人工修复后恢复完整列表与原绑定。不代表目录枚举权限问题已经修复。
- [ ] `planned` **Task 目录枚举错误传播**：已用真实临时目录权限复现列表误报为空；隔离候选让目录访问异常明确传播，保留缺失目录及文件筛选行为。候选完整 387 项测试通过，公共实现应用待确认。见[诊断与方案](docs/maintenance/2026-12-16-task-directory-errors.md)。
- [x] `done` **Teammate Shell 调用修复**：移除内部适配器传给 `run_bash` 的无效 `shouldBack` 参数，恢复已分配任务的 Shell 执行；补充真实 Shell 的工作目录和非零退出回归，并用真实函数签名约束测试替身。
- [x] `done` **Worktree 清理测试隔离**：删除测试统一使用临时 Git 仓库、Worktree 根目录和 Task 存储；验证目标清理及旁边 Worktree 的保留，使整套测试在无 `.git` 的源码副本中也能运行。
- [x] `done` **测试 Git 提交签名隔离**：Worktree 与 SWE-bench 的临时仓库在首次提交前设置仓库级 `commit.gpgSign=false`，避免继承个人全局签名设置；真实 Git 回归覆盖初始提交和 Worktree 后续提交，并验证临时全局配置不变。
- [x] `done` **Worktree 删除保护回归**：在临时 Git 仓库中验证已跟踪修改、未跟踪文件和手动锁定的工作树不会被误删；显式保留分支时，未合并提交仍可读取，任务绑定正确解除。补充普通／强制删除下的目录外符号链接与 Git 注册表读取故障保护，验证故障解除后可正常重试。为后续 GC 提供保护性验收基线，不代表自动清理已实现。
- [x] `done` **Worktree 创建失败恢复回归**：覆盖 Git 创建留下产物、任务绑定失败后工作树或分支回滚失败三种情况；核对残留目录、Git 注册信息、分支与任务文件，并要求返回明确的部分失败和人工恢复提示。
- [x] `done` **Worktree 部分删除后的任务解绑**：工作树删除成功但分支删除失败时，保留原有错误提示并完成任务解绑；两项真实 Git 回归覆盖未合并分支和引用锁，确认保留分支内容、旁边工作树和任务文件。见[修复报告](docs/maintenance/2026-12-09-worktree-partial-removal.md)。
- [ ] `planned` **Worktree 解绑写入失败重试**：已复现 checkout 删除后任务保存失败、存储恢复后仍无法重试的问题；隔离候选支持明确的部分失败报告和残留绑定重试，保留分支。候选完整 370 项测试通过，独立功能及安全审查完成，公共实现修改待确认。见[诊断与方案](docs/maintenance/2026-12-11-worktree-unbind-retry.md)。
- [ ] `planned` **Shell 超时后子进程清理**：已复现主 Shell 退出后子进程仍持锁及强制终止后未回收的问题；已在隔离副本准备候选修复和回归测试，共享实现修改待确认。证据与验收条件见[诊断与方案](docs/maintenance/2026-11-29-shell-timeout-cleanup.md)。
- [ ] `planned` **Windows / 跨平台终端兼容**：优化不同操作系统下的路径规范化与 PowerShell 终端交互兼容性。

### 🚀 核心架构演进 (Core Features)
- [ ] `planned` **Goal Loop 的 Worker/Evaluator 闭环落地** ([#21](https://github.com/OpenLucasKaka/bareloop/issues/21))：基于已有的状态模型实现独立的验收评估器、预算上限控制与长程任务自动续跑。
- [ ] `planned` **MCP 远程连接心跳与超时重连**：增强 Streamable HTTP 远程 MCP 服务在断网或波动下的自动重试与弹性恢复。
- [x] `done` **官方 SWE-bench 评测适配器**：支持标准 Issue 数据集执行、工作区检出与 predictions.jsonl 生成。

## 最近维护验证（2026-12-16）

本轮基于与远端一致的 `35ddafc`，没有未验收的上轮维护改动。
沿路线图继续处理 TaskStore 目录无法枚举时的静默空列表问题；
主仓库仅新增诊断方案并更新本路线图，公共实现与六项新增回归留在隔离候选中待确认。

- macOS / Python 3.12.15 下，对临时任务目录设置 `0300` 权限，直接枚举报 `PermissionError`（errno 13），而基准 TaskStore 返回 `[]`，任务工具返回 `No tasks`。权限在 `finally` 恢复，原任务文件及绑定保持不变。
- 目标分支与实际 Python 标准库源码确认：`Path.glob` 的扫描逻辑捕获 `OSError` 并跳过目录。候选改用仅捕获 `FileNotFoundError` 的根目录检查和锁内 `iterdir`，保留 `task_*.json` 的名称筛选、排序与文件校验，不新增依赖或公共参数。
- 六项新增回归对基准为 2 failed、4 passed；两项目录枚举故障分别为 `EACCES` 与 `EIO`。候选完整 387 passed in 19.71s，无警告；相同真实权限故障下列表与适配器均明确抛错，恢复后完整列表可读。
- 候选 Ruff、格式、离线 sdist / wheel 构建通过，归档逐文件与候选一致。文档交付所用基准代码在独立源码副本中完整 381 passed in 16.15s，无警告；文档最终检查与托管 CI 另行核验，不使用候选测试数代表交付分支。
- 独立只读审查未发现新增问题，TaskStore 相关 38 项测试通过；再次复现旧代码两项失败及真实目录权限故障，确认候选错误传播、恢复和文件筛选行为。Worktree 删除次序仍是未修复边界。
- 详细根因、完整候选方法、验收、限制与回滚见[诊断与方案](docs/maintenance/2026-12-16-task-directory-errors.md)。两次直接权限诊断出现非终端提示，正式测试无警告；基准两项失败为预期复现。生产源码、项目 `.venv`、用户配置及两项用户未跟踪文件均未改。

下一步：确认本候选及已有 Worktree 解绑重试方案后分别应用、整合验证。当前 Worktree 删除仍在 Git 操作后才列举任务，因此本存储层候选本身不保证删除前保护；未验证 Windows。文档提交推送后核验远端 SHA 与 Ubuntu／macOS CI，回滚可 revert 本轮文档提交。

## 维护验证（2026-12-15）

本轮基于与远端一致的 `65ff1aa`，没有未验收的上轮维护改动。
仅补充 `tests/test_task_system.py` 的三项参数化回归及本路线图。
这是 Task 锁错误恢复的验收补充，未修改生产源码、依赖、用户配置或已有待确认方案。

- **覆盖缺口**：既有锁测试覆盖正常嵌套、持锁后的异常和进程退出，尚未覆盖进入临界区前打开锁文件或系统加锁失败的恢复路径。代码检查确认当前实现会传播这些异常，并在加锁失败时关闭已打开句柄；本轮为该既有行为增加保护。
- **新增回归**：通过实际 `save_task` 调用分别注入打开失败、加锁失败和 `KeyboardInterrupt`；验证同一异常对象向上传递，原任务文件字节和 Worktree 绑定不变，无临时保存文件，已打开的锁句柄全部关闭。
- **恢复验收**：撤销故障后重新进入真实 `task_lock`，用独立打开的文件描述符尝试非阻塞加锁，必须得到 `BlockingIOError`，证明重试仍持有系统锁；锁内执行嵌套任务保存，退出后再次探测可加锁，最终任务可正确读取。现有跨进程锁测试同时纳入相关回归。
- **测试有效性**：在独立进程内分别省略失败后的句柄关闭、跳过系统加锁，新增测试产生 2、3 项预期失败。前者失败于句柄未关闭；后者覆盖异常未传播及重试未实际持锁。实验只替换内存中的函数，主仓库和隔离副本的生产源码均与基准一致。
- **验证**：按原 `uv.lock` 离线创建独立 Python 3.12.15 环境，在无 `.git` 的源码副本中设置独立 `BARELOOP_HOME` 和 `PYTHONPATH=src`。基准 Task 与进程锁测试 32 passed；新增后相关测试 35 passed in 4.76s。最终 `python -m pytest -q`：381 passed in 23.37s，无警告；Ruff Lint、格式、差异检查及离线 sdist / wheel 构建均通过。项目 `.venv` 未改。
- **失败记录**：首次导出脚本使用系统 Python 3.9.6 不支持的 `tarfile.extractall(filter=...)` 参数，测试尚未启动；改用系统 tar 解包本地 `git archive` 后继续。首次 Lint 报 SIM117，合并两层 `with` 后通过并重跑完整测试。实验汇总脚本误将跳过加锁的预期失败数写成 2，实际为 3；已逐条核对失败断言。实验有模块提前导入的 `PytestAssertRewriteWarning` 和非终端提示，正式测试无警告。
- **审查与边界**：核对两文件差异、锁的获取／释放及 Task 保存调用链，未发现本轮新增问题。未启动真实 Agent、调用模型或连接共享服务；两项用户未跟踪文件保持原样。未验证 Windows、真实信号到达时机或锁关闭自身失败，不将本轮称为生产故障修复。

下一步：已有 Worktree 解绑重试候选确认后单独应用并验证，再处理 TaskStore 目录枚举错误。推送后核验本轮提交的远端 SHA 与 Ubuntu／macOS CI；回滚可对本轮两文件提交执行 `git revert`。

## 维护验证（2026-12-14）

本轮基于与远端一致的 `29e6683`，没有未提交的上轮维护改动。
修改两份测试文件及本路线图，修复测试设施受个人 Git 签名设置影响的问题；
生产源码、依赖、用户 Git 配置及两项用户未跟踪文件均保持原样。

### Bug 修复报告

- **现象**：macOS / Python 3.12.15 下，进程启动前通过专用临时 `GIT_CONFIG_GLOBAL` 启用 `commit.gpgSign=true`，并将签名程序指向不存在的临时路径。基准两项既有测试得到 1 failed、1 error，首次 Git 提交返回 128，原始错误包含 `gpg failed to sign the data` 和 `fatal: failed to write commit object`。
- **根因（已确认）**：`git show 29e6683` 确认 `git_task_store` 与 `_init_git_repo` 只设置作者信息，随后直接提交；没有覆盖继承的全局签名设置。临时仓库中的 `git config --show-origin --get commit.gpgSign` 显示该设置来自专用临时全局配置，直接捕获的 Git stderr 确认提交试图调用不存在的签名程序。测试初始化因此依赖个人签名环境。
- **修复**：两个初始化入口在首次提交前执行 `git config --local commit.gpgSign false`，仅影响各自临时仓库及共享其配置的 Worktree。未采用逐条提交追加参数的方案，避免遗漏后续提交；未新增公共 fixture、依赖或修改用户全局设置。
- **验证**：新增两项真实 Git 回归，在旧初始化代码下均失败（2 failed、38 deselected），分别覆盖 SWE-bench 初始提交和 Worktree 后续提交；修复后相关测试 40 passed in 4.37s。两例均核验实际提交结果及临时全局配置原始字节不变。
- **完整检查**：按原 `uv.lock` 离线创建 Python 3.12.15 环境，在无 `.git` 的源码副本中设置独立 `BARELOOP_HOME`、`PYTHONPATH=src`；进程启动前注入上述强制签名配置和 `GIT_CONFIG_NOSYSTEM=1`，执行 `python -m pytest -q`：378 passed in 14.94s，无警告。`ruff check .`、`ruff format --check .`、`git diff --check` 和离线 sdist / wheel 构建通过，102 个 Python 文件格式合规。项目 `.venv` 未改。
- **审查**：独立只读审查核对两份测试文件摘要、基准根因及实际 Git 调用，未发现问题；独立复现基准 SWE-bench 签名失败，强制签名配置下相关测试 40 passed in 5.30s，Ruff 及格式通过。审查前后用户与项目 Git 配置摘要一致。
- **失败记录**：上述基准与新增测试的红灯均为预期复现。首次诊断脚本试图从 pytest traceback 提取 Git stderr，因输出未包含 stderr 而断言失败；改为直接调用基准初始化函数并捕获 `CalledProcessError.stderr` 后取得原始错误。该直接诊断导入产生非终端提示，正式测试没有警告；最终项目检查无失败。
- **同类排查**：搜索全部测试中的真实 Git 初始化及提交调用，只有这两个初始化入口；已有 Worktree 后续提交均复用修复后的 fixture。未扩大到生产 Git 操作、hooks 或环境变量对仓库配置的强制覆盖，不承诺隔离所有个人 Git 设置。
- **预防**：新增真实提交回归保留全局强制签名条件，用不可用的临时签名程序暴露隔离退化；不调用真实密钥或签名服务。
- **回滚**：对本轮三文件的独立提交执行 `git revert <本轮提交 SHA>`。本轮没有用户环境变更，无需还原全局 Git 设置。

下一步：已有 Worktree 解绑重试候选仍待确认，确认后单独应用并验证，再处理 TaskStore 目录枚举错误。本轮未验证 Windows、未启动真实 Agent 或调用模型；推送后另行核验新提交的远端 SHA 与 Ubuntu／macOS CI。

## 维护验证（2026-12-13）

本轮基于与远端一致的 `40cb570`，没有未提交的上轮维护改动。
只补充 `tests/test_task_system.py` 的五项读取异常回归，并更新本路线图。
已提出的解绑重试方案仍待确认，本轮不修改公共实现、依赖或公开接口。

- 每例先创建两个真实任务文件，将故障任务排在正常任务之后；覆盖损坏 JSON、JSON 数组、文件内 ID 不匹配、无效状态，以及仅在目标文件读取时注入的 `PermissionError`。
- 通过实际 `list_tasks` / `TaskStore.list` 调用验证错误向上传递，不返回残缺列表；失败后两份文件原字节保持不变，正常任务仍可读取。人工恢复目标文件后，完整列表及原 Worktree 绑定恢复可读；权限异常还核对了原异常对象继续传递。
- 在独立 Python 3.12.15 环境、隔离源码副本和独立 `BARELOOP_HOME` 下，`python -m pytest -q tests/test_task_system.py tests/test_worktree.py` 为 61 passed in 6.40s；`python -m pytest -q` 为 376 passed in 14.08s，均无警告。依赖按原 `uv.lock` 离线安装，项目 `.venv` 未改。
- 独立进程内故意让列表跳过读取或校验失败的任务，新增五例均因 `DID NOT RAISE` 产生预期失败；实验只替换内存中的方法，已核验生产源码与基准一致。该实验用于验证测试有效性，不代表当前实现吞掉了这些错误。
- `ruff check .`、`ruff format --check .`、`git diff --check` 和离线 sdist / wheel 构建通过。本轮正式测试及项目检查没有失败。
- 差异审查覆盖两份文件、任务读取与枚举、公开包装及 Worktree 消费路径；未新增测试依赖，也未启动真实 Agent 或调用模型。两项用户未跟踪文件保持原样。

下一步：先完成已提出的解绑重试修复确认，再处理 TaskStore 目录枚举错误。本轮只覆盖已枚举文件，尚未修复目录无法枚举时静默返回空列表的问题；未验证 Windows。提交推送后核验远端 SHA 与 Ubuntu／macOS CI，回滚可对本轮测试与路线图提交执行 `git revert`。

## 维护验证（2026-12-12）

本轮基于与远端一致的 `417301d`，没有未提交的上轮维护改动。
只补充 `tests/test_worktree.py` 的六项删除前检查回归，并更新本路线图；
12 月 11 日的解绑重试候选仍待确认，本轮不修改公共实现、依赖或公开接口。

- 两项符号链接回归：用真实 `git worktree move` 将 checkout 移到管理目录外，再从原路径创建符号链接；普通和强制删除均被拒绝，外部文件、Git 注册、分支和任务文件原字节保持不变。
- 四项注册表回归：只在 `git worktree list --porcelain` 的子进程调用注入超时或权限异常，分别验证普通／强制删除保留 checkout、分支及任务文件；撤销故障后真实删除成功，任务解绑。
- Python 3.12.15：隔离源码副本执行 `python -m pytest -q tests/test_worktree.py`，32 passed in 5.25s；`python -m pytest -q`，371 passed in 14.03s，两次均无警告。
- 在独立进程内分别去掉路径边界检查、忽略注册表读取错误，新测试产生 2、4 项预期失败，均因真实临时 checkout 文件被删除而失败。实验只修改内存中的函数，已核验磁盘源码未变；实验导入顺序产生 `PytestAssertRewriteWarning` 和非终端提示，不影响上述保护断言。
- `ruff check .`、`ruff format --check .`、`git diff --check` 与离线 sdist / wheel 构建通过。首次 Lint 有一行超过 100 字符，拆行后通过。
- 首次测试未开始：旧临时环境缺少 `pyvenv.cfg`，解释器使用全局安装且无法导入 `pytest`。已按原 `uv.lock` 通过 `uv sync --locked --offline --all-groups --python 3.12` 新建本轮专用临时环境后完成验证；项目 `.venv` 和旧环境未改。
- 差异审查覆盖两份文件和实际路径解析、Git 查询及删除调用链；本轮是现有保护的测试覆盖改进。测试仅操作临时仓库，未启动真实 Agent 或调用模型，两项用户未跟踪文件保持原样。

下一步：已有解绑重试方案确认后单独应用并重新验证，再处理 TaskStore 目录枚举错误；Windows 和恶意外部竞态仍未验证。本轮提交推送后单独核验远端 SHA 与 Ubuntu／macOS CI；撤销本轮可对测试与路线图提交执行 `git revert`。

## 维护验证（2026-12-11）

本轮基于与远端一致的 `1557c44`，没有未验收的上轮维护改动。
继续处理删除后的任务存储故障，在隔离副本完成候选实现和五项真实 Git 回归；
主仓库当前仅新增诊断方案并更新路线图，公共实现和新增测试尚未应用。

- 基准新增五例：5 failed，分别覆盖正常删分支、保留分支、未合并分支下的解绑保存失败，以及任务 JSON 损坏、文件读取失败。另独立复现存储恢复后重试仍返回不存在，确认路径与注册消失而任务绑定未变。
- 候选将已枚举任务文件的读取前置，逐项记录解绑保存失败；路径与注册都不存在时允许重试清除残留绑定，不删除分支，即使 `force=True` 也保留分支。候选没有新增依赖、Schema 或自动 GC。
- Python 3.12.15：候选 Worktree 定向 31 passed in 4.95s，完整 370 passed in 12.89s；文档交付基准源码完整 365 passed in 12.11s。以上测试均报告 2 条既有 `importlib.metadata` 弃用警告，未屏蔽。
- 候选 Ruff、格式和 sdist / wheel 构建通过；首次两行超长，换行后复查通过。独立功能审查 55 项相关测试通过，安全审查 31 项 Worktree 测试通过，均未发现本次新增阻塞问题。
- 文档交付单独通过 Ruff、格式、差异检查及离线构建；逐文件核对 sdist 和 wheel，确认方案已包含、源码仍为基准，未夹带用户文件。首次归档检查误读构建目录的 `.gitignore`，限定归档类型后通过。
- 审查确认既有 `TaskStore.list` 在目录无法列举时可能静默返回空列表；候选不覆盖该故障，不能承诺所有存储异常都会阻止删除。根因、验收、边界及回滚见[诊断与方案](docs/maintenance/2026-12-11-worktree-unbind-retry.md)。

下一步：确认方案后应用候选并单独提交推送；之后在 TaskStore 层处理目录枚举错误，再推进 GC。两项用户未跟踪文件保持原样，候选测试通过不表示主分支已修复。

## 维护验证（2026-12-10）

本轮基于与远端一致的 `8403593`，没有遗留的未提交维护改动。
沿任务存储失败恢复方向，补充 `tests/test_task_system.py` 的两项参数化回归并更新本路线图。
这是既有原子保存行为的测试覆盖改进，未改变生产代码、依赖或公开接口。

- 临时文件写入一半后注入 `ENOSPC`，以及临时文件写完后在替换步骤注入 `EACCES`；验证原异常传递、原任务字节和 Worktree 绑定不变、依赖它的其他任务不变、无临时文件残留，撤销故障后更新可正确保存。
- 复用 Python 3.12.15 环境，在 `git archive` 导出的源码副本中设置独立 `BARELOOP_HOME`：`python -m pytest -q tests/test_task_system.py`，24 passed in 1.86s；`python -m pytest -q`，365 passed in 13.32s。两次均有 2 条既有 `importlib.metadata` 弃用警告，未屏蔽。
- 内存中分别模拟“直接覆盖原文件”和“省略临时文件清理”，新增两例对每个错误变体均产生 2 项预期失败。前者识别原文件损坏或替换错误未传播，后者识别临时文件残留。直接覆盖实验首版误保留临时替换步骤，失败在准备阶段，未作为有效证据；更正实验后才核对上述断言。主仓库和隔离副本的生产源码未被修改。
- `ruff check .`、`ruff format --check .`、`git diff --check` 和 `uv build --offline --python 3.12 --out-dir <临时目录>` 均通过，101 个 Python 文件格式合规，sdist / wheel 构建成功。推送后单独核验新提交的远端 SHA 与 Ubuntu / macOS CI。
- 测试复用现有临时存储 fixture，未启动真实 Agent、调用模型或连接共享服务；两项用户未跟踪文件保持原样。

下一步：基于这份存储层基线设计 Worktree 删除后解绑写入失败的恢复方案。本轮不代表跨 Git / TaskStore 操作已具备事务或重试恢复，也未验证磁盘断电持久性、清理步骤自身失败或 Windows。撤销本轮可对对应测试与路线图提交执行 `git revert`。

## 维护验证（2026-12-09）

本轮基于与远端一致的 `393f83e`，检查删除阶段的失败恢复。
确认分支未合并或引用锁定时，工作树已删除，但函数提前返回，跳过任务解绑；
重试只返回“不存在”。诊断文档先以 `5f3ea37` 提交推送，Ubuntu / macOS CI 均通过；
用户随后明确批准应用修复、审查后提交推送，现已应用通过独立审查的同一份实现和回归测试。

- 基准加两项真实 Git 回归：2 failed，均在任务持久化解绑断言失败；目录、注册和分支状态已先核验。
- 修复保留分支失败提示，执行原有解绑循环后再返回；不改变强制删除参数或依赖。Python 3.12.15 定向 26 passed，候选隔离全量 363 passed in 12.22s；Lint、格式、sdist / wheel 构建通过。
- 独立只读审查未发现本次改动新增问题；Python 3.14.8 独立定向 26 passed，基准两例再次复现失败。报告明确保留 TaskStore 异常、Git 查询失败和历史悬空绑定等未覆盖边界。
- 应用后核验源码与已审候选一致，在隔离副本再次执行完整回归：363 passed in 13.63s。Python 3.12 测试均有 2 条 `importlib.metadata` 弃用警告，未屏蔽；前述基准红灯为预期失败，首次 Lint 超长行已修正并复查通过。
- 详细根因、修复范围、验收和回滚见[修复报告](docs/maintenance/2026-12-09-worktree-partial-removal.md)；两项用户未跟踪文件保持原样。修复提交的远端 SHA 和托管 CI 在推送后另行核验，不能用诊断文档提交的 CI 代替。

下一步：梳理删除过程中 TaskStore 写入失败的恢复方案；历史绑定修复和自动 GC 仍未实现。撤销本轮修复可对独立修复提交执行 `git revert`。

## 维护验证（2026-12-08）

本轮基于与远端一致的 `c967cba`，仅修改 `tests/test_worktree.py` 和本路线图。
此前没有未提交的维护改动；Shell 公共实现方案仍待确认。本轮补充 GC 所需的创建失败验收，不启用自动清理。

- 新增 3 个场景：Git 创建成功后报告错误；任务保存失败且工作树回滚失败；任务保存失败且分支回滚失败。
- 复用 `git_task_store` 的临时真实 Git 仓库，仅在指定故障点注入失败，其余 Git 命令真实执行。逐项验证错误提示、残留目录和注册信息、分支提交及任务文件原始字节，确保没有误报回滚成功或持久化错误绑定。
- 按 `uv.lock` 离线创建独立 Python 3.12.15 环境，在不含 `.git` 的源码副本中设置独立 `BARELOOP_HOME`：`python -m pytest -q tests/test_worktree.py`，24 passed in 4.48s；`python -m pytest -q`，361 passed in 13.92s。本轮两次测试均未报告警告。
- 在隔离副本故意屏蔽回滚失败和 Git 残留产物报告，新测试分别产生 2、1 项预期失败。恢复源码并确认与基准一致后执行上述全量回归；这些预期失败用于验证测试有效性。
- `ruff check .`、`ruff format --check .`、`git diff --check` 通过；`uv build --offline --python 3.12 --out-dir <临时目录>` 的 sdist / wheel 构建通过。未修改依赖或项目 `.venv`。
- 差异审查覆盖两份文件及创建／回滚调用链，未发现本轮新增问题；两项用户未跟踪文件保持原样。推送后的托管 CI 结果另行核验，不以本地通过代替。

下一步：继续补齐删除阶段的中断恢复与重试验收，再推进 GC 方案；Windows 尚未验证。撤销本轮可对对应测试与路线图提交执行 `git revert`。

## 维护验证（2026-12-01）

本轮只修改 `tests/test_worktree.py` 和本路线图，基于已同步远端的 `9f14e73`。
Shell 清理候选仍按原方案待确认；本轮继续完成独立的 Worktree 可靠性测试，没有修改公共实现、依赖或公开接口。

- 新增 5 个场景：默认删除保留已跟踪修改和未跟踪文件；普通及单次强制删除均保留手动锁定的工作树；`delete_branch=False` 保留带未合并提交的分支，同时移除工作树和任务绑定。
- 检查文件内容、Git 工作树注册表、分支提交和任务绑定的实际状态，复用现有 `git_task_store` 隔离仓库、目录和 Task 存储，不用测试替身代替真实 Git 删除。
- Python 3.12.15：定向 `python -m pytest -q tests/test_worktree.py`，21 passed；隔离全量 `python -m pytest -q`，358 passed in 11.63s。两次均报告 2 条 `importlib.metadata` 的 `DeprecationWarning: Implicit None on return values is deprecated and will raise KeyErrors.`，未屏蔽警告。
- 在隔离副本中分别注入“默认也强制删除”“重复强制参数绕过工作树锁”“忽略保留分支参数”三种错误，相关测试分别产生 2、1、1 项预期失败。随后恢复源码并核验与基准一致，再运行上述完整回归；主仓库产品代码未被修改。
- `ruff check .`、`ruff format --check .`、`git diff --check` 通过；首次格式检查指出一个断言换行，修正后通过。`uv build --offline --python 3.12 --out-dir <临时目录>` 的 sdist / wheel 均成功。
- 差异审查覆盖新增测试及实际创建／删除调用链，未发现本轮新增问题。测试中的 Git 写操作仅发生在临时仓库；两项用户未跟踪文件保持原样。

本轮为测试覆盖改进，不将既有保护行为称为新产品功能。回滚时仅撤销本轮测试与路线图提交。
下一步：继续准备 Worktree GC 的失败恢复验收和 Windows 兼容方案；Shell 候选确认后单独应用、验证并交付。

## 维护验证（2026-11-29）

检查跨平台进程清理前，先复现当前 Unix 实现的超时资源残留问题。
基准 `main` / `4cbcd85` 与远端一致，没有上轮未提交的维护改动。
本轮主仓库仅新增诊断文档并更新路线图；公共 Shell 实现和新增测试仍在隔离候选中，未应用。

- 基准实现加回归用例：Python 3.12.15，3 failed、3 passed；三个失败分别确认子进程残留或 Shell 未完成回收。
- 隔离候选最终全量 360 passed，7 项定向测试、Lint、格式和 sdist / wheel 构建通过；独立审查发现的清理超时返回契约问题已修正并通过复审。详情记录在[诊断与方案](docs/maintenance/2026-11-29-shell-timeout-cleanup.md)，此结果不表示候选已应用。
- 本轮实际文档提交的基准源码在隔离副本中全量 353 passed in 9.81s；主仓库 Lint、格式和 `git diff --check` 通过。
- 两项用户未跟踪文件保持原样。未更改依赖、公开接口或用户环境；Windows 尚未验证。

下一步：确认共享 Shell 修复方案后应用候选，重新核对实际提交范围并完成推送和托管 CI 验证。

## 维护验证（2026-11-28）

本轮仅修改 `tests/test_optimizations.py`、`tests/test_worktree.py` 和本路线图，处理上轮审查发现的测试隔离问题；没有修改产品实现或依赖。

### Bug 修复报告

- **现象**：在 macOS / Python 3.12.15 上，将 `main` 的 `2ab5ebc` 源码导出到无 `.git` 的临时目录后，执行旧 `test_worktree_lifecycle_cleanup` 得到 1 failed；实际错误为 `Error: cannot read Git worktree registry: fatal: not a git repository (or any of the parent directories): .git`，而测试期待 `does not exist`。
- **根因（已确认）**：旧测试在 `tests/test_optimizations.py` 中声明但没有使用 `tmp_path` / `monkeypatch`，直接调用真实 `remove_worktree`。该函数使用默认 `WORKTREE_DIR` 和 Task 锁，并在当前目录查询 Git 注册表，因此测试依赖运行位置。代码检查还确认：若默认目录碰巧存在同名工作树，调用链会尝试清理它；未在用户真实工作树上做破坏性复现。
- **修复**：将非法名称和不存在名称的检查迁到 `tests/test_worktree.py`，复用 `git_task_store` 隔离仓库、Git CWD、Task 存储、锁文件与 Worktree 路径，并断言注册表不变。新增真实删除用例检查目标目录、分支、任务绑定全部清理，同时保留另一工作树及其绑定。不新增 fixture 模块，也不用 mock 掩盖真实 Git 行为。
- **验证**：
  - 在 `git archive 2ab5ebc` 导出的源码副本中，仅覆盖本轮两份测试文件；`PYTHONPATH` 指向副本源码，`BARELOOP_HOME` 指向临时目录，副本始终不含 `.git`。
  - 同一 Python 3.12.15 环境执行 `python -m pytest -q`：353 passed in 12.90s；覆盖旧测试失败条件和真实创建／删除流程。
  - `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .`、`git diff --check` 通过；初次格式检查指出一处断言换行，调整后复查通过，最终无失败检查。
  - 隔离副本执行 `uv build --offline --python 3.12 --out-dir /tmp/bareloop-test-isolation-arpaz4s5/dist`，sdist / wheel 均成功。
- **同类排查**：搜索全部测试中的 `remove_worktree`、`create_worktree`、`WORKTREE_DIR`、`TASK_LOCK_PATH`；原来唯一未隔离的清理测试已迁移，现有创建／回滚测试均使用同一临时仓库 fixture。
- **预防**：后续 Worktree 删除回归复用 `git_task_store`，不以“名字应该不存在”代替隔离。无 Git 元数据的源码副本全量回归可暴露对外部仓库状态的意外依赖。
- **回滚**：对本轮提交执行 `git revert <本轮提交 SHA>`，只撤销这三份文件的变更；两项用户未跟踪文件不包含在提交内。

下一步：继续梳理 Windows 文件锁与进程清理方案。推送后核验远端提交及对应 Ubuntu / macOS CI；未调用真实模型或验证 Windows。

## 维护验证（2026-11-27）

本轮检查跨平台 Shell 调用链时，优先处理了已在 macOS 复现的 Teammate 命令执行故障。
改动仅涉及 `src/bareloop/agent_team/index.py`、`tests/test_agent_team.py` 和本路线图。

### Bug 修复报告

- **现象**：在 macOS / Python 3.14.8、`main` 分支上，为 Teammate 提供有效任务目录后，经 `_run_teammate_tool` 执行 `pwd` 返回 `Error: TypeError: run_bash() got an unexpected keyword argument 'shouldBack'`；命令未启动。HEAD 为 `17b818567e21a6318270fdd7a9183596cc7d66db`，`git show HEAD` 确认该问题已存在于基准代码。
- **根因（已确认）**：`TeammateRuntime.bash` 无条件转发 `shouldBack=False`，但 `tools/shell.py` 中 `run_bash` 仅接受 `command/cwd/timeout`，Python 因参数不匹配抛出异常；`_run_teammate_tool` 将其转为错误结果。旧参数转发测试使用接受 `shouldBack` 的替身，因此未检验真实函数契约。Teammate 工具 Schema 在 `agent_team/config.py` 中本就只保留 `command`。
- **修复**：内部方法收敛为 `bash(command)`，向 Shell 传入命令和任务目录。调用点检索确认生产代码仅通过该实例的工具映射使用它，包导出不包含此内部类。不采用给底层 Shell 添加兼容参数或新增后台机制的方案；共享 Shell、公开工具 Schema 和依赖均无需修改。
- **验证**：
  - 修复前：`.venv/bin/pytest -q tests/test_agent_team.py -k 'teammate_bash_executes_real_shell or cwd_tool_handlers_forward_all_parameters'`，3 failed、20 deselected；两项新增真实 Shell 用例及签名约束替身均复现错误。
  - 修复后：`.venv/bin/pytest -q tests/test_agent_team.py tests/test_runtime.py -k 'teammate or cwd_tool_handlers or shell or bash'`，11 passed、103 deselected in 1.46s（Python 3.14.8）。
  - 完整回归：`UV_PROJECT_ENVIRONMENT=/tmp/bareloop-macos-ci.3qo85d/venv UV_OFFLINE=1 uv run --locked pytest -q`，324 passed in 10.46s（Python 3.12.15），含上轮文件锁进程测试。
  - `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .` 通过，99 个 Python 文件格式合规；`uv build --offline --python 3.12 --out-dir /tmp/bareloop-teammate-n3nlxn_c/dist` 的 sdist / wheel 构建通过；`git diff --check` 通过。最终无失败检查。
- **同类排查**：检索全部 `run_bash`、`shouldBack`、`TeammateRuntime` 调用，并核对 Teammate 的 `read/write/edit/glob` 参数。主 Agent / subagent 的 dispatcher 已在前台调用前移除 `shouldBack`，其他转发未发现同类不匹配；独立只读核查结论一致。Windows 的 `fcntl` 与 Unix 进程组兼容问题仍待后续方案，本轮没有扩大修复范围。
- **预防**：参数转发测试使用 `create_autospec` 按真实函数签名校验；新增测试经 `_run_teammate_tool` 调用真实 Shell，覆盖含空格的任务目录及退出码 7 的错误输出，不再只验证替身。
- **回滚**：仅撤销上述三文件的本轮差异，保留此前修改。修改前副本及本轮差异补丁保存在 `/tmp/bareloop-teammate-n3nlxn_c/`；补丁尚在时，可先执行 `git apply --check -R /tmp/bareloop-teammate-n3nlxn_c/maintenance.patch`，通过后再执行同命令去掉 `--check`。临时目录被清理后需按本轮差异手工撤销，勿还原整份既有路线图。

所有改动保留为本地修改，未提交或推送；未启动真实 Agent、未调用模型、未执行托管 CI 或 Windows 测试。
下一步：继续形成 Windows 文件锁与进程清理的最小兼容方案；本轮 Shell 修复不代表跨平台支持已经完成。

## 维护验证（2026-11-26）

本轮仅新增 `tests/test_task_lock_processes.py` 并更新本路线图；未修改公共实现或依赖，保留此前改动与用户未跟踪文件。
测试以 Pipe 消息同步、非阻塞文件锁探测及有限超时验证行为，不使用固定 sleep 判断竞争；失败时也会回收测试创建的子进程。

- Python 3.14.8：`.venv/bin/pytest -q tests/test_task_lock_processes.py`，3 passed in 1.81s。
- 复用临时 Python 3.12.15 环境，以 `UV_PROJECT_ENVIRONMENT=/tmp/bareloop-macos-ci.3qo85d/venv UV_OFFLINE=1 uv run --locked pytest -q` 执行完整回归：322 passed in 11.26s。
- `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .`：通过，99 个 Python 文件格式合规。
- `uv build --offline --python 3.12 --out-dir /tmp/bareloop-task-lock.NOzEWD/dist`：sdist 与 wheel 均构建成功；`git diff --check` 通过。
- 本轮无失败检查；未调用真实模型、未执行托管 CI，未在 Windows 运行。互斥探测使用 `fcntl`，Windows 适配时需更换平台相关探测并保留同等验收条件。

下一步：将上述跨进程互斥和退锁要求纳入 Windows 文件锁适配方案，公共实现修改仍需确认。撤销本轮只需删除新增测试文件及本轮路线图内容，不还原其他改动。所有改动保留为本地修改，未提交或推送。

## 维护验证（2026-11-25）

本轮仅在 `.github/workflows/ci.yml` 增加两个检查步骤，并更新本路线图。
此前 macOS 任务、既有代码改动和用户未跟踪文件均保留。

- 复用上一轮的临时 Python 3.12.15 环境，通过 `UV_PROJECT_ENVIRONMENT` 与 `UV_OFFLINE=1` 执行 `uv run --locked pytest -q`：319 passed in 8.77s。
- 同一环境的 `uv run --locked ruff check .`、`uv run --locked ruff format --check .`：通过，98 个 Python 文件格式合规。
- `uv build --offline --python 3.12 --out-dir /tmp/bareloop-ci-gates.1qacAZ/dist`：sdist 与 wheel 均构建成功。
- PyYAML 解析及结构断言通过：新增步骤会正常传播失败状态，原有 Ubuntu 步骤和触发条件保留，macOS 安装与测试命令保持不变；`git diff --check` 通过。
- 本轮检查均通过；未执行托管 GitHub Actions 或 Windows 验证。本地 macOS 结果不能代替 Ubuntu runner 验证，工作流仍是未提交的本地修改。

下一步：继续梳理 Windows 文件锁与进程清理的最小兼容方案；大目录扫描剪枝仍待此前方案确认。撤销本轮只需移除新增的 `Check Formatting`、`Build Distributions` 两个步骤及本轮路线图记录，保留前轮改动。

## 维护验证（2026-11-24）

本轮仅修改 `.github/workflows/ci.yml` 和本路线图，保留此前未提交改动及未跟踪文件。
按最小改动原则复用现有 Actions 与测试命令，不新增依赖或测试框架。

- 原项目环境（macOS / Python 3.14.8）：`.venv/bin/pytest -q`，319 passed。
- 临时环境（macOS / Python 3.12.15）：离线执行 `uv sync --locked --all-groups --python 3.12`，随后 `uv run --locked pytest -v`，319 passed；通过 `UV_PROJECT_ENVIRONMENT` 隔离，未替换项目 `.venv`。
- `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .` 通过，98 个 Python 文件格式符合要求。
- `uv build --offline --python 3.12 --out-dir <临时目录>`：sdist 与 wheel 构建通过。
- 使用现有 PyYAML 解析工作流，确认既有触发条件及 Ubuntu 任务保持不变、新任务包含 Python 3.12 安装与完整测试步骤；`git diff --check` 通过。
- 未执行托管 GitHub Actions，也未验证 Windows；本机没有 `actionlint`，YAML 解析和结构检查不能替代托管工作流运行。

下一步：明确 Windows 文件锁（当前使用 `fcntl`）与进程组清理的兼容方案，再推进终端适配；大目录扫描剪枝仍按此前方案等待确认。所有改动保留为本地修改，未提交或推送。
