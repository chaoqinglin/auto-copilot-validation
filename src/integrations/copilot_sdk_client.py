"""Copilot SDK client — 封装 GitHub Copilot SDK 进行 AI 错误分析。

使用 Copilot SDK Python 包进行编程式调用，
分析编译/测试错误的根因。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from ..models import AnalysisResult

logger = logging.getLogger(__name__)

# Prompt 模板
BUILD_ANALYSIS_PROMPT = """\
You are a C++/SYCL expert specializing in llama.cpp GPU backend development.
Analyze the following build error and identify the root cause.

## Recent Code Changes (commits)
{commit_messages}

## Code Diff (new changes)
{code_diff}

## Build Error Log
{error_log}

## Questions — answer in JSON format:
1. What is the root cause of this build error?
2. Which commit (hash) most likely introduced it?
3. Is there a known fix in upstream ggml-org/llama.cpp?
4. Suggest a minimal code fix.
5. Rate your confidence from 0.0 to 1.0.

Respond ONLY with a JSON object:
{{
    "root_cause": "...",
    "likely_culprit_commit": "hash or empty string",
    "suggested_fix": "code or description",
    "confidence": 0.0,
    "upstream_hint": "search terms for upstream PRs"
}}
"""

TEST_ANALYSIS_PROMPT = """\
You are a C++/SYCL expert specializing in llama.cpp PBS (GPU) inference backend.
Analyze the following test failure from LLM inference evaluation.

## Recent Code Changes (commits)
{commit_messages}

## Code Diff (new changes)
{code_diff}

## Test Error Log
{error_log}

## Error types to consider:
- **Crash**: Segmentation fault, SIGSEGV, exit code 139
- **Garbled output**: Low printable character ratio, encoding issues
- **Regression**: PPL (perplexity) deviation > 5% from baseline

## Questions — answer in JSON format:
1. What is the root cause of this test failure?
2. Which commit (hash) most likely introduced it?
3. Is this a known issue in upstream ggml-org/llama.cpp?
4. Suggest a minimal code fix.
5. Rate your confidence from 0.0 to 1.0.

Respond ONLY with a JSON object:
{{
    "root_cause": "...",
    "likely_culprit_commit": "hash or empty string",
    "suggested_fix": "code or description",
    "confidence": 0.0,
    "upstream_hint": "search terms for upstream PRs"
}}
"""


class CopilotAnalyzer:
    """Analyze errors using GitHub Copilot SDK."""

    def __init__(self, model: str = "gpt-4.1"):
        self.model = model

    def analyze(
        self,
        error_source: str,
        error_context: str,
        code_diff: str,
        commit_messages: str,
    ) -> AnalysisResult:
        """Run synchronous analysis (wraps async internally)."""
        return asyncio.run(self._analyze_async(
            error_source, error_context, code_diff, commit_messages
        ))

    async def _analyze_async(
        self,
        error_source: str,
        error_context: str,
        code_diff: str,
        commit_messages: str,
    ) -> AnalysisResult:
        """Call Copilot SDK for error analysis."""
        try:
            from copilot import CopilotClient
        except ImportError:
            logger.warning(
                "github-copilot-sdk not installed. "
                "Install with: pip install github-copilot-sdk"
            )
            return self._fallback_analysis(error_source, error_context)

        # 选择 prompt 模板
        template = (
            BUILD_ANALYSIS_PROMPT if error_source == "build"
            else TEST_ANALYSIS_PROMPT
        )

        prompt = template.format(
            commit_messages=commit_messages[:3000],
            code_diff=code_diff[:6000],
            error_log=error_context[:4000],
        )

        client = CopilotClient()
        try:
            await client.start()
            session = await client.create_session({"model": self.model})
            response = await session.send_and_wait({"prompt": prompt})

            if response and response.data and response.data.content:
                return self._parse_response(response.data.content)
            else:
                logger.warning("Empty response from Copilot SDK")
                return AnalysisResult()

        except Exception as e:
            logger.exception(f"Copilot SDK call failed: {e}")
            return self._fallback_analysis(error_source, error_context)

        finally:
            try:
                await client.stop()
            except Exception:
                pass

    def _parse_response(self, content: str) -> AnalysisResult:
        """Parse JSON response from Copilot."""
        # 尝试从 response 中提取 JSON
        json_match = re.search(r"\{[\s\S]*\}", content)
        if not json_match:
            logger.warning("No JSON found in Copilot response")
            return AnalysisResult(root_cause=content[:500])

        try:
            data = json.loads(json_match.group())
            return AnalysisResult(
                root_cause=data.get("root_cause", ""),
                likely_culprit_commit=data.get("likely_culprit_commit", ""),
                suggested_fix=data.get("suggested_fix", ""),
                confidence=float(data.get("confidence", 0.0)),
            )
        except (json.JSONDecodeError, ValueError) as e:
            logger.warning(f"Failed to parse Copilot JSON response: {e}")
            return AnalysisResult(root_cause=content[:500])

    @staticmethod
    def _fallback_analysis(
        error_source: str, error_context: str
    ) -> AnalysisResult:
        """Provide a basic analysis when Copilot SDK is unavailable."""
        return AnalysisResult(
            root_cause=(
                f"[FALLBACK] Copilot SDK unavailable. "
                f"Manual analysis required for {error_source} errors.\n"
                f"Error excerpt: {error_context[:300]}"
            ),
            confidence=0.0,
        )
