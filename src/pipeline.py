"""Pipeline Orchestrator — 主状态机，驱动所有 Stage 的执行。

流程:
    CODE_SYNC → BUILD → EVAL_LAUNCH → RUN_TESTS → REPORT → DONE
                  ↓                        ↓
          BUILD_ERROR_ANALYSIS     TEST_ERROR_ANALYSIS
                  ↓                        ↓
                DONE                     DONE
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from .models import (
    AnalysisResult,
    BuildData,
    CodeSyncData,
    EvalLaunchData,
    PipelineRun,
    PipelineState,
    ReportData,
    StageResult,
    StageStatus,
    TestData,
)
from .stages.stage_build import StageBuild
from .stages.stage_code_sync import StageCodeSync
from .stages.stage_error_analysis import StageErrorAnalysis
from .stages.stage_eval_launch import StageEvalLaunch
from .stages.stage_report import StageReport
from .stages.stage_run_tests import StageRunTests

logger = logging.getLogger(__name__)


class Pipeline:
    """PBS Auto-CI Pipeline orchestrator.

    Loads configuration, manages stage transitions, and persists run state.
    """

    def __init__(self, config_path: str = "config/pipeline_config.yaml"):
        # Project root = auto-copilot/ directory (two levels up from this file)
        self._project_root = Path(__file__).resolve().parent.parent

        self.config = self._load_config(
            str(self._resolve(config_path))
        )
        self.runs_dir = self._resolve(
            self.config.get("output", {}).get("runs_dir", "./runs")
        )
        self.runs_dir.mkdir(parents=True, exist_ok=True)

        # Current run
        self.run: PipelineRun | None = None

    def _resolve(self, p: str) -> Path:
        """Resolve a path — relative paths are based on project root (auto-copilot/)."""
        path = Path(p)
        if path.is_absolute():
            return path
        return (self._project_root / path).resolve()

    # ------------------------------------------------------------------
    # Config
    # ------------------------------------------------------------------

    @staticmethod
    def _load_config(path: str) -> dict[str, Any]:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    # ------------------------------------------------------------------
    # Run lifecycle
    # ------------------------------------------------------------------

    def start_run(self, trigger: str = "manual") -> PipelineRun:
        """Create a new pipeline run."""
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_dir = self.runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        self.run = PipelineRun(
            run_id=run_id,
            state=PipelineState.IDLE,
            trigger=trigger,
            config_snapshot=self.config,
        )
        self._save_state()
        logger.info(f"Pipeline run started: {run_id} (trigger={trigger})")
        return self.run

    def execute(self, trigger: str = "manual") -> PipelineRun:
        """Execute the full pipeline end-to-end."""
        self.start_run(trigger=trigger)
        assert self.run is not None

        try:
            # --- Stage 1: Code Sync ---
            self._transition(PipelineState.CODE_SYNC)
            sync_result = self._run_stage_code_sync()
            if sync_result.status == StageStatus.FAILED:
                self._transition(PipelineState.FAILED)
                return self.run

            code_data = CodeSyncData(**sync_result.data)
            if not code_data.has_new_code:
                logger.info("No new code detected. Pipeline complete.")
                self._transition(PipelineState.DONE)
                return self.run

            # --- Stage 2: Build ---
            self._transition(PipelineState.BUILD)
            build_result = self._run_stage_build()
            build_data = BuildData(**build_result.data)

            if not build_data.build_success:
                logger.warning("Build failed. Entering error analysis.")
                self._transition(PipelineState.BUILD_ERROR_ANALYSIS)
                self._run_stage_error_analysis(
                    error_source="build",
                    error_data=build_result.data,
                    code_sync_data=sync_result.data,
                )
                self._transition(PipelineState.DONE)
                return self.run

            # --- Stage 3: Eval System Launch ---
            self._transition(PipelineState.EVAL_LAUNCH)
            launch_result = self._run_stage_eval_launch()
            launch_data = EvalLaunchData(**launch_result.data)

            if not launch_data.eval_system_ready:
                logger.error("Eval system failed to start.")
                self._transition(PipelineState.FAILED)
                return self.run

            # --- Stage 4: Run Tests ---
            self._transition(PipelineState.RUN_TESTS)
            test_result = self._run_stage_run_tests()
            test_data = TestData(**test_result.data)

            has_test_errors = len(test_data.test_errors) > 0
            if has_test_errors:
                logger.warning("Test errors detected. Entering error analysis.")
                self._transition(PipelineState.TEST_ERROR_ANALYSIS)
                self._run_stage_error_analysis(
                    error_source="test",
                    error_data=test_result.data,
                    code_sync_data=sync_result.data,
                )

            # --- Stage 5: Report ---
            self._transition(PipelineState.REPORT)
            self._run_stage_report()

            self._transition(PipelineState.DONE)
            return self.run

        except Exception as e:
            logger.exception(f"Pipeline execution failed: {e}")
            if self.run:
                self.run.state = PipelineState.FAILED
                self._save_state()
            raise

        finally:
            if self.run:
                self.run.completed_at = datetime.now()
                self._save_state()
                self._cleanup()

    # ------------------------------------------------------------------
    # Stage runners
    # ------------------------------------------------------------------

    def _run_stage_code_sync(self) -> StageResult:
        stage = StageCodeSync(self.config)
        result = stage.execute()
        self._record_result(result)
        return result

    def _run_stage_build(self) -> StageResult:
        stage = StageBuild(self.config, self._run_dir())
        result = stage.execute()
        self._record_result(result)
        return result

    def _run_stage_eval_launch(self) -> StageResult:
        stage = StageEvalLaunch(self.config)
        result = stage.execute()
        self._record_result(result)
        return result

    def _run_stage_run_tests(self) -> StageResult:
        stage = StageRunTests(self.config, self._run_dir())
        result = stage.execute()
        self._record_result(result)
        return result

    def _run_stage_report(self) -> StageResult:
        stage = StageReport(self.config)
        result = stage.execute()
        self._record_result(result)
        return result

    def _run_stage_error_analysis(
        self,
        error_source: str,
        error_data: dict,
        code_sync_data: dict,
    ) -> StageResult:
        stage = StageErrorAnalysis(
            self.config,
            self._run_dir(),
            error_source=error_source,
            error_data=error_data,
            code_sync_data=code_sync_data,
        )
        result = stage.execute()
        self._record_result(result)
        return result

    # ------------------------------------------------------------------
    # State management
    # ------------------------------------------------------------------

    def _transition(self, new_state: PipelineState) -> None:
        assert self.run is not None
        logger.info(f"Pipeline: {self.run.state.value} → {new_state.value}")
        self.run.state = new_state
        self._save_state()

    def _record_result(self, result: StageResult) -> None:
        assert self.run is not None
        self.run.stage_results[result.stage] = result
        self._save_state()

    def _save_state(self) -> None:
        if not self.run:
            return
        state_path = self._run_dir() / "run_state.json"
        state_path.write_text(
            self.run.model_dump_json(indent=2),
            encoding="utf-8",
        )

    def _run_dir(self) -> Path:
        assert self.run is not None
        d = self.runs_dir / self.run.run_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _cleanup(self) -> None:
        """Cleanup resources (e.g. stop eval system processes)."""
        # StageEvalLaunch registers its PIDs; we stop them here if needed.
        logger.info("Pipeline cleanup complete.")
