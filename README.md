# PBS Auto-CI Pipeline

无人值守的 CI/CD 自动化流水线，用于 llama.cpp PBS 后端的持续集成。

## 功能

- **定期代码同步**: 每 2 天自动拉取 `pbs-upstream-cff777f` 分支最新代码
- **自动编译构建**: 执行 PBS 后端编译脚本，捕获和解析错误
- **自动化测试**: 运行 PBS 单节点和多节点 LLM 推理评估测试
- **AI 错误分析**: 使用 GitHub Copilot SDK 分析编译/测试错误
- **上游 PR 搜索**: 自动在 `ggml-org/llama.cpp` 搜索相关修复
- **自动 PR 生成**: 生成修复代码 PR 草稿供人工审核

## 快速开始

```bash
# 安装依赖
cd auto-copilot
pip install -r requirements.txt

# 运行完整流水线（一次）
python scripts/run_pipeline.py

# 启动定时调度器（每 2 天自动执行）
python scripts/run_scheduler.py

# 运行单个阶段
python scripts/run_stage.py --stage code_sync
python scripts/run_stage.py --stage build
python scripts/run_stage.py --stage run_tests
```

## 前置条件

- Python 3.10+
- GitHub Copilot CLI (`copilot --version`)
- GitHub CLI (`gh auth status`)
- Intel oneAPI 2025.3
- Visual Studio 2022 Professional
- Node.js 18+ (评估系统前端)

## 架构

详见 [task_plan.md](task_plan.md) 和 [notes.md](notes.md)。

## 配置

主配置文件: `config/pipeline_config.yaml`

## 许可

Internal use only.
