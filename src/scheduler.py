"""Scheduler — 定时调度器，每 2 天触发流水线。

使用 APScheduler 的 CronTrigger 实现定时执行。
"""

from __future__ import annotations

import logging
import signal
import sys
from typing import Any

import yaml
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .pipeline import Pipeline

logger = logging.getLogger(__name__)


class PipelineScheduler:
    """Schedule periodic pipeline runs."""

    def __init__(self, config_path: str = "config/pipeline_config.yaml"):
        self.config_path = config_path
        with open(config_path, "r", encoding="utf-8") as f:
            self.config = yaml.safe_load(f)

        sched_cfg = self.config.get("scheduler", {})
        self.enabled = sched_cfg.get("enabled", True)
        self.cron_expr = sched_cfg.get("cron", "0 2 */2 * *")
        self.interval_days = sched_cfg.get("interval_days", 2)

        self.scheduler = BlockingScheduler()

    def start(self) -> None:
        """Start the scheduler."""
        if not self.enabled:
            logger.warning("Scheduler is disabled in config. Exiting.")
            return

        # 注册定时任务
        self.scheduler.add_job(
            self._run_pipeline,
            CronTrigger.from_crontab(self.cron_expr),
            id="pbs_auto_ci",
            name="PBS Auto-CI Pipeline",
            replace_existing=True,
        )

        # 优雅退出
        signal.signal(signal.SIGINT, self._shutdown)
        signal.signal(signal.SIGTERM, self._shutdown)

        logger.info(
            f"Scheduler started. Pipeline will run on cron: {self.cron_expr}"
        )
        logger.info("Press Ctrl+C to stop.")

        try:
            self.scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            logger.info("Scheduler stopped.")

    def _run_pipeline(self) -> None:
        """Execute one pipeline run."""
        logger.info("=== Scheduled pipeline run starting ===")
        try:
            pipeline = Pipeline(self.config_path)
            run = pipeline.execute(trigger="scheduled")
            logger.info(
                f"Pipeline run {run.run_id} completed: state={run.state.value}"
            )
        except Exception as e:
            logger.exception(f"Scheduled pipeline run failed: {e}")

    def _shutdown(self, signum: int, frame: Any) -> None:
        logger.info("Shutdown signal received. Stopping scheduler...")
        self.scheduler.shutdown(wait=False)
        sys.exit(0)
