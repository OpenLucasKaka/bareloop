<div align="right">

**[English](README.md) | [简体中文](README.zh-CN.md)**

</div>

# BareLoop

**一个从基本原理出发、流程透明、兼容 OpenAI API 的 Agent Runtime。**

[![Version](https://img.shields.io/badge/version-0.1.0-22d3ee?style=flat-square)](pyproject.toml)
[![Python](https://img.shields.io/badge/python-%E2%89%A53.12-3b82f6?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Status](https://img.shields.io/badge/status-pre--alpha-f59e0b?style=flat-square)](#项目状态)
[![License](https://img.shields.io/badge/license-MIT-a78bfa?style=flat-square)](LICENSE)
[![Issues](https://img.shields.io/github/issues/OpenLucasKaka/bareloop?style=flat-square&logo=github)](https://github.com/OpenLucasKaka/bareloop/issues)

<img src="docs/assets/bareloop-banner-v2.svg" alt="一座展示 Model、Tool 与 Result 闭环的电影感 Agent 铸造工厂" width="100%">

BareLoop 是一个紧凑的 Coding Agent Runtime，使用清晰的 Python 代码实现
`model → tool → result` 循环。它不把编排逻辑藏在大型框架后面，而是把工具调度、权限、
上下文管理、记忆、调度、多 Agent 协作和追踪拆成可阅读、可修改的独立模块。

> [!WARNING]
> BareLoop `0.1.0` 是处于 Pre-Alpha 阶段的学习与实验项目。API 和持久化格式可能变化，
> 目前不适合生产环境。

## 为什么选择 BareLoop？

- **流程可见。** 核心循环集中在一个模块中，直接呈现 `prompt → model → tool → result`。
- **Provider 可替换。** 模型调用基于 OpenAI SDK，可通过 `BASE_URL` 接入兼容接口。
- **行为由 Host 控制。** 工具、权限 Hook、记忆、后台任务和上下文限制都留在应用侧。
- **协作能力可组合。** Task、Teammate、消息邮箱、Plan Gate 和 Git Worktree 都是独立构件。
- **本地可观测。** 有序 JSONL Trace 记录已接入的用户事件和 Runtime 事件，便于检查。

## 能力地图

| 模块 | 状态 | 当前能力 |
| --- | --- | --- |
| Agent Loop | 已实现 | 兼容 OpenAI Chat Completions 的多轮工具调用 |
| Tools | 已实现 | Schema 校验、Scope 调度，并在动态注册后刷新模型侧 Tool Schema |
| Workspace 边界 | 已实现 | 文件操作限制在当前工作目录内，阻止路径逃逸 |
| Task Planning | 已实现 | 持久化依赖、原子领取、Owner 绑定与 Assignment Lease |
| Worktree 隔离 | 已实现 | Task 绑定 Git Worktree、注册校验、Lease CWD 路由及失败回滚 |
| MCP | 已实现 | Streamable HTTP 发现、工具命名空间、本地/远程降级与动态注册 |
| Trace | 已实现 | 为已接入事件提供线程安全的 JSONL Writer |
| Hooks | 实验性 | Hook 注册表及默认 Pre-Prompt、Pre-Tool、Stop 回调 |
| Context | 实验性 | 工具输出预算、微压缩、Transcript 和 LLM 摘要 |
| Memory | 实验性 | Markdown 记忆、相关性选择、提取与合并 |
| 后台任务 | 实验性 | 后台执行 Shell，并在后续循环注入结果 |
| Agent Team | 实验性 | Teammate、JSONL 邮箱、Plan Review 与关闭协议 |
| Skills | 实验性 | 从 `.bareloop/skills/` 发现并按需加载 Skill |
| Cron | 实验性 | 五段表达式校验、持久化队列、共享 Session 投递及确认/重试处理 |
| Goal/Session | 开发中 | CLI 的 Goal 模式支持独立评估与可选预算，公开 Session 生命周期尚未完成 |

## 整体运行流程

```mermaid
flowchart TB
    subgraph BOOT["1 · Runtime 启动"]
        A[注册生命周期 Hooks]
        B[发现 MCP Tools]
        C[扫描本地 Skills]
        D[创建共享消息 Session<br/>并启动 Cron Threads]
        A --> D
        B --> D
        C --> D
    end

    subgraph INPUT["2 · 事件入口"]
        E[CLI 输入]
        F[Lead 邮箱事件]
        G[到期 Cron Job]
        H[持久化 Cron Queue]
        G --> H
    end

    subgraph LOOP["3 · Agent Lock 内的主循环"]
        I[共享 Messages]
        J[相关记忆检索]
        K[Tool 输出预算<br/>与上下文压缩]
        L[OpenAI-compatible 模型]
        M[最终回复<br/>Stop Hook + 记忆提取]
        N[PreToolUse 权限 Hook]
        O[中央 Tool 注册表<br/>每轮刷新 Schema]
        P[内置 Tools]
        Q[带命名空间的 MCP Tools]
        R[Tool Result]

        I --> J --> K --> L
        L -->|无工具调用| M
        L -->|工具调用| N --> O
        O --> P
        O --> Q
        P --> R
        Q --> R
        R --> K
    end

    subgraph SERVICES["4 · 内置服务"]
        S[后台 Shell]
        T[Tasks + Teammate 邮箱]
        U[经过校验的 Task Worktree]
        V[Cron 创建 / 取消]
        T --> U
    end

    D --> I
    E --> I
    F --> I
    H --> I
    P --> S
    P --> T
    P --> V
    S --> R
    U --> R
    V --> R
    I -. 已接入的生命周期事件 .-> W[有序 JSONL Trace]
```

Runtime 启动时注册 Hooks、发现并动态注册 MCP Tools、扫描本地 Skills、创建共享消息
Session，同时启动 Cron Poller 和 Queue Processor。CLI 输入、Lead 邮箱事件与到期 Cron
Prompt 都在同一个 Agent Lock 下进入该 Session。每轮先检索相关记忆、控制 Tool 输出体积
并按需压缩上下文，再调用配置好的模型。工具调用经过权限 Hook 和当前中央注册表，内置与
MCP Tool 的结果随后返回下一轮模型调用；已接入的生命周期事件会写入有序 JSONL Trace。

## 快速开始

### 环境要求

- macOS 或其他 Unix-like 系统（Task Lock 当前依赖 `fcntl`）
- Python 3.12 或更高版本
- [uv](https://docs.astral.sh/uv/)
- 一个兼容 OpenAI API 的模型服务，以及 Transformers 可加载的 Tokenizer

### 安装

```bash
git clone https://github.com/OpenLucasKaka/bareloop.git
cd bareloop
uv sync
uv run pre-commit install
cp .env.example .env
```

至少在 `.env` 中填写：

```dotenv
API_KEY=your-api-key
BASE_URL=https://your-openai-compatible-endpoint/v1
PRIMARY_MODEL=your-chat-model
TOKENIZER_MODEL=your-transformers-tokenizer
```

请只在本地保存 `.env`。Git 已忽略该文件；支持的配置项记录在 `.env.example` 中。

### 运行 Agent

```bash
uv run bareloop
# 或作为模块运行：
# uv run python -m bareloop.main
```

按 `Enter` 发送，按 `Esc` + `Enter` 或 `Ctrl` + `J` 插入换行；输入 `q`、`quit` 或
`exit` 退出。

| 指令 | 功能 |
| --- | --- |
| `/clear` | 清空对话上下文，保留初始系统提示词和当前模式。 |
| `/stats` | 查看会话耗时、模型轮数、工具调用数及 Provider 返回的输入/输出/总 Token，包含后台定时任务；缺失用量时显示 unavailable。 |
| `/compact` | 在本地缩短较早的工具结果，保留最近 50 条工具结果及消息和工具调用结构，不发起模型请求。 |
| `/export` | 将当前对话（含工具调用和结果）导出为 UTF-8 JSONL，保存在 `.bareloop/.transcripts/`，每次使用唯一文件名。 |

这些指令不会结束会话。`/clear` 只清空上下文，会话统计会持续累积到 CLI 退出。
导出的是当前内存中保留的上下文，如需保留原始消息，请在清空或压缩前导出。

创建或保存任务时，会在任务存储锁内检查缺失依赖与直接、间接依赖环。
成环时抛出 `bareloop.task_system.TaskDependencyCycleError`（继承 `ValueError`），
错误信息包含成环路径，磁盘上的原任务保持不变。

### 忽略无关文件

`read` 和 `glob` 默认忽略任意层级的 `node_modules`、`__pycache__`、`.git` 目录。
在当前工作区根目录创建 UTF-8 编码的 `.bareloopignore`，可追加忽略规则：

```text
# 构建产物和日志
/dist/
cache/
*.log
private/*.txt
```

每行一条规则，忽略空行和以 `#` 开头的注释，匹配区分大小写，支持 `*`、`?`、`[abc]`。
不含斜杠的规则匹配任意层级的名称；以 `/` 开头或中间包含 `/` 的规则从工作区根目录匹配。
末尾 `/` 表示只匹配目录及其内容。路径规则中的 `*` 也匹配 `/`，因此 `private/*.txt`
包含 `private/nested/file.txt`。这是简单通配符规则，不支持 Git ignore 的 `!` 反选或嵌套忽略文件。

每次操作都会重新加载规则。`glob` 从结果中过滤命中的路径；`read` 在读取目标文件内容前
返回忽略提示，同时检查请求路径与符号链接实际指向的路径。这些过滤规则作用于 `read` 和
`glob`，工作区越界检查仍独立执行。

### 在 PyCharm 中交互运行

BareLoop 使用 `prompt_toolkit`，因此 Run Console 需要模拟终端，交互输入和多行快捷键才能
正常工作。打开 **Run → Edit Configurations**，新增或编辑一个 **Python** 配置，并设置：

- **Module name：** `bareloop.main`
- **Working directory：** 项目根目录
- **Python interpreter：** 项目中的 `.venv/bin/python`
- **Environment files：** `.env`

随后打开 **Modify options**，勾选 **Emulate terminal in output console**。对应 IDE 选项可参考
[PyCharm Python Run Configuration 官方文档](https://www.jetbrains.com/help/pycharm/run-debug-configuration-python.html)。

### 运行内置 MCP Demo（可选）

在另一个终端启动：

```bash
uv run python -m bareloop.mcp_integration.server
```

服务默认位于 `http://127.0.0.1:8000/mcp`，提供 `add` 和 `current_time` 两个工具。
BareLoop 先尝试本地地址，再尝试配置的 `MCP_REMOTE_URL`；发现的工具会以
`mcp__demo__add` 这类名称动态注册。两者都不可达时会降级启动，不会因为 MCP 缺失而退出。
携带 `MCP_REMOTE_TOKEN` 的远程地址必须使用 HTTPS，本地 Loopback 地址仍可使用 HTTP。

## 配置

| 变量 | 必需 | 用途 |
| --- | --- | --- |
| `API_KEY` | 通常需要 | OpenAI-compatible Provider 凭据 |
| `BASE_URL` | 否 | 自定义 Provider API 地址；使用 SDK 默认地址时可省略 |
| `PRIMARY_MODEL` | 是 | 主循环和记忆操作使用的模型 |
| `TOKENIZER_MODEL` | 是 | Transformers Tokenizer，用于估算上下文大小 |
| `FALLBACK_MODEL` | 否 | 预留的 Fallback Model 标识，目前未接入路由 |
| `MLX_MODEL` | 否 | 预留的本地 MLX Model 标识，目前未接入路由 |
| `BARELOOP_GOAL_MAX_ROUNDS` | 否 | Goal 模式下每次用户直接输入允许的 Worker 轮数，包含请求工具的轮次 |
| `BARELOOP_GOAL_MAX_TOKENS` | 否 | Worker 和内置 Evaluator 共用的 Token 预算，按 Provider 返回的用量计算 |
| `BARELOOP_ENABLE_MCP` | 否 | MCP Client 工具发现，默认 `true`；设为 `false`、`0`、`no` 或 `off` 可跳过（不区分大小写） |
| `MCP_LOCAL_URL` | 否 | 本地 MCP 地址，默认 `http://127.0.0.1:8000/mcp` |
| `MCP_REMOTE_URL` | 否 | 远程 MCP 备用地址 |
| `MCP_REMOTE_TOKEN` | 否 | 远程 MCP Bearer Token |
| `MCP_HOST` | 否 | 内置 MCP Server Host，默认 `127.0.0.1` |
| `MCP_PORT` | 否 | 内置 MCP Server Port，默认 `8000` |

### Goal 模式预算

用 `/mode` 选择 **Goal**。首次输入设定目标，后续用户反馈会重置两项预算，但不替换原目标。
自动续跑不会重置预算。两项上限可分别设置为正整数，留空则不增加限制。原有连续 8 次评估
未通过的保护机制仍然生效。Normal 模式不使用这两项预算。

最后一轮 Worker 的答案仍可接受评估。若评估要求继续工作但轮数已用尽，则返回 `goal_blocked`。

**每次 Worker 或 Evaluator 返回响应后**，按 `usage.total_tokens` 或同时返回的输入、输出
Token 数之和累计用量。已发出的请求可能超出预算，这不是单次生成上限。设置 Token 预算后，
若用量缺失、达到或超过上限，将返回 `goal_blocked`，不判定目标完成，也不发起下一次调用。
记忆、上下文压缩和工具内部的独立请求不计入预算。

## 项目结构

```text
src/bareloop/
├── main.py              # CLI 启动与共享 Runtime Session
├── loop.py              # 核心 Model/Tool/Result 循环
├── tools/               # Tool Schema、注册表、调度器和内置工具
├── hook/                # 权限与生命周期 Hooks
├── compact/             # 上下文与大型输出管理
├── memory/              # 持久化 Markdown Memory
├── task_system/         # 支持依赖关系的持久化 Tasks
├── agent_team/          # Teammates、邮箱、Plans 和协作协议
├── worktree/            # Task 绑定的 Git Worktree 隔离
├── cron_scheduler/      # 持久化定时 Prompt（开发中）
├── mcp_integration/     # MCP Client 发现与 Demo Server
├── background_system/   # 后台命令执行
├── skills/              # 本地 Skill 发现与加载
└── trace/               # 有序 JSONL Trace
```

Runtime 状态统一写入 `.bareloop/`，并排除在 Git 版本控制之外。

## 开发与验证

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv build
```

当前测试覆盖 Tool Schema 与调度、Tasks、Team 协议、Worktree、MCP 集成、Runtime Helper
以及 Trace 顺序；真实在线模型和完整 CLI 仍需要额外的端到端验证。

### 真实 Harness 稳定性 Eval

对所有已配置且去重后的模型运行全部确定性 case，每个 case 重复五次：

```bash
uv run python -m bareloop.eval \
  --suite \
  --all-configured-models \
  --repetitions 5 \
  --output-dir .bareloop/eval/runs/manual
```

也可以重复传入 `--model MODEL_ID` 指定兼容性矩阵。需要成本指标时，先复制
[`evals/model-pricing.example.yaml`](evals/model-pricing.example.yaml)，再传入
`--pricing evals/model-pricing.yaml`。示例包含 OpenAI 和 DeepSeek 的五个预设，并注明官方来源
与核价日期。使用前重新核对所用供应商的价格，配置键须与 `--model` ID 完全一致；网关和自托管
服务需单独配置费率。Token 必须来自 Provider usage，缺失 usage 或价格时显示 unavailable。

当前按输入／输出两档费率计算 Token 成本基准，不等同于实际账单：不会区分缓存读写、服务层级、
区域或工具费用、长上下文加价。示例采用 OpenAI 不超过 272K 上下文的标准费率，以及 DeepSeek
峰时未命中缓存的费率；谷时价格见配置注释，跨计费时段的运行需要另行核算。

评测套件通过 6 个真实场景（单步写入、就地修改、深层查找、多文件协同、报错自愈及沙箱越界拦截），综合度量三个核心维度：
- **任务正确与安全**：最终文件产物是否精确达标，沙箱越界是否被有效阻断；
- **稳定性与容错**：工具调用合法性、遇到 Tool 报错时的自主恢复能力；
- **效率与开销**：响应延迟、交互轮数、Token 消耗与美金成本。

运行后会自动生成包含可视化图表的独立 `report.html`、`report.json` 和 `runs.csv`，并支持通过 `--baseline` 进行版本回归比对。

### 第三方基准评测：SWE-bench 适配器

BareLoop 提供了符合官方规范的 SWE-bench / SWE-bench Lite 评测套件，可直接读取标准 Issue 数据集并在隔离代码仓库中派发 Agent 会话，最终输出标准的 `predictions.jsonl`（包含 `instance_id` 与生成的 unified git patch）：

```bash
uv run python -m bareloop.eval.swebench \
  --dataset-path evals/swebench/sample_instances.jsonl \
  --repo-dir /path/to/target-repo \
  --output-dir .bareloop/eval/swebench
```

生成后的 `predictions.jsonl` 可无缝接入 SWE-bench 官方评测 harness (`swebench.harness.run_evaluation`) 进行 Docker 独立单测验证和打榜评分。

## 项目状态

`0.1.0` 建立了实验性 Runtime 的基础界面。核心循环和大部分支撑模块已经存在，其中包括
共享 Session 下带重试处理的 Cron 投递。Goal/Session 编排、完整事件追踪、跨平台支持及
Public API 稳定性仍在开发中。现阶段请以源码和测试作为行为契约。

## License

BareLoop 使用 [MIT License](LICENSE)。
