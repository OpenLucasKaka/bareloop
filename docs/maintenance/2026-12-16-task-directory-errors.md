# Task 目录枚举失败的错误传播方案

日期：2026-12-16

基准：`main` / `35ddafc1c6beb2c2d63a1ac6209cd6a02f61a4bc`

状态：基准问题已复现，隔离候选已完成实现与验证；公共实现修改待确认。
本轮主仓库仅交付本方案和路线图，不代表下面的候选已应用。

## Bug 修复报告

- **现象（已确认）**：macOS / Python 3.12.15 中，在临时 TaskStore 创建带
  Worktree 绑定的任务，将任务目录临时改为 `0300`（允许写入和进入、不允许列举）。
  直接 `Path.iterdir()` 抛出 `PermissionError`（errno 13），而基准
  `TaskStore.list()` 返回 `[]`，工具适配器 `run_list_tasks()` 返回 `No tasks`。
  实验始终在 `finally` 恢复临时目录原权限；恢复后原任务及绑定完整可读。
- **根因（已确认）**：目标分支的 `TaskStore.list` 使用 `root.exists()` 判断缺失，
  在任务锁内通过 `root.glob("task_*.json")` 枚举。实际使用的 Python 3.12.15
  标准库 `_WildcardSelector._select_from` 在扫描目录时捕获 `OSError` 并跳过结果；
  因此扫描失败表现为空任务集合。故障注入分别使用 `EACCES` 和 `EIO`，
  两项新增回归均因 `DID NOT RAISE OSError` 失败，确认不只影响权限错误。
- **修复方案（待确认）**：使用 `root.stat()` 检查根目录，仅在
  `FileNotFoundError` 时保留缺失目录返回空列表的行为；其他访问异常继续传播。
  在原任务锁内通过 `iterdir()` 列举直接子项，按原名称模式筛选并排序后加载。
  枚举和文件加载的异常均不转换为空列表，不新增依赖、Schema 或函数参数。
- **未采用的方案**：不在 `glob` 前额外做一次探测，再调用仍会吞错误的扫描；
  不捕获全部异常返回空列表；不把 `task_*.json` 缩窄成合法 ID 正则，
  否则格式错误的任务文件会被悄悄隐藏。也不通过修改目录权限或用户配置规避问题。
- **验证**：六项新增回归对旧代码得到 2 failed、4 passed；候选完整 387 passed。
  候选在相同真实目录权限故障下，TaskStore 与工具适配器均抛出 `PermissionError`；
  恢复权限后完整任务列表及绑定可读，文件原字节不变。具体结果见下表。
- **同类排查**：核对 TaskStore 列表、任务工具适配器、Owner 查询、Teammate 待领取扫描、
  Worktree 创建的绑定检查及删除后的解绑。它们共用此枚举入口，候选让存储故障
  显式传播；不改变调用方对错误的包装方式。其他模块的 glob 用途不属于任务存储，
  本轮不修改。
- **预防**：应用时一并加入权限及 I/O 错误回归，保留缺失目录、文件筛选、
  无效任务文件名与恢复读取的兼容验收。已有的损坏 JSON、读取失败测试继续执行。
- **回滚**：文档交付可对对应提交执行 `git revert`；候选批准后单独提交，
  如需撤销则 revert 该实现提交。没有用户配置或真实任务目录权限变更需要恢复。

## 候选实现与验收

候选仅修改 `src/bareloop/task_system/model.py` 与 `tests/test_task_system.py`。
`TaskStore.list` 的完整候选方法如下：

```python
def list(self) -> list[Task]:
    root = self._root()
    try:
        root.stat()
    except FileNotFoundError:
        return []
    with task_lock():
        paths = sorted(
            path
            for path in root.iterdir()
            if path.name.startswith("task_") and path.name.endswith(".json")
        )
        return [self.load(path.stem) for path in paths]
```

四项故障回归覆盖根目录状态读取、目录枚举两个位置各自发生 `EACCES` 或 `EIO`。
分别经 `list_tasks` 和 `run_list_tasks` 检查同一原异常对象继续传递，
然后核验两个任务文件未变、恢复后完整列表与 Worktree 绑定可读。
另两项检查缺失目录不被创建、无关和嵌套文件被忽略，以及匹配模式但 ID 无效的
文件仍明确报错。注入只针对临时任务目录；兼容 pathlib 使用 listdir 或 scandir
的不同实现，不用替换 `TaskStore.list` 本身来制造结果。

| 对象 | 验证 | 结果 |
| --- | --- | --- |
| 基准新增回归 | `python -m pytest -q --tb=short tests/test_task_system.py -k 'directory_errors or missing_directory_and_filename or invalid_task_filename'` | 2 failed、4 passed、32 deselected |
| 候选完整测试 | 隔离源码执行 `python -m pytest -q` | 387 passed in 19.71s，无警告 |
| 候选真实权限故障 | 临时目录 `0300`，分别调用列表和工具适配器，随后恢复权限 | 均抛出 PermissionError，数据不变，恢复成功 |
| 候选检查 | Ruff Lint、格式、离线 sdist / wheel 构建及归档逐文件比对 | 全部通过，未夹带本地用户文件 |
| 文档交付基准源码 | 独立源码副本执行 `python -m pytest -q` | 381 passed in 16.15s，无警告 |

独立只读审查未发现新增问题，核对了候选文件摘要及上下游错误处理。
独立 TaskStore 回归 38 passed in 1.05s；旧代码的新增六例再次得到
2 failed、4 passed，真实目录权限故障及恢复验证通过。
审查另核对 12 种文件名和类型，候选筛选与原 glob 在当前 POSIX 环境一致。
审查未将主责完整测试或构建结果计作独立运行，也未声称验证其他 Python 版本。

测试环境使用原 `uv.lock` 离线安装的 Python 3.12.15，独立 `BARELOOP_HOME`，
`PYTHONPATH` 指向对应源码副本；项目 `.venv`、用户 Git 配置与未跟踪文件不变。
两次直接权限诊断的模块导入均出现非终端提示，正式 pytest 没有该提示；
基准两项红灯是预期复现，不计为候选通过。未启动真实 Agent 或调用模型。

## 边界与后续

- 本候选修复存储层错误被隐藏的问题，不能保证 Worktree 删除前检查存储。
  当前主分支仍在 Git 删除后才读取任务列表；目录访问失败将继续向上传递，
  但 checkout 可能已经删除。应与 12 月 11 日的
  [解绑重试候选](2026-12-11-worktree-unbind-retry.md) 分别确认、整合验证，
  再宣称具备删除前保护或恢复能力。
- 不消除锁外程序改动目录导致的竞态，不自动修复历史悬空绑定，不启用 GC。
  未验证 Windows、共享文件系统及恶意外部竞态。
- 候选通过不代表主分支已修复；本轮文档提交的 CI 只验证交付分支，
  未来应用修复后须核验实现提交自身的远端 SHA 与 CI。
