"""Run the full PBS Auto-CI pipeline once.

Usage:
    python scripts/run_pipeline.py
    python scripts/run_pipeline.py --config config/pipeline_config.yaml
"""

import logging
import sys
from pathlib import Path

import click

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline import Pipeline


def setup_logging(log_dir: str = "logs") -> None:
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(f"{log_dir}/pipeline.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


@click.command()
@click.option(
    "--config", "-c",
    default="config/pipeline_config.yaml",
    help="Path to pipeline configuration YAML.",
)
def main(config: str) -> None:
    """Execute one full pipeline run."""
    setup_logging()
    logger = logging.getLogger(__name__)

    logger.info("=" * 60)
    logger.info("PBS Auto-CI Pipeline — Single Run")
    logger.info("=" * 60)

    pipeline = Pipeline(config)
    run = pipeline.execute(trigger="manual")

    logger.info(f"Pipeline finished: run_id={run.run_id}, state={run.state.value}")

    # 汇总
    for stage_name, result in run.stage_results.items():
        status_icon = "✅" if result.status.value == "success" else "❌"
        logger.info(
            f"  {status_icon} {stage_name}: {result.status.value} "
            f"({result.duration_seconds:.1f}s)"
        )
        if result.errors:
            for err in result.errors[:3]:
                logger.info(f"      → {err[:100]}")

    # 返回码
    sys.exit(0 if run.state.value == "done" else 1)


if __name__ == "__main__":
    main()
