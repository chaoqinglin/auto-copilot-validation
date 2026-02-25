"""Log collector — 从 tasks/ 目录收集测试错误日志。

扫描 tasks/ 目录下的任务子目录，检测各种错误类型:
- crash (exit code 139, SIGSEGV)
- garbled output (printable_ratio < threshold)
- regression (ΔPPL% > threshold)
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from ..models import ErrorType, TestError

logger = logging.getLogger(__name__)

# 错误检测正则
SEGFAULT_RE = re.compile(
    r"segmentation fault|sigsegv|exit.code.*139|signal.*11",
    re.IGNORECASE,
)
CRASH_RE = re.compile(
    r"abort|core.dumped|exception|terminated|fatal|access.violation",
    re.IGNORECASE,
)
GARBLED_RE = re.compile(
    r"printable_ratio.*?([0-9.]+)|quality.*fail|garbled|乱码",
    re.IGNORECASE,
)


class LogCollector:
    """Collect and classify test errors from task directories."""

    def __init__(
        self,
        tasks_dir: Path,
        quality_thresholds: dict[str, float] | None = None,
    ):
        self.tasks_dir = tasks_dir
        self.thresholds = quality_thresholds or {
            "printable_ratio": 0.90,
            "ppl_delta_threshold": 5.0,
        }

    def collect_errors(
        self, test_type: str = "", since_timestamp: float = 0.0
    ) -> list[TestError]:
        """Scan task directories for errors.

        Args:
            test_type: Filter label (for logging only).
            since_timestamp: Only scan task dirs modified after this epoch time.
                            If 0, scan all (backward compat).
        """
        errors: list[TestError] = []

        if not self.tasks_dir.exists():
            logger.warning(f"Tasks directory not found: {self.tasks_dir}")
            return errors

        for task_dir in sorted(self.tasks_dir.iterdir(), reverse=True):
            if not task_dir.is_dir():
                continue

            # Skip old task directories if a timestamp filter is set
            if since_timestamp > 0:
                try:
                    dir_mtime = task_dir.stat().st_mtime
                    if dir_mtime < since_timestamp:
                        continue
                except OSError:
                    continue

            # 只检查最近的任务目录
            task_errors = self._scan_task_dir(task_dir, test_type)
            errors.extend(task_errors)

            # 只检查最近的几个任务
            if len(errors) > 50:
                break

        logger.info(f"Collected {len(errors)} test errors from {self.tasks_dir}")
        return errors

    def _scan_task_dir(
        self, task_dir: Path, test_type: str
    ) -> list[TestError]:
        """Scan a single task directory for errors."""
        errors: list[TestError] = []

        # 检查 stdout.log 和 stderr.log
        for log_name in ["stdout.log", "stderr.log", "output.log"]:
            log_file = task_dir / log_name
            if log_file.exists():
                content = log_file.read_text(encoding="utf-8", errors="replace")
                errors.extend(self._detect_errors_in_log(
                    content, str(task_dir), log_name
                ))

        # 检查 JSON 结果文件
        for json_file in task_dir.glob("*.json"):
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
                errors.extend(self._detect_errors_in_result(
                    data, str(task_dir), json_file.name
                ))
            except (json.JSONDecodeError, Exception):
                pass

        return errors

    def _detect_errors_in_log(
        self, content: str, task_dir: str, log_name: str
    ) -> list[TestError]:
        """Detect error patterns in log content."""
        errors: list[TestError] = []

        # Segfault / crash
        if SEGFAULT_RE.search(content):
            # 提取最后 20 行作为摘要
            excerpt = "\n".join(content.splitlines()[-20:])
            errors.append(TestError(
                error_type=ErrorType.CRASH,
                task_dir=task_dir,
                log_excerpt=excerpt[:500],
                test_name=log_name,
            ))

        elif CRASH_RE.search(content):
            excerpt = "\n".join(content.splitlines()[-20:])
            errors.append(TestError(
                error_type=ErrorType.CRASH,
                task_dir=task_dir,
                log_excerpt=excerpt[:500],
                test_name=log_name,
            ))

        # Garbled output detection
        m = GARBLED_RE.search(content)
        if m:
            try:
                ratio = float(m.group(1)) if m.group(1) else 0.0
                if ratio < self.thresholds.get("printable_ratio", 0.90):
                    errors.append(TestError(
                        error_type=ErrorType.GARBLED,
                        task_dir=task_dir,
                        log_excerpt=f"printable_ratio={ratio}",
                        test_name=log_name,
                    ))
            except (ValueError, IndexError):
                pass

        return errors

    def _detect_errors_in_result(
        self, data: dict[str, Any], task_dir: str, file_name: str
    ) -> list[TestError]:
        """Detect errors in JSON result files."""
        errors: list[TestError] = []

        # 检查 PPL 回归
        if "ppl_delta_pct" in data:
            delta = abs(data["ppl_delta_pct"])
            threshold = self.thresholds.get("ppl_delta_threshold", 5.0)
            if delta > threshold:
                errors.append(TestError(
                    error_type=ErrorType.REGRESSION,
                    model=data.get("model", ""),
                    task_dir=task_dir,
                    log_excerpt=f"ΔPPL={delta:.2f}% (threshold={threshold}%)",
                    test_name=file_name,
                    ppl_delta=delta,
                ))

        # 检查 functional test 失败
        if data.get("status") == "failed" or data.get("success") is False:
            errors.append(TestError(
                error_type=ErrorType.UNKNOWN,
                model=data.get("model", ""),
                task_dir=task_dir,
                log_excerpt=data.get("error", "Test marked as failed"),
                test_name=file_name,
                exit_code=data.get("exit_code"),
            ))

        return errors

    def get_recent_task_dirs(
        self, test_type: str, count: int = 5
    ) -> list[str]:
        """Get paths of the most recent task directories."""
        if not self.tasks_dir.exists():
            return []
        dirs = sorted(
            (d for d in self.tasks_dir.iterdir() if d.is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return [str(d) for d in dirs[:count]]
