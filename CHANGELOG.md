# Changelog — PBS Auto-CI Pipeline

All notable changes to this project will be documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/).

---

## [Unreleased]

### Pending
- Implement `upstream_search.py` — search ggml-org/llama.cpp for related PRs
- End-to-end full pipeline test (all 5 stages sequentially)
- Copilot SDK integration testing (requires `copilot` CLI auth)
- Add `--dry-run` mode to pipeline for CI validation

---

## [0.1.2] - 2026-02-25

### Fixed — Run Tests Stage (stage_run_tests.py)

- **Historical task pollution (false failure)**
  - **Symptom**: PBS Single test exit_code=0 but reported as `failed` with 2 errors
  - **Root cause**: `LogCollector.collect_errors()` scanned ALL `tasks/` subdirectories
    including old historical tasks (Feb 23/24) that had `"status": "failed"` in their
    `status.json` — these stale failures were counted against the current run
  - **Fix**: Added `since_timestamp` parameter to `LogCollector.collect_errors()`;
    `_run_test_script()` records `run_start_ts = time.time()` before execution and
    only scans task dirs modified after that timestamp
  - **Files**: `src/utils/log_collector.py`, `src/stages/stage_run_tests.py`

- **Group test runs when agents are unreachable**
  - **Symptom**: PBS Group test executed even though `10.239.154.51:8001` was
    unreachable; script printed "Agent readiness check failed" but exited with code 0
  - **Fix**: Added `_check_group_agents_ready()` pre-check that reads
    `config/agent_groups.yaml`, pings all server/client agent endpoints via HTTP,
    and skips group test if any agent is unreachable. Also added stdout-based
    detection of "Agent readiness check failed" / "未就绪" as fallback.
  - **Files**: `src/stages/stage_run_tests.py`

### Fixed — All Stages (path resolution)

- **Relative path resolution depends on CWD**
  - **Symptom**: `exit_code=2, No such file or directory` — paths like
    `../pluribus/eval-system-thunderScale/scripts/generate_single_pbs_result.py`
    resolved differently depending on which directory the user ran the script from
  - **Root cause**: `Path("../foo")` resolves relative to `os.getcwd()`, not the
    project root. When `subprocess.run(cwd=...)` changed CWD for the child process,
    the script path was resolved relative to the new CWD, producing doubled paths
    like `pluribus/pluribus/eval-system-thunderScale/...`
  - **Fix**: Every stage now defines `_project_root = Path(__file__).resolve().parent.parent.parent`
    and `_resolve(p)` method that converts relative paths to absolute using the
    `auto-copilot/` directory as base. Applied to ALL config paths in ALL stages.
  - **Files**: `src/pipeline.py`, `src/stages/stage_code_sync.py`,
    `src/stages/stage_build.py`, `src/stages/stage_eval_launch.py`,
    `src/stages/stage_run_tests.py`, `src/stages/stage_report.py`

- **Windows cp1252 encoding crash (UnicodeEncodeError)**
  - **Symptom**: Test script crashed with `UnicodeEncodeError: 'charmap' codec can't
    encode characters` when printing Chinese characters (e.g., `工作目录:`)
  - **Root cause**: Windows subprocess stdout defaults to cp1252 encoding; Chinese
    characters are not representable in cp1252
  - **Fix**: Set `env["PYTHONIOENCODING"] = "utf-8"` in subprocess environment for
    all child Python processes
  - **Files**: `src/stages/stage_run_tests.py`, `src/stages/stage_report.py`

## [0.1.1] - 2026-02-24

### Fixed — Eval Launch Stage (stage_eval_launch.py)

- **Health check treats HTTP 403 as failure**
  - **Symptom**: Eval system was running (manually confirmed) but health check
    polled for 120s and timed out — `/health` endpoint returns 403 without auth
  - **Fix**: `_check_health()` now treats ANY HTTP response (200, 403, etc.) as
    "service is running"; only `ConnectError`/`ConnectTimeout` = not running

- **Wrong backend working directory**
  - **Symptom**: `uvicorn app.main:app` couldn't find `app.main` module because
    CWD was `agent/` instead of `server/` where `app/main.py` lives
  - **Fix**: Added configurable `backend_cwd` / `frontend_cwd` fields; defaults
    to `server/` and `server/frontend/` respectively

- **Subprocess PIPE deadlock**
  - **Symptom**: Backend process appeared to start but health check silently failed
    for 120s with no diagnostic output visible
  - **Root cause**: `stdout=subprocess.PIPE, stderr=subprocess.PIPE` without reading
    can deadlock when pipe buffer fills (~64KB); also health check errors logged at
    DEBUG level (invisible at INFO)
  - **Fix**: Redirect subprocess output to log files (`logs/backend_stdout.log`,
    `logs/backend_stderr.log`); raised health check logging to INFO level; added
    subprocess crash detection during health polling with stderr tail dump on timeout

- **Backend crash not detected during startup**
  - **Fix**: After `Popen()`, wait 3s then `poll()` — if process already exited,
    raise `RuntimeError` with return code + stderr content instead of waiting 120s

## [0.1.0] - 2026-02-24

### Added — Initial Implementation
- 5-stage pipeline: `CODE_SYNC → BUILD → EVAL_LAUNCH → RUN_TESTS → REPORT`
- Pipeline state machine with error analysis branches
- APScheduler integration (cron: `0 2 */2 * *`)
- Pydantic data models for all stage results
- CLI entry points: `run_pipeline.py`, `run_scheduler.py`, `run_stage.py`
- Copilot SDK client wrapper for AI error analysis
- GitHub PR draft generator via `gh` CLI
- Build error parser (MSVC, linker, Ninja, CMake patterns)
- Log collector for tasks/ directory (crash, garbled, regression detection)
- Copilot Skill file at `.copilot/skills/pbs-auto-ci/SKILL.md`
