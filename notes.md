# Notes: PBS Auto-CI Pipeline Architecture

## 1. 项目目录结构设计

```
auto-copilot/
├── task_plan.md                    # 项目规划文档 (planning-with-files)
├── notes.md                        # 架构笔记 (本文件)
├── README.md                       # 项目说明
├── requirements.txt                # Python 依赖
├── pyproject.toml                  # 项目元数据 (可选)
│
├── config/
│   ├── pipeline_config.yaml        # 主流水线配置
│   └── copilot_prompts.yaml        # Copilot SDK 分析用的 prompt 模板
│
├── src/
│   ├── __init__.py
│   ├── pipeline.py                 # Pipeline 主编排器 (状态机)
│   ├── scheduler.py                # 定时调度器 (APScheduler)
│   ├── models.py                   # 数据模型 (Pydantic)
│   │
│   ├── stages/
│   │   ├── __init__.py
│   │   ├── stage_code_sync.py      # Stage 1: Git pull + 新代码检测
│   │   ├── stage_build.py          # Stage 2: 编译构建 + 错误解析
│   │   ├── stage_eval_launch.py    # Stage 3: 评估系统启动
│   │   ├── stage_run_tests.py      # Stage 4: PBS 测试执行 + 监控
│   │   ├── stage_report.py         # Stage 5: 报告生成
│   │   └── stage_error_analysis.py # Stage 6: Copilot SDK 错误分析 + PR
│   │
│   ├── utils/
│   │   ├── __init__.py
│   │   ├── git_utils.py            # Git 操作封装 (pull, log, diff)
│   │   ├── build_parser.py         # 编译错误解析器
│   │   ├── log_collector.py        # 日志收集 (tasks/ 目录)
│   │   ├── process_manager.py      # 子进程管理 (启动/停止/监控)
│   │   ├── health_checker.py       # 服务健康检查
│   │   └── report_generator.py     # 分析报告 Markdown 生成
│   │
│   └── integrations/
│       ├── __init__.py
│       ├── copilot_sdk_client.py   # GitHub Copilot SDK 封装
│       ├── github_pr.py            # GitHub PR 操作 (gh CLI)
│       └── upstream_search.py      # 上游 llama.cpp PR/patch 搜索
│
├── runs/                           # 运行时数据 (每次运行一个子目录)
│   └── {run_id}/
│       ├── run_state.json          # 运行状态
│       ├── build.log               # 编译日志
│       ├── test_results.json       # 测试结果
│       ├── error_analysis.md       # 错误分析报告
│       └── pr_draft.md             # PR 草稿
│
├── logs/                           # 应用日志
│   └── pipeline.log
│
└── scripts/
    ├── run_pipeline.py             # 入口脚本：运行一次完整流水线
    ├── run_scheduler.py            # 入口脚本：启动定时调度器
    └── run_stage.py                # 入口脚本：单独运行某个 stage
```

## 2. 组件交互关系

### 2.1 Pipeline 状态机

```
IDLE → CODE_SYNC → BUILD → EVAL_LAUNCH → RUN_TESTS → REPORT → DONE
                ↓                              ↓
          BUILD_ERROR_ANALYSIS         TEST_ERROR_ANALYSIS
                ↓                              ↓
          PR_GENERATION                PR_GENERATION
                ↓                              ↓
              DONE                           DONE
```

### 2.2 Stage 间数据传递

每个 Stage 返回一个 `StageResult` Pydantic 模型：
```python
class StageResult(BaseModel):
    stage: str
    status: Literal["success", "failed", "skipped"]
    data: dict          # stage-specific output
    errors: list[str]   # error messages
    duration_seconds: float
    timestamp: datetime
```

Pipeline 编排器将上一个 Stage 的 `StageResult.data` 传递给下一个 Stage。

### 2.3 错误分析 Copilot SDK 调用流程

```
1. 收集上下文:
   - build_log / test_error_log (最后 500 行)
   - new_commits_diff (git diff HEAD~N..HEAD)
   - 相关源代码片段

2. 构建 Prompt:
   - System: "You are a C++/SYCL expert analyzing llama.cpp build/test errors..."
   - User: "[Error Log]\n{log}\n\n[Recent Changes]\n{diff}\n\nAnalyze the root cause..."

3. 调用 Copilot SDK:
   session = await client.create_session({"model": "gpt-4.1"})
   response = await session.send_and_wait({"prompt": analysis_prompt})

4. 解析结果:
   - root_cause: str
   - likely_culprit_commit: str
   - suggested_fix: str
   - confidence: float

5. 如果 confidence > 0.7 且 root_cause 指向新代码:
   - 搜索上游 ggml-org/llama.cpp 相关 PR
   - 生成修复代码
   - 创建 PR 草稿 (gh pr create --draft)
```

## 3. 关键配置参数

### pipeline_config.yaml 设计

