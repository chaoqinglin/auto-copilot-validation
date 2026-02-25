"""Git utility functions — 封装 git 操作。"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from ..models import CommitInfo

logger = logging.getLogger(__name__)


class GitHelper:
    """Helper for git operations on a local repository."""

    def __init__(self, repo_path: str):
        self.repo_path = Path(repo_path).resolve()
        if not (self.repo_path / ".git").exists():
            raise ValueError(f"Not a git repository: {self.repo_path}")

    def _run(self, *args: str) -> str:
        cmd = ["git", "-C", str(self.repo_path), *args]
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"git command failed: {' '.join(args)}\n{result.stderr}"
            )
        return result.stdout.strip()

    def get_head_hash(self) -> str:
        return self._run("rev-parse", "HEAD")

    def checkout(self, branch: str) -> None:
        self._run("checkout", branch)

    def pull(self, remote: str = "origin", branch: str = "") -> str:
        args = ["pull", remote]
        if branch:
            args.append(branch)
        return self._run(*args)

    def get_commits_between(
        self, old_hash: str, new_hash: str
    ) -> list[CommitInfo]:
        """Get commits between two hashes."""
        log_output = self._run(
            "log",
            f"{old_hash}..{new_hash}",
            "--pretty=format:%H|%h|%an|%ai|%s",
        )
        commits = []
        for line in log_output.splitlines():
            if not line.strip():
                continue
            parts = line.split("|", 4)
            if len(parts) < 5:
                continue
            # Get files changed in this commit
            files = self._run(
                "diff-tree", "--no-commit-id", "--name-only", "-r", parts[0]
            ).splitlines()
            commits.append(CommitInfo(
                hash=parts[0],
                short_hash=parts[1],
                author=parts[2],
                date=parts[3],
                message=parts[4],
                files_changed=files,
            ))
        return commits

    def get_diff_summary(self, old_hash: str, new_hash: str) -> str:
        """Get unified diff between two commits (only .cpp/.h/.hpp/.c files)."""
        try:
            return self._run(
                "diff",
                old_hash,
                new_hash,
                "--",
                "*.cpp", "*.h", "*.hpp", "*.c",
                "*.cuh", "*.cu",
                "CMakeLists.txt",
            )
        except RuntimeError:
            # If no matching files, return empty
            return ""

    def get_diff_stat(self, old_hash: str, new_hash: str) -> str:
        """Get diff --stat summary."""
        return self._run("diff", "--stat", old_hash, new_hash)

    def get_recent_commits(self, count: int = 10) -> list[CommitInfo]:
        """Get the most recent N commits."""
        head = self.get_head_hash()
        ancestor = self._run("rev-parse", f"HEAD~{count}")
        return self.get_commits_between(ancestor, head)
