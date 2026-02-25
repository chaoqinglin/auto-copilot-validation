"""Run a single pipeline stage independently.

Usage:
    python scripts/run_stage.py --stage code_sync
    python scripts/run_stage.py --stage build
    python scripts/run_stage.py --stage eval_launch
    python scripts/run_stage.py --stage run_tests
    python scripts/run_stage.py --stage report
    python scripts/run_stage.py --stage error_analysis --log-path runs/xxx/build.log
"""

import logging
import sys
from pathlib import Path

import click
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models import StageResult


def setup_logging(log_dir: str = "logs") -> None:
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(f"{log_dir}/stage.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


@click.command()
@click.option("--stage", "-s", required=True, help="Stage to run.")
@click.option(
    "--config", "-c",
    default="config/pipeline_config.yaml",
    help="Pipeline config YAML.",
)
@click.option("--log-path", default="", help="Log file for error analysis.")
def main(stage: str, config: str, log_path: str) -> None:
    """Run a single pipeline stage."""
    setup_logging()
    logger = logging.getLogger(__name__)

    with open(config, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    run_dir = Path("runs/manual")
    run_dir.mkdir(parents=True, exist_ok=True)

    result: StageResult

    if stage == "code_sync":
        from src.stages.stage_code_sync import StageCodeSync
        result = StageCodeSync(cfg).execute()

    elif stage == "build":
        from src.stages.stage_build import StageBuild
        result = StageBuild(cfg, run_dir).execute()

    elif stage == "eval_launch":
        from src.stages.stage_eval_launch import StageEvalLaunch
        s = StageEvalLaunch(cfg)
        result = s.execute()
        if result.status.value == "success":
            logger.info("Eval system is running. Press Ctrl+C to stop.")
            try:
                import time
                while True:
                    time.sleep(60)
            except KeyboardInterrupt:
                s.stop()

    elif stage == "run_tests":
        from src.stages.stage_run_tests import StageRunTests
        result = StageRunTests(cfg, run_dir).execute()

    elif stage == "report":
        from src.stages.stage_report import StageReport
        result = StageReport(cfg).execute()

    elif stage == "error_analysis":
        from src.stages.stage_error_analysis import StageErrorAnalysis
        error_data = {}
        if log_path:
            error_data["build_log_path"] = log_path
        result = StageErrorAnalysis(
            cfg, run_dir,
            error_source="build",
            error_data=error_data,
            code_sync_data={},
        ).execute()

    else:
        logger.error(f"Unknown stage: {stage}")
        sys.exit(1)

    status_icon = "✅" if result.status.value == "success" else "❌"
    logger.info(
        f"{status_icon} Stage '{stage}': {result.status.value} "
        f"({result.duration_seconds:.1f}s)"
    )
    if result.errors:
        for err in result.errors:
            logger.info(f"  → {err[:200]}")

    sys.exit(0 if result.status.value == "success" else 1)


if __name__ == "__main__":
    main()
