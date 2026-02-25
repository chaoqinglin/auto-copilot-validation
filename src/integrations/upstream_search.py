"""Upstream PR search — 搜索 ggml-org/llama.cpp 上的相关 PR/patch。

通过 GitHub API 或 gh CLI 搜索上游仓库中与错误相关的 PR，
作为修复参考。
"""

from __future__ import annotations

import json
import logging
import subprocess
from typing import Any

logger = logging.getLogger(__name__)


class UpstreamPRSearcher:
    """Search upstream ggml-org/llama.cpp for related PRs."""

    def __init__(self, repo: str = "ggml-org/llama.cpp"):
        self.repo = repo

    def search(
        self,
        error_keywords: str,
        files_changed: list[str] | None = None,
        max_results: int = 5,
    ) -> list[str]:
        """Search for related PRs using keywords and file paths.

        Returns list of PR URLs.
        """
        queries = self._build_search_queries(error_keywords, files_changed)
        all_prs: list[str] = []
        seen: set[str] = set()

        for query in queries:
            try:
                prs = self._search_gh_cli(query, max_results)
                for pr in prs:
                    if pr not in seen:
                        seen.add(pr)
                        all_prs.append(pr)
            except Exception as e:
                logger.warning(f"PR search failed for query '{query}': {e}")

        logger.info(f"Found {len(all_prs)} related upstream PRs")
        return all_prs[:max_results]

    def _build_search_queries(
        self,
        error_keywords: str,
        files_changed: list[str] | None,
    ) -> list[str]:
        """Build search queries from error keywords and changed files."""
        queries: list[str] = []

        # 从错误关键字中提取搜索词
        if error_keywords:
            # 取前 100 个字符作为搜索关键字
            keyword = error_keywords[:100].strip()
            # 提取有意义的函数名或错误代码
            import re
            # 提取 C++ 风格的标识符
            identifiers = re.findall(r"\b[a-z_][a-z0-9_]+\b", keyword, re.IGNORECASE)
            # 过滤掉太短或太通用的词
            meaningful = [
                w for w in identifiers
                if len(w) > 4 and w not in {
                    "error", "warning", "failed", "cannot", "could",
                    "should", "would", "about", "there", "their",
                }
            ]
            if meaningful:
                queries.append(" ".join(meaningful[:5]))

        # 从改动的文件名中提取
        if files_changed:
            # 只关注 ggml 和 llama 相关文件
            relevant = [
                f for f in files_changed
                if any(k in f.lower() for k in [
                    "ggml", "llama", "sycl", "backend", "tensor",
                ])
            ]
            if relevant:
                # 用文件名作为搜索关键字
                file_names = [f.split("/")[-1].split(".")[0] for f in relevant[:3]]
                queries.append(" ".join(file_names))

        return queries or ["PBS SYCL backend"]

    def _search_gh_cli(self, query: str, limit: int = 5) -> list[str]:
        """Search PRs using GitHub CLI."""
        cmd = [
            "gh", "search", "prs",
            "--repo", self.repo,
            "--limit", str(limit),
            "--json", "url,title,state",
            "--",
            query,
        ]

        logger.info(f"Searching: gh search prs --repo {self.repo} -- {query}")

        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            encoding="utf-8",
        )

        if result.returncode != 0:
            logger.warning(f"gh search failed: {result.stderr}")
            return []

        try:
            prs = json.loads(result.stdout)
            return [pr["url"] for pr in prs if "url" in pr]
        except (json.JSONDecodeError, KeyError):
            return []
