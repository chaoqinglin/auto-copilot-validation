"""Stage 3: Eval System Launch — 启动评估系统后端和前端。

启动 FastAPI 后端 (uvicorn) 和 Vue 前端 (npm run dev)，
轮询健康检查端点直到系统就绪。
"""

from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

from ..models import EvalLaunchData, StageResult, StageStatus

logger = logging.getLogger(__name__)


class StageEvalLaunch:
    """Stage 3: Start eval system backend and frontend."""

    STAGE_NAME = "eval_launch"

    # Track subprocesses for cleanup
    _backend_proc: subprocess.Popen | None = None
    _frontend_proc: subprocess.Popen | None = None

    def __init__(self, config: dict[str, Any]):
        eval_cfg = config.get("eval_system", {})

        # Project root = auto-copilot/ directory (two levels up from this file)
        self._project_root = Path(__file__).resolve().parent.parent.parent

        self.server_dir = self._resolve(eval_cfg.get(
            "server_dir", "../pluribus/eval-system-thunderScale"
        ))
        self.backend_cmd = eval_cfg.get(
            "backend_cmd",
            "uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload",
        )
        self.frontend_cmd = eval_cfg.get("frontend_cmd", "npm run dev")
        self.health_url = eval_cfg.get(
            "health_url", "http://localhost:8001/health"
        )
        self.startup_timeout = eval_cfg.get("startup_timeout", 120)

        # Working directories — configurable, with sensible defaults
        # backend_cwd: where uvicorn/app.main lives (server/)
        # frontend_cwd: where package.json lives (server/frontend/)
        self.backend_cwd = self._resolve(eval_cfg.get(
            "backend_cwd", str(self.server_dir / "server")
        ))
        self.frontend_cwd = self._resolve(eval_cfg.get(
            "frontend_cwd", str(self.server_dir / "server" / "frontend")
        ))

    def _resolve(self, p: str) -> Path:
        """Resolve a path — relative paths are based on project root (auto-copilot/)."""
        path = Path(p)
        if path.is_absolute():
            return path
        return (self._project_root / path).resolve()

    def execute(self) -> StageResult:
        start = time.time()
        try:
            data = self._launch()
            status = (
                StageStatus.SUCCESS if data.eval_system_ready
                else StageStatus.FAILED
            )
            errors = [] if data.eval_system_ready else ["Eval system not ready"]
        except Exception as e:
            logger.exception(f"Eval launch failed: {e}")
            data = EvalLaunchData()
            status = StageStatus.FAILED
            errors = [str(e)]

        return StageResult(
            stage=self.STAGE_NAME,
            status=status,
            data=data.model_dump(),
            errors=errors,
            duration_seconds=time.time() - start,
        )

    def _launch(self) -> EvalLaunchData:
        # 检查服务是否已经运行
        if self._check_health():
            logger.info("Eval system is already running.")
            return EvalLaunchData(
                eval_system_ready=True,
                health_url=self.health_url,
            )

        # 启动后端
        logger.info(f"Starting backend: {self.backend_cmd}")
        logger.info(f"Backend cwd: {self.backend_cwd}")
        if not self.backend_cwd.exists():
            raise FileNotFoundError(
                f"Backend working directory not found: {self.backend_cwd}"
            )
        # Redirect subprocess output to log files to prevent pipe buffer deadlock
        log_dir = self._project_root / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        self._backend_log = log_dir / "backend_stdout.log"
        self._backend_err = log_dir / "backend_stderr.log"
        backend_out_f = open(self._backend_log, "w", encoding="utf-8")
        backend_err_f = open(self._backend_err, "w", encoding="utf-8")

        self._backend_proc = subprocess.Popen(
            self.backend_cmd.split(),
            cwd=str(self.backend_cwd),
            stdout=backend_out_f,
            stderr=backend_err_f,
        )
        logger.info(f"Backend started (PID={self._backend_proc.pid}), logs → {self._backend_log}")

        # 等 3 秒后检查进程是否已崩溃退出
        time.sleep(3)
        if self._backend_proc.poll() is not None:
            rc = self._backend_proc.returncode
            stderr_out = self._backend_err.read_text(encoding="utf-8", errors="replace")[:2000]
            raise RuntimeError(
                f"Backend process exited immediately (rc={rc}).\n"
                f"Command: {self.backend_cmd}\n"
                f"CWD: {self.backend_cwd}\n"
                f"Stderr: {stderr_out}"
            )

        # 启动前端
        logger.info(f"Starting frontend: {self.frontend_cmd}")
        logger.info(f"Frontend cwd: {self.frontend_cwd}")
        if self.frontend_cwd.exists():
            frontend_out_f = open(log_dir / "frontend_stdout.log", "w", encoding="utf-8")
            frontend_err_f = open(log_dir / "frontend_stderr.log", "w", encoding="utf-8")
            self._frontend_proc = subprocess.Popen(
                self.frontend_cmd,
                cwd=str(self.frontend_cwd),
                stdout=frontend_out_f,
                stderr=frontend_err_f,
                shell=True,
            )
        else:
            logger.warning(
                f"Frontend directory not found: {self.frontend_cwd}. "
                f"Skipping frontend launch."
            )

        # 等待后端就绪
        ready = self._wait_for_health()

        return EvalLaunchData(
            eval_system_ready=ready,
            backend_pid=self._backend_proc.pid if self._backend_proc else None,
            frontend_pid=self._frontend_proc.pid if self._frontend_proc else None,
            health_url=self.health_url,
        )

    def _check_health(self) -> bool:
        """Check if the eval system is responding.

        Any HTTP response (including 403) means the service is running.
        Only connection errors (refused, timeout) mean it's not running.
        """
        try:
            resp = httpx.get(self.health_url, timeout=5)
            # Any HTTP response means the server is up
            # 200 = healthy, 403 = running but auth required, etc.
            logger.info(
                f"Health check: HTTP {resp.status_code} — service is running"
            )
            return True
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            # Service is not running yet
            logger.info(f"Health check: not ready — {type(e).__name__}")
            return False
        except Exception as e:
            logger.info(f"Health check: unexpected error — {e}")
            return False

    def _wait_for_health(self) -> bool:
        logger.info(
            f"Waiting for eval system health check ({self.startup_timeout}s timeout)..."
        )
        deadline = time.time() + self.startup_timeout
        attempt = 0
        while time.time() < deadline:
            attempt += 1
            # Check if backend process has crashed during startup
            if self._backend_proc and self._backend_proc.poll() is not None:
                rc = self._backend_proc.returncode
                stderr_tail = ""
                if hasattr(self, '_backend_err') and self._backend_err.exists():
                    stderr_tail = self._backend_err.read_text(
                        encoding="utf-8", errors="replace"
                    )[-2000:]
                logger.error(
                    f"Backend process died during startup (rc={rc}).\n"
                    f"Stderr tail: {stderr_tail}"
                )
                return False

            if self._check_health():
                logger.info(f"Eval system is ready! (attempt {attempt})")
                return True
            time.sleep(3)
        logger.error("Eval system health check timed out.")
        # Dump last few lines of backend stderr for diagnostics
        if hasattr(self, '_backend_err') and self._backend_err.exists():
            tail = self._backend_err.read_text(encoding="utf-8", errors="replace")[-1000:]
            logger.error(f"Backend stderr tail:\n{tail}")
        return False

    def stop(self) -> None:
        """Stop eval system processes."""
        for name, proc in [
            ("backend", self._backend_proc),
            ("frontend", self._frontend_proc),
        ]:
            if proc and proc.poll() is None:
                logger.info(f"Stopping {name} (PID={proc.pid})")
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
