# Shell 超时清理诊断与修复方案

日期：2026-11-29

基准：`main` / `4cbcd857f7a03c15d4e7c2ff7d371d9296c9ed7d`

状态：问题已复现；候选补丁在隔离源码副本中验证，公共实现修改待确认。

本文不代表修复已进入主分支，也不代表 Windows 支持已经完成。

## Bug 修复报告

- **现象（已确认）**：命令返回 `Error: Command timed out after 1 seconds` 后，
  它启动的子进程仍可能继续运行并持有文件锁。另一个场景中，强制终止已发出，
  但 Shell 的 `Popen.returncode` 在函数返回时仍为 `None`，没有完成等待回收。
- **根因（已确认）**：
  1. `src/bareloop/tools/shell.py` 的 `run_shell_process` 在 `finally` 中以
     `process.poll() is None` 为清理前提。Shell 退出不代表其子进程已退出；
     子进程继承输出管道时，`communicate` 仍会超时，但清理分支被跳过。
  2. Shell 仍存活时，现有代码发送 `SIGTERM` 并仅等待 Shell。Shell 响应信号退出后，
     `wait` 正常返回，因此不会发送 `SIGKILL`，忽略 `SIGTERM` 的子进程仍存活。
  3. 进入强制终止分支时，代码只发送 `SIGKILL`，没有随后等待回收，也没有显式关闭管道。
- **修复方案（待确认）**：以 `communicate` 是否正常完成决定是否清理。
  未完成时向该调用通过 `start_new_session=True` 创建的进程组发送终止信号，
  随后清理仍存活的组内进程，并有界等待 Shell；最终关闭两个输出管道并移除运行登记。
  最后一次等待仍超时，则保留原命令错误并追加 `Error: Shell did not exit after cleanup signals`。
  正常完成、空输出和非零退出的返回行为保持不变。无需新增依赖、公开参数或进程管理模块。
- **验证**：同一组真实进程回归在基准实现中，三个场景均失败；
  候选实现通过对应场景。测试通过独占文件锁是否释放判断子进程停止，
  不以“主进程退出”或固定等待时间代替验收，失败后的清理只针对测试创建的进程组。
  完整验证结果见下表。
- **同类排查**：检索 `run_shell_process`、`run_bash`、`killpg`、
  `_RUNNING_PROCESSES`、`start_new_session`。前台工具、Teammate 和后台任务共用这一实现；
  未发现另一份独立的进程组终止逻辑。Windows 文件锁和进程终止适配仍是后续工作。
- **预防**：补入真实子进程回归，覆盖 Shell 已退出、先响应终止信号、
  Shell 与子进程都忽略终止信号三种情况。另测正常输出、空输出、非零退出和清理等待超时，
  使“返回超时信息”与“完成资源回收”分别受到检查。
- **回滚**：当前仅交付诊断文档和路线图，撤销对应文档提交即可。
  候选源码未应用到主仓库；若后续批准应用，应单独提交实现和测试，可按该提交执行 `git revert`。

## 验证记录

环境为 macOS。所有进程场景只使用临时文件和测试创建的进程；
未启动业务 Agent、未调用模型服务。

| 验证对象 | 命令或操作 | 结果 |
| --- | --- | --- |
| 本轮实际文档提交的源码范围 | 基准源码副本，仅加入本轮两份文档，`python -m pytest -q` | 353 passed in 9.81s |
| 基准实现与 6 项回归 | Python 3.12.15，`python -m pytest -q --tb=short tests/test_shell_processes.py` | 3 failed，3 passed；两个子进程锁仍占用，一个 Shell 未回收 |
| 最终候选定向回归 | 同一运行时、`python -m pytest -q tests/test_shell_processes.py` | 7 passed |
| 第一版候选完整回归 | 无 `.git` 源码副本、独立 `BARELOOP_HOME`，`python -m pytest -q` | 359 passed；随后独立审查发现清理等待超时会覆盖原错误 |
| 最终候选完整回归 | 相同隔离方式，增加清理等待超时用例 | 360 passed in 13.49s |
| 最终候选静态检查 | `ruff check .`、`ruff format --check .` | 通过，100 个 Python 文件格式合规 |
| 最终候选构建 | `uv build --offline --python 3.12 --out-dir <临时目录>` | sdist、wheel 均成功 |
| 独立只读复审 | 核查最终实现差异及新增边界测试 | 前轮发现已解决，本轮未发现新增问题；未重复全量测试 |

最终候选的清理等待超时用例使用受控进程替身，验证返回契约和资源关闭；
未在真实内核中制造不可回收进程。真实进程测试覆盖前三种常见场景。
托管 CI 的结果应分别对应实际推送的文档提交与未来可能应用的实现提交，
不能用文档提交的 CI 证明候选实现已通过托管验证。

验证准备中发现旧临时 Python 3.12 环境已没有 `pytest`，随后按 `uv.lock`
在新的临时目录离线安装依赖；未修改项目 `.venv` 或依赖声明。
首次源码导出使用系统 Python 时，`tarfile.extractall(filter=...)` 不受支持，
改用项目要求的 Python 3.12 后完成。上述两项属于验证环境问题。
首次暂存检查指出本文件两行 Markdown 尾随空格，随后已移除。

## 影响范围与验收

待应用的实现改动只涉及 `src/bareloop/tools/shell.py`，
新增回归文件为 `tests/test_shell_processes.py`。调用点如下：

| 调用路径 | 预期变化 |
| --- | --- |
| 主 Agent / subagent → dispatcher → `run_bash` | 命令超时后清理同组子进程 |
| Teammate → `run_bash` | 同上，保留任务工作目录和参数契约 |
| `BackgroundManager._run` → `run_shell_process` | 同上，仍以错误文本及失败状态记录超时 |

批准应用后，先核对基准是否发生变化，再运行隔离全量测试、Lint、格式和构建，
按维护约定提交并正常推送 `origin/main`，核验提交 SHA 及 Ubuntu / macOS CI。
不将这项 Unix 行为修复扩展成未经验证的 Windows 支持；
主动脱离该进程组的子进程也不属于本方案的进程组清理范围。
