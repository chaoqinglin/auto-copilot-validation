"""Analysis report generator — 生成 Markdown 格式的分析报告。"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from ..models import AnalysisResult

logger = logging.getLogger(__name__)


class AnalysisReportGenerator:
    """Generate Markdown analysis reports."""

    def generate(
        self,
        analysis: AnalysisResult,
        error_source: str,
        context: dict[str, Any],
        output_path: str,
    ) -> None:
        """Generate and save an analysis report."""
        report = self._build_report(analysis, error_source, context)
        Path(output_path).write_text(report, encoding="utf-8")
        logger.info(f"Analysis report written: {output_path}")

    def _build_report(
        self,
        analysis: AnalysisResult,
        error_source: str,
        context: dict[str, Any],
    ) -> str:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        source_label = "Build" if error_source == "build" else "Test"

        sections = [
            f"# PBS Auto-CI — {source_label} Error Analysis Report",
            f"",
            f"> **Generated:** {now}  ",
            f"> **Error Source:** {error_source}  ",
            f"> **Confidence:** {analysis.confidence:.0%}",
            "",
            "---",
            "",
            "## 1. Root Cause Analysis",
            "",
            analysis.root_cause or "_No analysis available._",
            "",
            "## 2. Likely Culprit Commit",
            "",
            analysis.likely_culprit_commit or "_Could not determine._",
            "",
            "## 3. Suggested Fix",
            "",
            "```",
            analysis.suggested_fix or "No fix suggested.",
            "```",
            "",
        ]

        # Upstream PRs
        if analysis.upstream_related_prs:
            sections.extend([
                "## 4. Related Upstream PRs (ggml-org/llama.cpp)",
                "",
            ])
            for pr_url in analysis.upstream_related_prs:
                sections.append(f"- {pr_url}")
            sections.append("")
        else:
            sections.extend([
                "## 4. Related Upstream PRs",
                "",
                "_No related upstream PRs found._",
                "",
            ])

        # PR Status
        sections.extend([
            "## 5. PR Draft Status",
            "",
        ])
        if analysis.pr_created:
            sections.append(f"✅ PR draft created: {analysis.pr_url}")
        elif analysis.pr_draft_path:
            sections.append(f"📝 PR draft saved: {analysis.pr_draft_path}")
        else:
            sections.append("⏭️ No PR draft generated (confidence below threshold)")
        sections.append("")

        # Error Context Summary
        sections.extend([
            "## 6. Error Context",
            "",
            "### Recent Commits",
            "",
            "```",
            context.get("commit_messages", "N/A")[:1000],
            "```",
            "",
            "### Error Log (excerpt)",
            "",
            "```",
            context.get("error_log", "N/A")[:2000],
            "```",
            "",
        ])

        return "\n".join(sections)
