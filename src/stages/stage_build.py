"""Stage 2: Build & Compile — 执行编译脚本并解析错误。

执行 script/pluribus-pbs_build_release.bat，
捕获 stdout/stderr，解析编译和链接错误。
"""

from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path
from typing import Any

from ..models import BuildData, StageResult, StageStatus
from ..utils.build_parser import BuildErrorParser

logger = logging.getLogger(__name__)


class StageBuild:
    """Stage 2: Execute build script and parse errors."""

    STAGE_NAME = "build"

    def __init__(self, config: dict[str, Any], run_dir: Path):
        # Project root = auto-copilot/ directory (two levels up from this file)
        self._project_root = Path(__file__).resolve().parent.parent.parent

        build_cfg = config.get("build", {})
        self.script_path = str(self._resolve(
            build_cfg.get("script", "../script/pluribus-pbs_build_release.bat")
        ))
        self.timeout = build_cfg.get("timeout_seconds", 3600)
        self.error_patterns = build_cfg.get("error_patterns", [
            r"error C\d+",
            r"LNK\d+",
            r"fatal error",
            r"FAILED:",
        ])
        self.run_dir = run_dir

    def _resolve(self, p: str) -> Path:
        """Resolve a path — relative paths are based on project root (auto-copilot/)."""
        path = Path(p)
        if path.is_absolute():
            return path
        return (self._project_root / path).resolve()

    def execute(self) -> StageResult:
        start = time.time()
        build_log_path = str(self.run_dir / "build.log")
        errors_list: list[str] = []

        try:
            data = self._run_build(build_log_path)
            status = StageStatus.SUCCESS if data.build_success else StageStatus.FAILED
            if not data.build_success:
                errors_list = [e.message for e in data.errors[:20]]  # top 20 errors
        except Exception as e:
            logger.exception(f"Build stage failed: {e}")
            data = BuildData(build_log_path=build_log_path)
            status = StageStatus.FAILED
            errors_list = [str(e)]

        return StageResult(
            stage=self.STAGE_NAME,
            status=status,
            data=data.model_dump(),
            errors=errors_list,
            duration_seconds=time.time() - start,
        )

    def _run_build(self, build_log_path: str) -> BuildData:
        script = Path(self.script_path).resolve()
        if not script.exists():
            raise FileNotFoundError(f"Build script not found: {script}")

        logger.info(f"Executing build script: {script}")
        logger.info(f"Build log: {build_log_path}")

        # 执行编译脚本，合并 stdout + stderr
        result = subprocess.run(
            ["cmd", "/c", str(script)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=self.timeout,
            encoding="utf-8",
            errors="replace",
            cwd=script.parent,
        )

        # 保存完整日志
        Path(build_log_path).write_text(result.stdout or "", encoding="utf-8")

        # 解析错误
        parser = BuildErrorParser(self.error_patterns)
        build_errors = parser.parse(result.stdout or "")
        warnings_count = parser.count_warnings(result.stdout or "")

        build_success = result.returncode == 0 and len(build_errors) == 0

        logger.info(
            f"Build {'succeeded' if build_success else 'FAILED'} "
            f"(exit={result.returncode}, errors={len(build_errors)}, "
            f"warnings={warnings_count})"
        )

        return BuildData(
            build_success=build_success,
            build_log_path=build_log_path,
            errors=build_errors,
            warnings_count=warnings_count,
        )
