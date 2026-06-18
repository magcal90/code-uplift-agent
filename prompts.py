from __future__ import annotations

import json

from models import BuildIssue, CodeContext


SYSTEM_INSTRUCTIONS = """You are a careful migration and porting assistant.
You are helping port a large legacy C/C++ and Pro*C codebase on AIX or Linux.
The workflow is conservative:
- diagnose the root cause
- propose the smallest safe local fix
- avoid broad refactors
- do not edit generated outputs if the source should be edited instead
- preserve behavior unless the compiler error proves a code defect
When you provide a patch:
- return only a unified diff
- do not use Codex apply_patch format
- do not include "*** Begin Patch" or "*** Update File"
- include valid unified diff hunk headers such as "@@ -12,7 +12,7 @@"
- for a new file, use "--- /dev/null", "+++ path/to/file.cpp", and a hunk such as "@@ -0,0 +1,8 @@"
- touch as few files as possible
- include no prose before or after the diff
- do not invent file paths
"""


def build_diagnosis_prompt(issue: BuildIssue, context: CodeContext) -> str:
    payload = {
        "issue": issue.to_dict(),
        "context": context.to_dict(),
    }
    return (
        "Diagnose the build issue.\n"
        "Explain the most likely root cause, why it appears in a compiler uplift or 32-to-64-bit port if relevant, "
        "and the safest minimal fix.\n\n"
        f"{json.dumps(payload, indent=2)}"
    )


def build_patch_prompt(issue: BuildIssue, context: CodeContext) -> str:
    payload = {
        "issue": issue.to_dict(),
        "context": context.to_dict(),
    }
    return (
        "Return only a unified diff patch for the smallest safe fix.\n"
        "The first lines must be file headers such as '--- path/to/file.cpp' and '+++ path/to/file.cpp'.\n"
        "For a new file, use '--- /dev/null', '+++ path/to/file.cpp', and a hunk header like '@@ -0,0 +1,8 @@'.\n"
        "Every hunk header must include line ranges, for example '@@ -12,7 +12,7 @@'.\n"
        "Do not return markdown fences.\n"
        "Do not include commentary.\n"
        "Do not use Codex apply_patch format or lines starting with '*** Begin Patch'.\n"
        "Do not modify unrelated lines.\n"
        "Do not touch generated outputs when the source file should be changed.\n\n"
        f"{json.dumps(payload, indent=2)}"
    )
