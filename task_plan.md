# Task Plan: PBS Auto-CI Pipeline (auto-copilot)

## Goal
构建一个完全无人值守的 CI/CD 式自动化流水线，定期拉取 pluribus-pbs 最新代码，自动编译、测试、分析错误、生成报告，并在发现新代码引入的问题时自动生成 PR 草稿。

## Phases
- [x] Phase 1: 需求分析与架构设计
- [ ] Phase 2: 项目脚手架搭建（目录结构、配置、依赖）
- [ ] Phase 3: Stage 1 — 代码同步模块
- [ ] Phase 4: Stage 2 — 编译构建模块
- [ ] Phase 5: Stage 3 — 评估系统启动模块
- [ ] Phase 6: Stage 4 — 自动化测试模块
- [ ] Phase 7: Stage 5 — 报告生成模块
- [ ] Phase 8: Stage 6 — 错误分析与 PR 模块 (Copilot SDK)
- [ ] Phase 9: Pipeline 编排器（主调度器 + 定时任务）
- [ ] Phase 10: 集成测试与部署

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    PBS Auto-CI Pipeline                          │
│                    (auto-copilot/)                               │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐    │
│  │ Stage 1  │──▶│ Stage 2  │──▶│ Stage 3  │──▶│ Stage 4  │    │
│  │ Code     │   │ Build    │   │ Eval Sys │   │ Run      │    │
│  │ Sync     │   │ Compile  │   │ Launch   │   │ Tests    │    │
│  └──────────┘   └────┬─────┘   └──────────┘   └────┬─────┘    │
│       │              │                              │           │
│       │         [build error]                  [test error]     │
│       │              │                              │           │
│       │              ▼                              ▼           │
│       │         ┌──────────┐                  ┌──────────┐     │
│       │         │ Stage 6a │                  │ Stage 6b │     │
│       │         │ Build    │                  │ Test     │     │
│       │         │ Error    │                  │ Error    │     │
│       │         │ Analyzer │                  │ Analyzer │     │
│       │         └────┬─────┘                  └────┬─────┘     │
│       │              │                              │           │
│       │              ▼                              ▼           │
│       │         ┌──────────────────────────────────────┐       │
│       │         │        Copilot SDK Analysis          │       │
│       │         │  + Upstream PR Search                │       │
│       │         │  + PR Draft Generation               │       │
│       │         └──────────────────────────────────────┘       │
│       │                                                        │
│       │              ┌──────────┐                              │
│       └─────────────▶│ Stage 5  │                              │
│                      │ Report   │                              │
│                      │ Generate │                              │
│                      └──────────┘                              │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │              Pipeline Orchestrator                        │   │
│  │  - Scheduler (every 2 days via cron/APScheduler)         │   │
│  │  - State Machine (stage transitions)                     │   │
│  │  - Error Handler (retry logic, notifications)            │   │
│  │  - Run Log (persistent JSON log per run)                 │   │
│  └──────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## Pipeline Stages Detail

### Stage 1: Code Sync (代码同步)
- **触发**: 每 2 天 cron 触发
- **操作**: `git pull` on `pbs-upstream-cff777f` branch in `pluribus-pbs/`
- **判断**: 比较 pull 前后 HEAD commit hash
- **输出**: `has_new_code: bool`, `new_commits: list[CommitInfo]`, `diff_summary: str`
- **失败处理**: 网络错误重试 3 次，间隔 60 秒

### Stage 2: Build & Compile (编译构建)
- **前置条件**: Stage 1 返回 `has_new_code=True`
- **操作**: 执行 `script/pluribus-pbs_build_release.bat`
- **日志捕获**: stdout + stderr 实时写入 `runs/{run_id}/build.log`
- **错误解析**: 正则提取编译/链接错误（error C/LNK/fatal error 等）
- **输出**: `build_success: bool`, `build_log_path: str`, `errors: list[BuildError]`
- **失败处理**: 转入 Stage 6a (Build Error Analyzer)

### Stage 3: Eval System Launch (评估系统启动)
- **前置条件**: Stage 2 成功
- **操作**:
  1. 启动 FastAPI 后端: `uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload`
  2. 启动 Vue 前端: `npm run dev` (port 3000)
- **健康检查**: 轮询 `http://localhost:8001/health` 直到返回 200
- **输出**: `eval_system_ready: bool`, `server_pid: int`, `frontend_pid: int`
- **失败处理**: 超时 120 秒后报错

### Stage 4: Run Tests (运行测试)
- **前置条件**: Stage 3 eval_system_ready=True
- **操作**:
  1. PBS 单 Agent 测试: `generate_single_pbs_result.py --config config/eval_config.yaml`
  2. PBS 多节点测试: `generate_group_pbs_result.py --config config/eval_config.yaml`
- **监控**: 实时检查 `tasks/` 目录下的任务日志
- **错误检测**:
  - crash (exit code 139, SIGSEGV)
  - 乱码 (quality check: printable_ratio < 0.90)
  - 基准测试失败 (ΔPPL% > 5%)
- **输出**: `test_results: dict`, `error_logs: list[str]`, `task_dirs: list[str]`
- **失败处理**: 转入 Stage 6b (Test Error Analyzer)

### Stage 5: Report Generation (报告生成)
- **前置条件**: Stage 4 完成（无论成功或部分失败）
- **操作**: `generate_eval_report.py --config config/report_config.yaml`
- **输出**: `report_path: str` (e.g., `reports/pbs_eval_report_2026-02-24.html`)
- **后续**: 如有错误，附加错误分析报告

### Stage 6: Error Analysis (错误分析 — Copilot SDK)
- **Stage 6a — Build Error Analyzer**:
  1. 收集编译/链接错误日志
  2. 获取新提交的 diff (`git log --diff` 最近的 commits)
  3. 调用 Copilot SDK 分析：错误日志 + 新代码 diff → 分析结论
  4. 搜索上游 `ggml-org/llama.cpp` 的相关 PR/patch
  5. 如判定是新代码问题：生成修复代码 + PR 草稿到 `intel-analytics/pluribus`
  6. 输出分析报告 (markdown)

- **Stage 6b — Test Error Analyzer**:
  1. 收集 `tasks/{task_id}/` 下的错误日志
  2. 分类错误类型 (crash / garbled / regression)
  3. 获取新提交的 diff
  4. 调用 Copilot SDK 分析：错误日志 + 新代码 diff → 分析结论
  5. 搜索上游 `ggml-org/llama.cpp` 的相关 PR/patch
  6. 如判定是新代码问题：生成修复代码 + PR 草稿
  7. 输出分析报告 (markdown)

## Key Decisions
- **语言**: Python 3.10+
- **调度器**: APScheduler (cron 式定时任务)
- **AI 分析**: GitHub Copilot SDK (Python)
- **Git 操作**: GitPython + subprocess
- **PR 操作**: gh CLI (GitHub CLI)
- **日志**: Python logging + 结构化 JSON 日志
- **状态持久化**: JSON 文件（每次 run 一个目录）

## Errors Encountered
- (none yet)

## Status
**Currently in Phase 1** - 完成需求分析，正在进行架构设计和项目脚手架搭建
