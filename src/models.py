"""Pydantic data models for the PBS Auto-CI pipeline."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class StageStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    RUNNING = "running"


class PipelineState(str, Enum):
    IDLE = "idle"
    CODE_SYNC = "code_sync"
    BUILD = "build"
    EVAL_LAUNCH = "eval_launch"
    RUN_TESTS = "run_tests"
    REPORT = "report"
    BUILD_ERROR_ANALYSIS = "build_error_analysis"
    TEST_ERROR_ANALYSIS = "test_error_analysis"
    DONE = "done"
    FAILED = "failed"


class ErrorType(str, Enum):
    COMPILE = "compile"
    LINK = "link"
    CRASH = "crash"
    GARBLED = "garbled"
    REGRESSION = "regression"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"


# ---------------------------------------------------------------------------
# Stage Results
# ---------------------------------------------------------------------------

class StageResult(BaseModel):
    """Result returned by each pipeline stage."""
    stage: str
    status: StageStatus
    data: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    duration_seconds: float = 0.0
    timestamp: datetime = Field(default_factory=datetime.now)


class CommitInfo(BaseModel):
    """Information about a single git commit."""
    hash: str
    short_hash: str
    author: str
    date: str
    message: str
    files_changed: list[str] = Field(default_factory=list)


class CodeSyncData(BaseModel):
    """Data produced by Stage 1 — Code Sync."""
    has_new_code: bool = False
    old_head: str = ""
    new_head: str = ""
    new_commits: list[CommitInfo] = Field(default_factory=list)
    diff_summary: str = ""
    diff_stat: str = ""


class BuildError(BaseModel):
    """A single parsed build error."""
    error_type: ErrorType = ErrorType.COMPILE
    file: str = ""
    line: int = 0
    code: str = ""          # e.g., "C2039", "LNK2019"
    message: str = ""
    raw_line: str = ""


class BuildData(BaseModel):
    """Data produced by Stage 2 — Build."""
    build_success: bool = False
    build_log_path: str = ""
    errors: list[BuildError] = Field(default_factory=list)
    warnings_count: int = 0
    build_dir: str = ""


class EvalLaunchData(BaseModel):
    """Data produced by Stage 3 — Eval System Launch."""
    eval_system_ready: bool = False
    backend_pid: Optional[int] = None
    frontend_pid: Optional[int] = None
    health_url: str = ""


class TestError(BaseModel):
    """A single test error found during evaluation."""
    error_type: ErrorType
    model: str = ""
    test_name: str = ""
    task_dir: str = ""
    log_excerpt: str = ""
    exit_code: Optional[int] = None
    ppl_delta: Optional[float] = None


class TestData(BaseModel):
    """Data produced by Stage 4 — Run Tests."""
    single_test_success: Optional[bool] = None
    group_test_success: Optional[bool] = None
    test_errors: list[TestError] = Field(default_factory=list)
    task_dirs: list[str] = Field(default_factory=list)
    results_summary: dict[str, Any] = Field(default_factory=dict)


class ReportData(BaseModel):
    """Data produced by Stage 5 — Report Generation."""
    report_path: str = ""
    report_generated: bool = False


class AnalysisResult(BaseModel):
    """Result from Copilot SDK error analysis."""
    root_cause: str = ""
    likely_culprit_commit: str = ""
    suggested_fix: str = ""
    confidence: float = 0.0
    upstream_related_prs: list[str] = Field(default_factory=list)
    analysis_report_path: str = ""
    pr_draft_path: str = ""
    pr_created: bool = False
    pr_url: str = ""


# ---------------------------------------------------------------------------
# Pipeline Run
# ---------------------------------------------------------------------------

class PipelineRun(BaseModel):
    """Complete state of a single pipeline run."""
    run_id: str
    state: PipelineState = PipelineState.IDLE
    started_at: datetime = Field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None
    stage_results: dict[str, StageResult] = Field(default_factory=dict)
    trigger: str = "manual"  # "manual" | "scheduled"
    config_snapshot: dict[str, Any] = Field(default_factory=dict)

    def is_terminal(self) -> bool:
        return self.state in (PipelineState.DONE, PipelineState.FAILED)
