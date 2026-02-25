"""Stage 6: Error Analysis — 使用 Copilot SDK 分析编译/测试错误。

收集错误上下文（日志 + git diff + 源码片段），
调用 GitHub Copilot SDK 进行 AI 分析，
搜索上游 ggml-org/llama.cpp 的相关 PR，
必要时生成 PR 草稿。
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from ..models import AnalysisResult, StageResult, StageStatus
from ..integrations.copilot_sdk_client import CopilotAnalyzer
from ..integrations.upstream_search import UpstreamPRSearcher
from ..integrations.github_pr import PRDraftGenerator
from ..utils.report_generator import AnalysisReportGenerator

logger = logging.getLogger(__name__)


class StageErrorAnalysis:
    """Stage 6: AI-powered error analysis and PR generation."""

    STAGE_NAME = "error_analysis"

    def __init__(
        self,
        config: dict[str, Any],
        run_dir: Path,
        error_source: str,           # "build" or "test"
        error_data: dict[str, Any],   # BuildData or TestData as dict
        code_sync_data: dict[str, Any],  # CodeSyncData as dict
    ):
        self.config = config
        self.run_dir = run_dir
        self.error_source = error_source
        self.error_data = error_data
        self.code_sync_data = code_sync_data

        copilot_cfg = config.get("copilot", {})
        self.model = copilot_cfg.get("model", "gpt-4.1")
        self.confidence_threshold = copilot_cfg.get(
            "analysis_confidence_threshold", 0.7
        )

        github_cfg = config.get("github", {})
        self.upstream_repo = github_cfg.get("upstream_repo", "ggml-org/llama.cpp")
        self.fork_repo = github_cfg.get("fork_repo", "intel-analytics/pluribus")
        self.pr_draft = github_cfg.get("pr_draft", True)

    def execute(self) -> StageResult:
        start = time.time()
        try:
            analysis = self._analyze()
            status = StageStatus.SUCCESS
            errors: list[str] = []
        except Exception as e:
            logger.exception(f"Error analysis failed: {e}")
            analysis = AnalysisResult()
            status = StageStatus.FAILED
            errors = [str(e)]

        return StageResult(
            stage=f"{self.STAGE_NAME}_{self.error_source}",
            status=status,
            data=analysis.model_dump(),
            errors=errors,
            duration_seconds=time.time() - start,
        )

    def _analyze(self) -> AnalysisResult:
        # 1. 准备分析上下文
        context = self._build_context()

        # 2. 调用 Copilot SDK 分析
        logger.info(f"Calling Copilot SDK for {self.error_source} error analysis...")
        analyzer = CopilotAnalyzer(model=self.model)
        analysis = analyzer.analyze(
            error_source=self.error_source,
            error_context=context["error_log"],
            code_diff=context["code_diff"],
            commit_messages=context["commit_messages"],
        )

        # 3. 搜索上游相关 PR
        logger.info(f"Searching upstream {self.upstream_repo} for related PRs...")
        searcher = UpstreamPRSearcher(self.upstream_repo)
        related_prs = searcher.search(
            error_keywords=analysis.root_cause,
            files_changed=context.get("files_changed", []),
        )
        analysis.upstream_related_prs = related_prs

        # 4. 生成分析报告
        report_path = str(self.run_dir / "error_analysis.md")
        reporter = AnalysisReportGenerator()
        reporter.generate(
            analysis=analysis,
            error_source=self.error_source,
            context=context,
            output_path=report_path,
        )
        analysis.analysis_report_path = report_path
        logger.info(f"Analysis report saved: {report_path}")

        # 5. 如果高置信度是新代码问题，生成 PR 草稿
        if (
            analysis.confidence >= self.confidence_threshold
            and analysis.likely_culprit_commit
        ):
            logger.info(
                f"High confidence ({analysis.confidence:.0%}) issue detected. "
                f"Generating PR draft..."
            )
            pr_gen = PRDraftGenerator(
                repo=self.fork_repo,
                draft=self.pr_draft,
            )
            pr_result = pr_gen.create_draft(
                analysis=analysis,
                error_source=self.error_source,
                run_dir=self.run_dir,
            )
            analysis.pr_draft_path = pr_result.get("draft_path", "")
            analysis.pr_created = pr_result.get("created", False)
            analysis.pr_url = pr_result.get("url", "")

        return analysis

    def _build_context(self) -> dict[str, Any]:
        """Build the analysis context from error data and code sync data."""
        context: dict[str, Any] = {
            "error_source": self.error_source,
            "commit_messages": "",
            "code_diff": "",
            "files_changed": [],
            "error_log": "",
        }

        # 从 code_sync_data 提取
        commits = self.code_sync_data.get("new_commits", [])
        if commits:
            context["commit_messages"] = "\n".join(
                f"- {c.get('short_hash', '')}: {c.get('message', '')}"
                for c in commits
            )
            context["files_changed"] = [
                f for c in commits for f in c.get("files_changed", [])
            ]
        context["code_diff"] = self.code_sync_data.get("diff_summary", "")

        # 从 error_data 提取错误日志
        if self.error_source == "build":
            # 读取 build.log 最后 500 行
            log_path = self.error_data.get("build_log_path", "")
            if log_path and Path(log_path).exists():
                lines = Path(log_path).read_text(encoding="utf-8").splitlines()
                context["error_log"] = "\n".join(lines[-500:])
            # 结构化错误
            errors = self.error_data.get("errors", [])
            if errors:
                error_summary = "\n".join(
                    f"[{e.get('error_type', '')}] {e.get('file', '')}:{e.get('line', '')}: "
                    f"{e.get('code', '')} — {e.get('message', '')}"
                    for e in errors[:30]
                )
                context["error_log"] += f"\n\n=== Parsed Errors ===\n{error_summary}"

        elif self.error_source == "test":
            test_errors = self.error_data.get("test_errors", [])
            error_parts = []
            for te in test_errors[:20]:
                part = (
                    f"[{te.get('error_type', '')}] Model: {te.get('model', '')}, "
                    f"Test: {te.get('test_name', '')}\n"
                    f"  Log: {te.get('log_excerpt', '')[:300]}"
                )
                error_parts.append(part)
            context["error_log"] = "\n\n".join(error_parts)

        # 截断过长的 diff（防止超出上下文窗口）
        max_diff_len = 8000
        if len(context["code_diff"]) > max_diff_len:
            context["code_diff"] = (
                context["code_diff"][:max_diff_len]
                + f"\n\n... (truncated, total {len(context['code_diff'])} chars)"
            )

        return context
