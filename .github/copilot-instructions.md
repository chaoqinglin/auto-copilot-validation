# PBS Auto-CI Pipeline — Copilot Instructions

## Project Context

This is the **PBS Auto-CI Pipeline** (`auto-copilot/`) — a fully unattended CI/CD
automation system for the `pluribus-pbs` project (llama.cpp PBS backend for Intel
integrated GPUs).

## Session Startup — Context Recovery

**At the start of every new session**, immediately gather project context:

1. Read the changelog for the full history of changes and known issues:
   ```
   cat CHANGELOG.md
   ```

2. Check recent git history for the latest modifications:
   ```
   git log --oneline -20
   ```

3. Check if there are any uncommitted changes:
   ```
   git status
   git diff --stat
   ```

This gives you complete memory of all past debugging sessions, fixes, and
architectural decisions.

## Project Architecture

- **5-stage pipeline**: `CODE_SYNC → BUILD → EVAL_LAUNCH → RUN_TESTS → REPORT`
- **Error analysis branch**: On build/test failure → Copilot SDK analysis → upstream PR search → auto PR draft
- **Config**: `config/pipeline_config.yaml` — all paths, commands, thresholds
- **Entry points**: `scripts/run_pipeline.py`, `scripts/run_stage.py`, `scripts/run_scheduler.py`
- **Models**: `src/models.py` — Pydantic models for all stage data

## Key Technical Decisions

1. **All relative paths** in config are resolved via `_resolve()` against
   `auto-copilot/` as project root (not CWD). Every stage has this pattern.

2. **Subprocess encoding**: Always set `env["PYTHONIOENCODING"] = "utf-8"` for
   child Python processes on Windows (cp1252 → UTF-8).

3. **Health check**: HTTP 403 from eval system = service is running (auth required).
   Only `ConnectError` = service not running.

4. **LogCollector timestamp filter**: `collect_errors(since_timestamp=...)` to
   avoid counting historical task failures from `tasks/` directory.

5. **Group agent readiness**: Pre-check all agents in `agent_groups.yaml` before
   running group tests. Skip if any agent is unreachable.

## After Making Changes

Always invoke the **auto-changelog** skill (`.copilot/skills/auto-changelog/SKILL.md`)
to record changes to `CHANGELOG.md` and create a git commit.

## Environment

- Windows 11, Python 3.12 (miniforge3/base)
- Intel oneAPI 2025.3 + MSVC 2022 + Ninja (for pluribus-pbs build)
- Eval system: FastAPI backend (port 8001) + Vue 3 frontend (port 3000)
- Agents: Remote Linux/Windows machines running eval agent on port 8001
