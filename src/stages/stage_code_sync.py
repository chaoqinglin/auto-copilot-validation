"""Stage 1: Code Sync — git pull 检测新代码。

执行 git pull 并比较 pull 前后的 HEAD commit hash,
收集新 commit 的信息和 diff 摘要。
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any

from ..models import CodeSyncData, CommitInfo, StageResult, StageStatus
from ..utils.git_utils import GitHelper

logger = logging.getLogger(__name__)


class StageCodeSync:
    """Stage 1: Detect new code by running git pull."""

    STAGE_NAME = "code_sync"

    def __init__(self, config: dict[str, Any]):
        # Project root = auto-copilot/ directory (two levels up from this file)
        self._project_root = Path(__file__).resolve().parent.parent.parent

        repo_cfg = config.get("repository", {})
        self.repo_path = str(self._resolve(
            repo_cfg.get("path", "../pluribus-pbs")
        ))
        self.branch = repo_cfg.get("branch", "pbs-upstream-cff777f")
        self.remote = repo_cfg.get("remote", "origin")
        self.max_retries = config.get("code_sync", {}).get("max_retries", 3)
        self.retry_delay = config.get("code_sync", {}).get("retry_delay", 60)

    def _resolve(self, p: str) -> Path:
        """Resolve a path — relative paths are based on project root (auto-copilot/)."""
        path = Path(p)
        if path.is_absolute():
            return path
        return (self._project_root / path).resolve()

    def execute(self) -> StageResult:
        start = time.time()
        try:
            git = GitHelper(self.repo_path)
            data = self._sync_with_retries(git)
            status = StageStatus.SUCCESS
            errors: list[str] = []

            if data.has_new_code:
                logger.info(
                    f"New code detected: {data.old_head[:8]} → {data.new_head[:8]} "
                    f"({len(data.new_commits)} commits)"
                )
            else:
                logger.info("No new code. Repository is up to date.")

        except Exception as e:
            logger.exception(f"Code sync failed: {e}")
            data = CodeSyncData()
            status = StageStatus.FAILED
            errors = [str(e)]

        return StageResult(
            stage=self.STAGE_NAME,
            status=status,
            data=data.model_dump(),
            errors=errors,
            duration_seconds=time.time() - start,
        )

    def _sync_with_retries(self, git: GitHelper) -> CodeSyncData:
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                return self._do_sync(git)
            except Exception as e:
                last_error = e
                logger.warning(
                    f"Code sync attempt {attempt}/{self.max_retries} failed: {e}"
                )
                if attempt < self.max_retries:
                    time.sleep(self.retry_delay)

        raise RuntimeError(
            f"Code sync failed after {self.max_retries} attempts"
        ) from last_error

    def _do_sync(self, git: GitHelper) -> CodeSyncData:
        # 1. 记录当前 HEAD
        old_head = git.get_head_hash()

        # 2. 切换到目标分支并 pull
        git.checkout(self.branch)
        git.pull(self.remote, self.branch)

        # 3. 比较 HEAD
        new_head = git.get_head_hash()
        has_new_code = old_head != new_head

        data = CodeSyncData(
            has_new_code=has_new_code,
            old_head=old_head,
            new_head=new_head,
        )

        if has_new_code:
            # 4. 收集新 commit 信息
            data.new_commits = git.get_commits_between(old_head, new_head)
            # 5. 获取 diff 摘要
            data.diff_summary = git.get_diff_summary(old_head, new_head)
            data.diff_stat = git.get_diff_stat(old_head, new_head)

        return data