```yaml
# 代码仓库
repository:
  path: "../pluribus-pbs"
  remote: "origin"
  branch: "pbs-upstream-cff777f"
  clone_url: "https://github.com/intel-analytics/pluribus.git"

# 调度
scheduler:
  enabled: true
  interval_days: 2
  cron: "0 2 */2 * *"           # 每 2 天凌晨 2 点

# 编译
build:
  script: "../script/pluribus-pbs_build_release.bat"
  timeout_seconds: 3600          # 1 小时
  error_patterns:
    - "error C\\d+"              # MSVC 编译错误
    - "LNK\\d+"                  # 链接错误
    - "fatal error"
    - "FAILED:"

# 评估系统
eval_system:
  server_dir: "../pluribus/eval-system-thunderScale"
  backend_cmd: "uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload"
  frontend_cmd: "npm run dev"
  health_url: "http://localhost:8001/health"
  startup_timeout: 120

# 测试
tests:
  eval_config: "../pluribus/eval-system-thunderScale/config/eval_config.yaml"
  report_config: "../pluribus/eval-system-thunderScale/config/report_config.yaml"
  tasks_dir: "../pluribus/eval-system-thunderScale/tasks"
  reports_dir: "../pluribus/eval-system-thunderScale/reports"
  run_single: true
  run_group: true
  report_cmd: "python scripts/generate_eval_report.py --config config/report_config.yaml"

# Copilot SDK
copilot:
  model: "gpt-4.1"
  streaming: true
  analysis_confidence_threshold: 0.7
  max_analysis_retries: 2

# GitHub
github:
  upstream_repo: "ggml-org/llama.cpp"
  fork_repo: "intel-analytics/pluribus"
  pr_base_branch: "pbs-upstream-cff777f"
  pr_draft: true
  pr_labels: ["auto-ci", "needs-review"]

# 日志与输出
output:
  runs_dir: "./runs"
  logs_dir: "./logs"
  analysis_reports_dir: "./runs/{run_id}"
```

## 4. 外部依赖

### Python 依赖
```
# 核心
pyyaml>=6.0                 # YAML 配置
pydantic>=2.0               # 数据模型
apscheduler>=3.10           # 定时调度
gitpython>=3.1              # Git 操作

# Copilot SDK
github-copilot-sdk          # AI 分析

# HTTP
httpx>=0.24                 # 异步 HTTP (健康检查)
aiohttp>=3.9                # Agent API 调用

# 工具
rich>=13.0                  # 终端美化输出
click>=8.0                  # CLI 参数解析

# 日志
structlog>=23.0             # 结构化日志
```

## 5. 关键技术决策

### 5.1 为什么用 APScheduler 而不是 Windows Task Scheduler?
- 跨平台兼容
- 与 Python 代码紧密集成
- 支持 cron 表达式
- 可编程式控制（暂停/恢复/修改调度）

### 5.2 为什么用 Copilot SDK 而不是直接调用 OpenAI API?
- 与 GitHub 生态深度集成（代码上下文、PR、Issues）
- 内置 MCP Server 支持（可直接连接 GitHub MCP）
- 不需要额外的 API Key 管理
- 支持 custom tools（可扩展）

### 5.3 错误分析的上下文窗口管理
- 编译日志通常很长，需要截取最后 500 行
- Git diff 需要精简，只包含改动的 .cpp/.h/.hpp 文件
- 使用 token 估算确保不超过模型上下文限制
- 分析结果需要结构化输出（JSON），便于后续自动处理

### 5.4 PR 草稿策略
- 总是创建 draft PR，不直接合并
- PR body 包含：
  - 错误描述
  - Copilot 分析结论
  - 上游参考 PR 链接
  - 修复代码说明
  - "[AUTO-CI] " 前缀标识自动生成
- 添加 label: `auto-ci`, `needs-review`

## 6. 与现有系统的集成点

| 现有组件 | 集成方式 | 交互方向 |
|---------|---------|---------|
| `pluribus-pbs/` | Git pull 获取代码 | auto-copilot → pluribus-pbs |
| `script/pluribus-pbs_build_release.bat` | subprocess 执行 | auto-copilot → script |
| `eval-system-thunderScale/` 后端 | HTTP API 调用 | auto-copilot → eval-server |
| `eval-system-thunderScale/` 脚本 | subprocess 执行 | auto-copilot → eval-scripts |
| `eval-system-thunderScale/tasks/` | 文件系统读取日志 | auto-copilot ← eval-tasks |
| `eval-system-thunderScale/reports/` | 文件系统读取报告 | auto-copilot ← eval-reports |
| GitHub (intel-analytics/pluribus) | gh CLI 提交 PR | auto-copilot → GitHub |
| GitHub (ggml-org/llama.cpp) | HTTP API 搜索 PR | auto-copilot ← GitHub |
| Copilot SDK | Python SDK 调用 | auto-copilot → Copilot |

## 7. 安全考虑

- **敏感信息**: Git credentials、GitHub token 存储在环境变量中，不硬编码
- **PR 权限**: 只创建 draft PR，不自动合并
- **进程管理**: 所有子进程都有超时限制，避免僵尸进程
- **日志清理**: runs/ 目录定期清理（保留最近 30 天）

## 8. 参考文档链接

- eval-system 设计: `pluribus/eval-system-thunderScale/docs/DESIGN-DETAIL-ch.md`
- eval-system 命令: `pluribus/eval-system-thunderScale/docs/COMMANDS-DETAIL-ch.md`
- 编译脚本: `script/pluribus-pbs_build_release.bat`
- Copilot SDK skill: `.copilot/skills/copilot-sdk/SKILL.md`
- Create PR skill: `.copilot/skills/create-pr/SKILL.md`
- llama.cpp 上游: https://github.com/ggml-org/llama.cpp
- pluribus 仓库: https://github.com/intel-analytics/pluribus
