"""Stage 4: Run Tests — 执行 PBS 单节点和多节点测试。

执行 generate_single_pbs_result.py 和 generate_group_pbs_result.py，
监控 tasks/ 目录的运行日志，检测 crash / 乱码 / 回归错误。
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

from ..models import ErrorType, StageResult, StageStatus, TestData, TestError
from ..utils.log_collector import LogCollector

logger = logging.getLogger(__name__)


class StageRunTests:
    """Stage 4: Execute PBS Single and Group tests."""

    STAGE_NAME = "run_tests"

    def __init__(self, config: dict[str, Any], run_dir: Path):
        # Project root = auto-copilot/ directory (two levels up from this file)
        self._project_root = Path(__file__).resolve().parent.parent.parent

        tests_cfg = config.get("tests", {})
        self.eval_config = self._resolve(tests_cfg.get(
            "eval_config",
            "../pluribus/eval-system-thunderScale/config/eval_config.yaml",
        ))
        self.report_config = self._resolve(tests_cfg.get(
            "report_config",
            "../pluribus/eval-system-thunderScale/config/report_config.yaml",
        ))
        self.tasks_dir = self._resolve(tests_cfg.get(
            "tasks_dir",
            "../pluribus/eval-system-thunderScale/tasks",
        ))
        self.reports_dir = self._resolve(tests_cfg.get(
            "reports_dir",
            "../pluribus/eval-system-thunderScale/reports",
        ))
        self.scripts_dir = self._resolve(tests_cfg.get(
            "scripts_dir",
            "../pluribus/eval-system-thunderScale/scripts",
        ))
        self.run_single = tests_cfg.get("run_single", True)
        self.run_group = tests_cfg.get("run_group", True)
        self.test_timeout = config.get("timeouts", {}).get("test_timeout", 7200)
        self.run_dir = run_dir
        self.quality_thresholds = config.get("tests", {}).get("quality_thresholds", {
            "printable_ratio": 0.90,
            "ppl_delta_threshold": 5.0,
        })

        # Agent groups config for pre-readiness check
        eval_system_dir = self._resolve(
            config.get("eval_system", {}).get(
                "server_dir", "../pluribus/eval-system-thunderScale"
            )
        )
        self.agent_groups_config = eval_system_dir / "config" / "agent_groups.yaml"
        self.agent_port = 8001  # Default agent API port

    def _resolve(self, p: str) -> Path:
        """Resolve a path — relative paths are based on project root (auto-copilot/)."""
        path = Path(p)
        if path.is_absolute():
            return path
        return (self._project_root / path).resolve()

    def execute(self) -> StageResult:
        start = time.time()
        all_errors: list[str] = []
        test_errors: list[TestError] = []
        task_dirs: list[str] = []

        single_ok: bool | None = None
        group_ok: bool | None = None

        try:
            # PBS 单 Agent 测试
            if self.run_single:
                logger.info("=== Running PBS Single Agent Test ===")
                single_ok, s_errors, s_dirs = self._run_test_script(
                    "generate_single_pbs_result.py", "pbs_single"
                )
                test_errors.extend(s_errors)
                task_dirs.extend(s_dirs)
                if not single_ok:
                    all_errors.append("PBS Single Agent test failed")

            # PBS 多节点测试
            if self.run_group:
                logger.info("=== Running PBS Group (Multi-node) Test ===")
                # Pre-check: verify group agents are reachable before running
                if not self._check_group_agents_ready():
                    logger.warning(
                        "Skipping PBS Group test — not all agents are reachable."
                    )
                    all_errors.append(
                        "PBS Group test skipped: agent(s) not ready"
                    )
                else:
                    group_ok, g_errors, g_dirs = self._run_test_script(
                        "generate_group_pbs_result.py", "pbs_group"
                    )
                    test_errors.extend(g_errors)
                    task_dirs.extend(g_dirs)
                    if not group_ok:
                        all_errors.append("PBS Group test failed")

            status = StageStatus.SUCCESS if not all_errors else StageStatus.FAILED

        except Exception as e:
            logger.exception(f"Test execution failed: {e}")
            status = StageStatus.FAILED
            all_errors.append(str(e))

        data = TestData(
            single_test_success=single_ok,
            group_test_success=group_ok,
            test_errors=test_errors,
            task_dirs=task_dirs,
        )

        return StageResult(
            stage=self.STAGE_NAME,
            status=status,
            data=data.model_dump(),
            errors=all_errors,
            duration_seconds=time.time() - start,
        )

    def _run_test_script(
        self,
        script_name: str,
        test_type: str,
    ) -> tuple[bool, list[TestError], list[str]]:
        """Run a test script and collect results.

        Returns:
            (success, errors, task_directories)
        """
        script_path = self.scripts_dir / script_name
        if not script_path.exists():
            raise FileNotFoundError(f"Test script not found: {script_path}")

        cmd = [
            "python",
            str(script_path),
            "--config",
            str(self.eval_config),
        ]

        logger.info(f"Executing: {' '.join(cmd)}")

        # Record timestamp BEFORE running so LogCollector only checks new tasks
        run_start_ts = time.time()

        # 保存测试输出日志
        log_path = self.run_dir / f"{test_type}_output.log"

        # Ensure child Python process uses UTF-8 for stdout (Windows defaults to cp1252)
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=self.test_timeout,
            encoding="utf-8",
            errors="replace",
            cwd=str(self.scripts_dir.parent),
            env=env,
        )

        log_path.write_text(result.stdout or "", encoding="utf-8")

        # Check for agent readiness failures in stdout
        stdout_text = result.stdout or ""
        agent_not_ready = (
            "Agent readiness check failed" in stdout_text
            or "\u672a\u5c31\u7eea" in stdout_text  # 未就绪 (Chinese: not ready)
            or "Group \u672a\u5c31\u7eea" in stdout_text  # Group 未就绪
        )
        if agent_not_ready:
            logger.warning(
                f"{test_type}: Agent readiness check failed — "
                f"some agents are unreachable. Treating as skip, not failure."
            )
            return False, [TestError(
                error_type=ErrorType.UNKNOWN,
                task_dir="",
                log_excerpt="Agent readiness check failed (agent unreachable)",
                test_name=test_type,
            )], []

        # 收集 tasks/ 目录下的错误日志 — only tasks created during this run
        collector = LogCollector(self.tasks_dir, self.quality_thresholds)
        test_errors = collector.collect_errors(test_type, since_timestamp=run_start_ts)
        task_dirs = collector.get_recent_task_dirs(test_type)

        success = result.returncode == 0 and len(test_errors) == 0

        logger.info(
            f"{test_type}: exit_code={result.returncode}, "
            f"errors={len(test_errors)}, success={success}"
        )

        return success, test_errors, task_dirs

    def _check_group_agents_ready(self) -> bool:
        """Pre-check that all group agents are reachable before running group tests.

        Reads agent_groups.yaml to find all server and client agent hosts,
        then pings each one. Returns True only if ALL agents respond.
        """
        if not self.agent_groups_config.exists():
            logger.warning(
                f"Agent groups config not found: {self.agent_groups_config}. "
                f"Skipping readiness check (will let test script handle it)."
            )
            return True  # optimistic: let the test script decide

        try:
            with open(self.agent_groups_config, "r", encoding="utf-8") as f:
                groups_cfg = yaml.safe_load(f)
        except Exception as e:
            logger.warning(f"Failed to load agent groups config: {e}")
            return True

        groups = groups_cfg.get("groups", [])
        if not groups:
            logger.info("No agent groups configured. Skipping readiness check.")
            return True

        all_ready = True
        for group in groups:
            group_id = group.get("group_id", "unknown")
            for role in ["server_agent", "client_agent"]:
                agent = group.get(role, {})
                host = agent.get("host", "")
                if not host:
                    continue
                url = f"http://{host}:{self.agent_port}/api/v1/status"
                try:
                    resp = httpx.get(url, timeout=10)
                    logger.info(
                        f"  ✔ {group_id}/{role} ({host}:{self.agent_port}): "
                        f"HTTP {resp.status_code}"
                    )
                except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                    logger.error(
                        f"  ✘ {group_id}/{role} ({host}:{self.agent_port}): "
                        f"unreachable — {type(e).__name__}"
                    )
                    all_ready = False
                except Exception as e:
                    logger.warning(
                        f"  ? {group_id}/{role} ({host}:{self.agent_port}): "
                        f"unexpected error — {e}"
                    )
                    all_ready = False

        return all_ready
