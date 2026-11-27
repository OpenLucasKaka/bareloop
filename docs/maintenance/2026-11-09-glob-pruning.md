# Bug 修复报告：忽略目录仍被遍历

日期：2026-11-09。状态：根因已确认，公共实现的修改待用户确认。

## 现象

环境为 macOS、Python 3.14.8，检出分支 `main`，HEAD 为
`17b818567e21a6318270fdd7a9183596cc7d66db`。调查对象是包含 11 月 8 日
`.bareloopignore` 功能的本地未提交工作区，不是已经发布的版本。

执行 `run_glob("**/*.txt", cwd=临时工作区)`，即使 `node_modules/` 已在默认
忽略规则中，搜索仍会进入它的子目录。无异常报错，三个实验的结果均为 `(no matches)`。

| 被忽略的依赖包数 | os.scandir 总调用数 | node_modules 内调用数 |
| --- | --- | --- |
| 0 | 4 | 0 |
| 10 | 46 | 42 |
| 100 | 406 | 402 |

每个依赖包包含一个空 `lib/` 子目录；另有一个空 `src/` 目录。
这些计数证明了冗余遍历，并不代表真实大型仓库的耗时或优化后的速度。

## 根因

1. **已确认**：`src/bareloop/tools/filesystem.py:113` 调用标准库
   `glob.iglob(..., recursive=True)`，由它完成递归遍历。
2. **已确认**：同文件第 118 行才调用 `_is_ignored`，此时匹配项已经由遍历器产出，
   过滤不会阻止继续扫描被忽略目录。上述 `os.scandir` 计数独立验证了这一行为。
3. **已确认**：用 `git show main:src/bareloop/tools/filesystem.py` 核对了分支基线，
   基线也使用标准库递归 glob，但尚无忽略规则。11 月 8 日的本地改动新增的是结果过滤，
   未实现目录剪枝。现有 `tests/test_filesystem_ignore.py` 验证的是返回结果、忽略规则和
   路径边界，未检查进入了哪些目录。
4. **推断**：当被忽略的依赖或缓存目录更大时，额外遍历会增加搜索耗时。
   本轮只测目录访问次数，没有声称已经测得真实仓库延迟。

## 修复方案（待确认）

按 ponytail 的最小改动原则，只调整公共文件工具的遍历入口，复用现有的
`_ignore_patterns`、`_is_ignored` 与工作区边界校验。

- 在 `src/bareloop/tools/filesystem.py` 中提供可剪枝的局部遍历实现：进入目录前检查
  请求路径及解析后的目标路径；命中忽略规则或位于工作区外时，不扫描该目录。
- 保持 `run_glob(pattern, cwd)` 的接口，保留排序、隐藏文件、文件/目录模式、相对路径与
  绝对路径的现有行为；用标准库 glob 在无忽略规则的临时样例上做结果对照。
- 在 `tests/test_filesystem_ignore.py` 补充目录访问断言，覆盖默认忽略目录、自定义
  目录规则、直接从忽略目录开始的模式、符号链接目标，以及正常目录仍可搜索。
- 同步更新中英文 README 和路线图，再运行完整测试、Lint、格式检查与构建。

验收条件：上述临时目录实验的 `node_modules` 内扫描次数降为 0；新增忽略目录不增加
被忽略子树的扫描量；所有现有返回结果和边界测试保持通过。

不采用全局替换 `glob`/`os.scandir` 的生产方案，因为这些工具会被多个 Agent 线程调用。
不增加缓存或依赖，因为问题是遍历时机，缓存还会影响当前忽略规则的即时生效行为。

本轮仅新增本报告并更新路线图，未修改公共实现或测试。根据用户提供的全局
`AI-BUG-003`，公共代码修改需要先给方案、等待确认。

## 验证

本轮已执行：

```text
.venv/bin/pytest -q                  319 passed in 8.47s
.venv/bin/ruff check .               All checks passed
.venv/bin/ruff format --check .      97 files already formatted
git diff --check                    通过
```

未启动交互应用、未连接数据库或真实模型，也未修改本机环境配置。
尚未实现剪枝，因此不能声称冗余扫描已消失。

以下复现只创建并自动清理临时目录，在进程内记录目录扫描次数：

```bash
.venv/bin/python - <<'PY'
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bareloop.tools.filesystem import run_glob

original_scandir = os.scandir
for count in (0, 10, 100):
    with TemporaryDirectory(prefix="bareloop-glob-scan-") as directory:
        root = Path(directory).resolve()
        (root / "src").mkdir()
        for index in range(count):
            (root / "node_modules" / f"package-{index}" / "lib").mkdir(parents=True)
        scanned = []

        def trace_scandir(path):
            scanned.append(Path(path).relative_to(root).as_posix())
            return original_scandir(path)

        with patch("os.scandir", trace_scandir):
            output = run_glob("**/*.txt", cwd=root)
        assert output == "(no matches)"
        ignored_scans = sum(
            name == "node_modules" or name.startswith("node_modules/")
            for name in scanned
        )
        print(json.dumps({
            "ignored_packages": count,
            "directory_scans": len(scanned),
            "ignored_directory_scans": ignored_scans,
            "result": output,
        }))
PY
```

## 同类排查

- `src/bareloop/tools/registry.py:128` 将 `glob` 注册到同一个 `run_glob`，并允许
  subagent 使用；`src/bareloop/agent_team/index.py:208` 的 Teammate 包装也调用它。
  因此修改会影响多类 Agent，属于公共实现。
- 搜索了整个 `src/bareloop` 中的 `.glob()`、`.rglob()`、`os.walk`、`os.scandir`
  和 `run_glob`。其他匹配位于 Task、Memory 和 Eval，用于固定层级的状态/样例枚举，
  未发现同样的递归后过滤结构；不扩大修改范围。
- `run_read` 会在读取文件正文前检查忽略规则，没有递归遍历，不需要这次性能改动。

## 预防

确认后补充基于目录访问次数的回归测试，而不是依赖容易波动的运行耗时阈值。
仍需在真实大仓库上另行测量延迟，才能给出速度提升结论。

## 回滚

本轮没有产品代码修改或环境变更。若撤销本轮文档：删除本报告，移除 `ROADMAP.md`
中的“大目录扫描剪枝”条目，并将最后更新日期恢复为 `2026-11-08`。保留此前所有
未提交功能和用户文件，不对整个工作区执行还原。
