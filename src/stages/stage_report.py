"""Stage 5: Report Generation — 生成评估报告。

执行 generate_eval_report.py 生成 HTML 评估报告。
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from ..models import ReportData, StageResult, StageStatus

logger = logging.getLogger(__name__)


class StageReport:
    """Stage 5: Generate evaluation report."""

    STAGE_NAME = "report"

    def __init__(self, config: dict[str, Any]):
        # Project root = auto-copilot/ directory (two levels up from this file)
        self._project_root = Path(__file__).resolve().parent.parent.parent

        tests_cfg = config.get("tests", {})
        self.report_config = str(self._resolve(tests_cfg.get(
            "report_config",
            "../pluribus/eval-system-thunderScale/config/report_config.yaml",
        )))
        self.report_cmd = tests_cfg.get("report_cmd", "")
        self.scripts_dir = self._resolve(tests_cfg.get(
            "scripts_dir",
            "../pluribus/eval-system-thunderScale/scripts",
        ))
        self.reports_dir = self._resolve(tests_cfg.get(
            "reports_dir",
            "../pluribus/eval-system-thunderScale/reports",
        ))
        self.timeout = config.get("timeouts", {}).get("report_timeout", 600)

    def _resolve(self, p: str) -> Path:
        """Resolve a path — relative paths are based on project root (auto-copilot/)."""
        path = Path(p)
        if path.is_absolute():
            return path
        return (self._project_root / path).resolve()

    def execute(self) -> StageResult:
        start = time.time()
        try:
            data = self._generate_report()
            status = (
                StageStatus.SUCCESS if data.report_generated
                else StageStatus.FAILED
            )
            errors = [] if data.report_generated else ["Report generation failed"]
        except Exception as e:
            logger.exception(f"Report generation failed: {e}")
            data = ReportData()
            status = StageStatus.FAILED
            errors = [str(e)]

        return StageResult(
            stage=self.STAGE_NAME,
            status=status,
            data=data.model_dump(),
            errors=errors,
            duration_seconds=time.time() - start,
        )

    def _generate_report(self) -> ReportData:
        # 构建命令
        if self.report_cmd:
            cmd = self.report_cmd.split()
        else:
            script = self.scripts_dir / "generate_eval_report.py"
            cmd = [
                "python",
                str(script),
                "--config",
                str(self.report_config),
            ]

        logger.info(f"Generating report: {' '.join(cmd)}")

        # Ensure child Python process uses UTF-8 for stdout (Windows cp1252 fix)
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=self.timeout,
            encoding="utf-8",
            errors="replace",
            cwd=str(self.scripts_dir.parent),
            env=env,
        )

        if result.returncode != 0:
            logger.error(f"Report generation failed (exit={result.returncode})")
            logger.error(result.stdout[-500:] if result.stdout else "No output")
            return ReportData(report_generated=False)

        # 查找生成的报告文件
        today = datetime.now().strftime("%Y-%m-%d")
        report_pattern = f"pbs_eval_report*{today}*.html"
        report_files = list(self.reports_dir.glob(report_pattern))

        if not report_files:
            # 尝试更宽泛的搜索
            report_files = sorted(
                self.reports_dir.glob("pbs_eval_report*.html"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )

        report_path = str(report_files[0]) if report_files else ""
        logger.info(f"Report generated: {report_path}")

        return ReportData(
            report_path=report_path,
            report_generated=bool(report_path),
        )
