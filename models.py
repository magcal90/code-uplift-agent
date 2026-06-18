from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any, Dict, List, Optional


@dataclass
class BuildIssue:
    issue_type: str
    file_path: Optional[str]
    line: Optional[int]
    column: Optional[int]
    message: str
    raw_line: str
    compile_command: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CodeContext:
    file_path: str
    start_line: int
    end_line: int
    content: str
    related_declarations: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PatchDecision:
    accepted: bool
    reason: str
    touched_files: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ToolResult:
    tool_name: str
    ok: bool
    exit_code: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    message: str = ""
    artifacts: Dict[str, Any] = field(default_factory=dict)
    data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class IterationRecord:
    iteration: int
    status: str
    issue: Optional[Dict[str, Any]]
    patch_decision: Optional[Dict[str, Any]]
    tools: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
