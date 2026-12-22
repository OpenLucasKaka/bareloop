<div align="right">

**[English](README.md) | [简体中文](README.zh-CN.md)**

</div>

# BareLoop

**A transparent, OpenAI-compatible agent runtime built from first principles.**

[![Version](https://img.shields.io/badge/version-0.1.0-22d3ee?style=flat-square)](pyproject.toml)
[![Python](https://img.shields.io/badge/python-%E2%89%A53.12-3b82f6?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Status](https://img.shields.io/badge/status-pre--alpha-f59e0b?style=flat-square)](#project-status)
[![License](https://img.shields.io/badge/license-MIT-a78bfa?style=flat-square)](LICENSE)
[![Issues](https://img.shields.io/github/issues/OpenLucasKaka/bareloop?style=flat-square&logo=github)](https://github.com/OpenLucasKaka/bareloop/issues)

<img src="docs/assets/bareloop-banner-v2.svg" alt="A cinematic agent foundry with a visible model-tool-result loop" width="100%">

BareLoop is a compact coding-agent runtime that keeps the model/tool/result loop in plain
Python. Instead of hiding orchestration behind a framework, it exposes tool dispatch,
permissions, context management, memory, scheduling, multi-agent coordination, and tracing as
readable modules you can inspect and change.

> [!WARNING]
> BareLoop `0.1.0` is a pre-alpha learning and experimentation project. Its APIs and persisted
> state formats may change, and it is not ready for production workloads.

## Why BareLoop?

- **Visible control flow.** The core loop fits in one module and follows a direct
  `prompt → model → tool → result` cycle.
- **Provider flexibility.** Model calls use the OpenAI client and can target compatible API
  endpoints through `BASE_URL`.
- **Host-owned behavior.** Tools, permission hooks, memory, background jobs, and context limits
  stay under application control.
- **Composable coordination.** Tasks, teammates, message mailboxes, plan gates, and Git worktrees
  are separate building blocks rather than hidden runtime behavior.
- **Local observability.** Ordered JSONL traces make selected user and runtime events inspectable.

## Capability map

| Area | State | Current capability |
| --- | --- | --- |
| Agent loop | Implemented | OpenAI-compatible chat completions with iterative tool calls |
| Tools | Implemented | Schema-validated registry, scoped dispatch, and schemas refreshed after dynamic registration |
| Workspace boundary | Implemented | Filesystem path containment relative to the active working directory |
| Planning | Implemented | Durable tasks with dependencies, atomic claims, ownership, and assignment leases |
| Isolation | Implemented | Task-bound Git worktrees with registry validation, lease-checked CWD routing, and rollback |
| MCP | Implemented | Streamable HTTP discovery, namespaced tools, local/remote fallback, and dynamic registration |
| Tracing | Implemented | Thread-safe JSONL writer for selected runtime events |
| Hooks | Experimental | Hook registry with default pre-prompt, pre-tool, and stop callbacks |
| Context | Experimental | Tool-output budgeting, micro-compaction, transcripts, and LLM summaries |
| Memory | Experimental | Markdown memories, relevance selection, extraction, and consolidation |
| Async work | Experimental | Background shell execution with later result injection |
| Agent teams | Experimental | Teammates, JSONL mailboxes, plan review, and shutdown protocol |
| Skills | Experimental | Discovery and on-demand loading from `.bareloop/skills/` |
| Scheduling | Experimental | Validated five-field cron, durable queueing, shared-session delivery, and acknowledge/retry handling |
| Goal/session runtime | In progress | CLI Goal mode supports independent evaluation and optional budgets; the public session lifecycle is unfinished |

## How it works

```mermaid
flowchart TB
    subgraph BOOT["1 · Runtime bootstrap"]
        A[Register lifecycle hooks]
        B[Discover MCP tools]
        C[Scan local skills]
        D[Create shared message session<br/>and start cron threads]
        A --> D
        B --> D
        C --> D
    end

    subgraph INPUT["2 · Event intake"]
        E[CLI prompt]
        F[Lead mailbox event]
        G[Due cron job]
        H[Durable cron queue]
        G --> H
    end

    subgraph LOOP["3 · Locked agent loop"]
        I[Shared messages]
        J[Memory retrieval]
        K[Tool-output budget<br/>and context compaction]
        L[OpenAI-compatible model]
        M[Final response<br/>Stop hook + memory extraction]
        N[PreToolUse permission hook]
        O[Central tool registry<br/>fresh schemas each round]
        P[Built-in tools]
        Q[Namespaced MCP tools]
        R[Tool result]

        I --> J --> K --> L
        L -->|no tool call| M
        L -->|tool calls| N --> O
        O --> P
        O --> Q
        P --> R
        Q --> R
        R --> K
    end

    subgraph SERVICES["4 · Built-in services"]
        S[Background shell]
        T[Tasks + teammate mailboxes]
        U[Validated task worktree]
        V[Cron schedule / cancel]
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
    I -. selected lifecycle events .-> W[Ordered JSONL trace]
```

Startup registers hooks, discovers and dynamically registers MCP tools, scans local skills, creates
one shared message session, and starts the cron poller and queue processor. CLI input, Lead mailbox
events, and due cron prompts all enter that session under the same agent lock. Each turn retrieves
relevant memories, budgets tool output, compacts context when needed, and calls the configured model.
Tool calls pass through the permission hook and the current central registry; built-in and MCP results
then return to the next model round. Selected lifecycle events are written to ordered JSONL traces.

## Quick start

### Requirements

- macOS or another Unix-like system (`fcntl` is currently used by task locking)
- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- An OpenAI-compatible API endpoint and a tokenizer available to Transformers

Durable memory registers a single memory tool and selects it with the portable
string form `tool_choice="required"`. The configured endpoint/model must still
support strict function calling and Structured Outputs using
`response_format: {type: json_schema}`. If those capabilities are unavailable,
the agent loop continues but the affected memory extraction or consolidation is
skipped with a visible error; it never falls back to parsing free-form output.

### Install

```bash
git clone https://github.com/OpenLucasKaka/bareloop.git
cd bareloop
uv sync
uv run pre-commit install
cp .env.example .env
```

Set at least these values in `.env`:

```dotenv
API_KEY=your-api-key
BASE_URL=https://your-openai-compatible-endpoint/v1
PRIMARY_MODEL=your-chat-model
TOKENIZER_MODEL=your-transformers-tokenizer
```

Keep `.env` local. It is ignored by Git; `.env.example` documents the supported keys.

### Run the agent

```bash
uv run bareloop
# Or run as a module:
# uv run python -m bareloop.main
```

Press `Enter` to send, `Esc` + `Enter` or `Ctrl` + `J` to insert a newline, and enter `q`,
`quit`, or `exit` to stop.

Enter `/clear` to clear the conversation history while keeping the initial system prompt and
current mode, without restarting the CLI.

| Command | Behavior |
| --- | --- |
| `/stats` | Show elapsed session time, model rounds, tool calls and provider-reported input/output/total tokens, including scheduled turns. Missing usage is shown as unavailable. |
| `/compact` | Shorten older tool results locally, preserving the latest 50 tool results and all message/tool-call structure. Makes no model request. |
| `/export` | Save the current conversation, including tool calls and results, as UTF-8 JSONL under `.bareloop/.transcripts/`. Every export gets a unique filename. |

These commands keep the active session running. `/clear` resets conversation context; session
statistics continue accumulating until the CLI exits. Exports contain the context currently retained
in memory, so export before clearing or compacting if you need the original messages.

Task creation and updates reject missing dependencies and direct or indirect dependency cycles under
the task-store lock. A cycle raises `bareloop.task_system.TaskDependencyCycleError` (a `ValueError`)
with the offending chain, leaving the stored task unchanged.

### Ignore noisy files

The `read` and `glob` tools ignore directories named `node_modules`, `__pycache__`, and `.git`
at any depth. Add a UTF-8 `.bareloopignore` in the active workspace to hide additional paths:

```text
# Build output and logs
/dist/
cache/
*.log
private/*.txt
```

Each non-empty, non-comment line is a case-sensitive pattern supporting `*`, `?`, and `[abc]`.
Patterns without a slash match names at any depth; a leading slash or embedded slash matches paths
relative to the workspace root. A trailing slash matches directories and their contents. In path
patterns, `*` also matches `/`, so `private/*.txt` includes `private/nested/file.txt`.
These are simple wildcard rules; Git ignore negation (`!`) and nested ignore files are unsupported.

Rules are reloaded on each operation. `glob` filters matching results; `read` returns an ignored-path
error before reading file content. Both the requested path and any symlink target are checked.
These filters apply to `read` and `glob`; workspace containment remains a separate check.

### Run interactively in PyCharm

BareLoop uses `prompt_toolkit`, so its Run console needs terminal emulation for interactive input and
multiline key bindings to work correctly. Open **Run → Edit Configurations**, add or edit a **Python**
configuration, and use:

- **Module name:** `bareloop.main`
- **Working directory:** the repository root
- **Python interpreter:** the project's `.venv/bin/python`
- **Environment files:** `.env`

Then open **Modify options** and enable **Emulate terminal in output console**. See the
[PyCharm Python run configuration documentation](https://www.jetbrains.com/help/pycharm/run-debug-configuration-python.html)
for the corresponding IDE option.

### Run the bundled MCP demo (optional)

Start the server in a second terminal:

```bash
uv run python -m bareloop.mcp_integration.server
```

It exposes `add` and `current_time` at `http://127.0.0.1:8000/mcp`. BareLoop attempts the local
endpoint first, then `MCP_REMOTE_URL` when configured. Discovered tools are registered with names
such as `mcp__demo__add`. If no endpoint is reachable, startup continues without MCP tools. A remote
endpoint carrying `MCP_REMOTE_TOKEN` must use HTTPS; loopback HTTP remains available for local use.

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `API_KEY` | Usually | Credential sent to the OpenAI-compatible provider |
| `BASE_URL` | No | Custom provider API base URL; omit when using the SDK default |
| `PRIMARY_MODEL` | Yes | Model used by the main loop and memory operations |
| `TOKENIZER_MODEL` | Yes | Transformers tokenizer used to estimate context size |
| `FALLBACK_MODEL` | No | Reserved fallback model identifier |
| `MLX_MODEL` | No | Reserved local MLX model identifier |
| `BARELOOP_GOAL_MAX_ROUNDS` | No | Maximum worker rounds per direct Goal-mode input, including rounds that request tools |
| `BARELOOP_GOAL_MAX_TOKENS` | No | Combined provider-reported token budget for the worker and built-in evaluator |
| `BARELOOP_ENABLE_MCP` | No | MCP client discovery; defaults to `true`. Use `false`, `0`, `no`, or `off` to skip it (case-insensitive) |
| `MCP_LOCAL_URL` | No | Local MCP URL; defaults to `http://127.0.0.1:8000/mcp` |
| `MCP_REMOTE_URL` | No | Remote MCP fallback URL |
| `MCP_REMOTE_TOKEN` | No | Bearer token for the remote MCP endpoint |
| `MCP_HOST` | No | Bundled MCP server bind host; defaults to `127.0.0.1` |
| `MCP_PORT` | No | Bundled MCP server port; defaults to `8000` |

### Goal budgets

Select **Goal** with `/mode`. The first message sets the goal. Later user feedback renews both
budgets without replacing the goal; automatic continuations do not. Set either limit to a positive
integer or leave it blank for no extra limit. The loop still stops after eight consecutive
incomplete evaluations by default. Normal mode ignores these budgets.

The evaluator can verify the last allowed worker round. If it asks for more work but no rounds
remain, the loop returns `goal_blocked` instead of continuing.

Token usage is checked **after each worker or evaluator response**, using `usage.total_tokens`
or the sum of both reported input and output counts.
The request in flight can overshoot; this is not a generation cap. With a token limit set, missing
usage or a total at or above the limit returns `goal_blocked` without accepting completion or
making another call. Separate memory, compaction and tool-internal requests are not counted.

## Project layout

```text
src/bareloop/
├── main.py              # CLI bootstrap and shared runtime session
├── loop.py              # Core model/tool/result loop
├── tools/               # Tool schemas, registry, dispatcher, and built-ins
├── hook/                # Permission and lifecycle hooks
├── compact/             # Context and large-output management
├── memory/              # Durable Markdown memory
├── task_system/         # Dependency-aware durable tasks
├── agent_team/          # Teammates, mailboxes, plans, and coordination
├── worktree/            # Task-bound Git worktree isolation
├── cron_scheduler/      # Durable scheduled prompts
├── mcp_integration/     # MCP client discovery and demo server
├── background_system/   # Background command execution
├── skills/              # Local skill discovery and loading
└── trace/               # Ordered JSONL tracing
```

Runtime state is written under `.bareloop/` and is intentionally excluded from Git.

## Development

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv build
```

The current test suite covers tool schemas and dispatch, tasks, team protocols, worktrees, MCP
integration, runtime helpers, and trace ordering. It does not replace live-provider or full CLI
end-to-end testing.

### Live harness stability Eval

Run every deterministic case five times against all unique configured model IDs:

```bash
uv run python -m bareloop.eval \
  --suite \
  --all-configured-models \
  --repetitions 5 \
  --output-dir .bareloop/eval/runs/manual
```

Use repeatable `--model MODEL_ID` arguments to select an explicit compatibility matrix. Add
`--pricing evals/model-pricing.yaml` to calculate cost from provider-reported token usage; copy
[`evals/model-pricing.example.yaml`](evals/model-pricing.example.yaml) first. It includes five
OpenAI and DeepSeek presets, with official sources and a verification date. Recheck the prices for
your provider and use keys that exactly match your `--model` IDs. Gateway and self-hosted rates
must be configured separately. Missing provider usage or prices remain unavailable.

The two-rate calculation provides a token cost baseline, not an invoice: it does not distinguish
cache reads/writes, service tiers, regional or tool fees, or long-context surcharges. The example
uses OpenAI standard rates for contexts up to 272K tokens and DeepSeek peak-hour cache-miss rates;
see its comments for off-peak rates. Runs spanning different billing periods need separate
accounting.

The evaluation suite runs across 6 real-world scenarios (basic writes, in-place editing, nested search, multi-file updates, error recovery, and sandbox path containment) to assess three core capabilities:
- **Correctness & Safety**: Exact file-state matching and sandbox escape prevention.
- **Reliability & Resilience**: Valid tool usage and autonomous recovery from tool errors.
- **Efficiency & Cost**: Response latency, round counts, token usage, and dollar costs.

Each run automatically generates an interactive `report.html` (with inline charts), `report.json`, and `runs.csv`, and supports `--baseline` regression comparisons.

### Third-party Benchmark: SWE-bench Adapter

BareLoop provides an official-spec SWE-bench / SWE-bench Lite adapter. It consumes standard issue datasets, executes the BareLoop agent loop across isolated git workspaces, and outputs standard `predictions.jsonl` containing the `instance_id` and the extracted unified git `model_patch`:

```bash
uv run python -m bareloop.eval.swebench \
  --dataset-path evals/swebench/sample_instances.jsonl \
  --repo-dir /path/to/target-repo \
  --output-dir .bareloop/eval/swebench
```

The resulting `predictions.jsonl` directly plugs into the official SWE-bench docker harness (`swebench.harness.run_evaluation`) for third-party regression testing and leaderboard scoring.

## Project status

Version `0.1.0` establishes the experimental runtime surface. The core loop and most supporting
modules exist, including shared-session cron delivery with retry handling. Goal/session orchestration,
complete event tracing, cross-platform support, and public API stability are still in progress. See
the source and tests as the current contract.

## License

BareLoop is released under the [MIT License](LICENSE).
