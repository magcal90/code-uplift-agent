from __future__ import annotations

import re
from typing import Optional

from models import BuildIssue


GCC_CLANG_RE = re.compile(
    r'^(?P<file>[^:\n]+):(?P<line>\d+):(?P<col>\d+):\s+'
    r'(?P<type>warning|error|fatal error):\s+(?P<msg>.+)$'
)

XLC_RE = re.compile(
    r'^(?P<file>".+?"|[^,]+),\s+line\s+(?P<line>\d+)(?:\.(?P<col>\d+))?:\s+'
    r'(?P<code>\d{4}-\d{3})\s+\((?P<sev>[IWEUSL])\)\s+(?P<msg>.+)$'
)

LINK_RE = re.compile(
    r'(?i)(undefined symbol|unresolved|ld:.*not found|cannot find -l|duplicate symbol)'
)

COMPILE_CMD_RE = re.compile(r'(^|\s)(xlc|xlC|ibm-clang|ibm-clang\+\+|gcc|g\+\+)\s')


def _normalize_path(path: str) -> str:
    return path.strip().strip('"')


def extract_compile_command(log_text: str) -> Optional[str]:
    for line in log_text.splitlines():
        if COMPILE_CMD_RE.search(line):
            return line.strip()
    return None


def parse_first_actionable_issue(log_text: str) -> Optional[BuildIssue]:
    compile_cmd = extract_compile_command(log_text)

    for line in log_text.splitlines():
        text = line.strip()
        m = GCC_CLANG_RE.match(text)
        if m:
            return BuildIssue(
                issue_type=m.group("type"),
                file_path=_normalize_path(m.group("file")),
                line=int(m.group("line")),
                column=int(m.group("col")),
                message=m.group("msg").strip(),
                raw_line=line.rstrip(),
                compile_command=compile_cmd,
            )

        m = XLC_RE.match(text)
        if m:
            sev = m.group("sev")
            issue_type = "warning" if sev == "W" else "error"
            return BuildIssue(
                issue_type=issue_type,
                file_path=_normalize_path(m.group("file")),
                line=int(m.group("line")),
                column=int(m.group("col")) if m.group("col") else None,
                message=f'{m.group("code")} ({sev}) {m.group("msg").strip()}',
                raw_line=line.rstrip(),
                compile_command=compile_cmd,
            )

        if LINK_RE.search(text):
            return BuildIssue(
                issue_type="link-error",
                file_path=None,
                line=None,
                column=None,
                message=text,
                raw_line=line.rstrip(),
                compile_command=compile_cmd,
            )

    return None
