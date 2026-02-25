"""Start the PBS Auto-CI scheduled pipeline.

Usage:
    python scripts/run_scheduler.py
    python scripts/run_scheduler.py --config config/pipeline_config.yaml
"""

import logging
import sys
from pathlib import Path

import click

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.scheduler import PipelineScheduler


def setup_logging(log_dir: str = "logs") -> None:
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(f"{log_dir}/scheduler.log", encoding="utf-8"),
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
    """Start the scheduled pipeline runner."""
    setup_logging()
    logger = logging.getLogger(__name__)

    logger.info("=" * 60)
    logger.info("PBS Auto-CI Pipeline — Scheduler Mode")
    logger.info("=" * 60)

    scheduler = PipelineScheduler(config)
    scheduler.start()


if __name__ == "__main__":
    main()
