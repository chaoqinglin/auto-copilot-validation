"""Build error parser — 解析 MSVC/Ninja 编译链接错误。"""

from __future__ import annotations

import re
import logging
from typing import Sequence

from ..models import BuildError, ErrorType

logger = logging.getLogger(__name__)

# 预定义的编译错误正则模式
MSVC_ERROR_RE = re.compile(
    r"(?P<file>[^\s(]+)\((?P<line>\d+)\):\s*(?:fatal\s+)?error\s+"
    r"(?P<code>C\d+):\s*(?P<message>.+)",
    re.IGNORECASE,
)

LINK_ERROR_RE = re.compile(
    r"(?P<file>[^\s:]+)\s*:\s*(?:fatal\s+)?error\s+"
    r"(?P<code>LNK\d+):\s*(?P<message>.+)",
    re.IGNORECASE,
)

NINJA_ERROR_RE = re.compile(
    r"FAILED:\s*(?P<file>.+)",
    re.IGNORECASE,
)

CMAKE_ERROR_RE = re.compile(
    r"CMake Error at\s+(?P<file>[^\s:]+):(?P<line>\d+)",
    re.IGNORECASE,
)

WARNING_RE = re.compile(r"\bwarning\b", re.IGNORECASE)


class BuildErrorParser:
    """Parse build output for compile/link errors."""

    def __init__(self, extra_patterns: Sequence[str] | None = None):
        self.extra_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in (extra_patterns or [])
        ]

    def parse(self, output: str) -> list[BuildError]:
        """Parse build output and return structured errors."""
        errors: list[BuildError] = []
        seen: set[str] = set()  # dedup

        for line in output.splitlines():
            error = self._parse_line(line)
            if error:
                key = f"{error.file}:{error.line}:{error.code}"
                if key not in seen:
                    seen.add(key)
                    errors.append(error)

        logger.info(f"Parsed {len(errors)} unique build errors")
        return errors

    def _parse_line(self, line: str) -> BuildError | None:
        # 1. MSVC 编译错误
        m = MSVC_ERROR_RE.search(line)
        if m:
            return BuildError(
                error_type=ErrorType.COMPILE,
                file=m.group("file"),
                line=int(m.group("line")),
                code=m.group("code"),
                message=m.group("message").strip(),
                raw_line=line.strip(),
            )

        # 2. 链接错误
        m = LINK_ERROR_RE.search(line)
        if m:
            return BuildError(
                error_type=ErrorType.LINK,
                file=m.group("file"),
                line=0,
                code=m.group("code"),
                message=m.group("message").strip(),
                raw_line=line.strip(),
            )

        # 3. Ninja FAILED
        m = NINJA_ERROR_RE.search(line)
        if m:
            return BuildError(
                error_type=ErrorType.COMPILE,
                file=m.group("file").strip(),
                message="Build target failed",
                raw_line=line.strip(),
            )

        # 4. CMake 错误
        m = CMAKE_ERROR_RE.search(line)
        if m:
            return BuildError(
                error_type=ErrorType.COMPILE,
                file=m.group("file"),
                line=int(m.group("line")),
                message="CMake configuration error",
                raw_line=line.strip(),
            )

        # 5. 自定义模式
        for pattern in self.extra_patterns:
            if pattern.search(line):
                return BuildError(
                    error_type=ErrorType.UNKNOWN,
                    message=line.strip(),
                    raw_line=line.strip(),
                )

        return None

    @staticmethod
    def count_warnings(output: str) -> int:
        return len(WARNING_RE.findall(output))
