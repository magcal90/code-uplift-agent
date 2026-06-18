from __future__ import annotations
import posixpath
import re
from pathlib import PurePosixPath
from typing import List

from models import PatchDecision


DIFF_FILE_RE = re.compile(r'^\+\+\+\s+(?:b/)?(?P<path>\S+)$')
HUNK_HEADER_RE = re.compile(r'^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@(?: .*)?$')


def extract_touched_files(unified_diff: str) -> List[str]:
    touched: List[str] = []
    for line in unified_diff.splitlines():
        m = DIFF_FILE_RE.match(line)
        if m:
            path = m.group("path")
            if path != "/dev/null":
                touched.append(path)
    return touched


def _is_blocked_extension(path: str, blocked_extensions: list[str]) -> bool:
    p = PurePosixPath(path)
    return p.suffix in set(blocked_extensions)


def _looks_generated(path: str, keywords: list[str]) -> bool:
    lowered = path.lower()
    return any(k.lower() in lowered for k in keywords)


def _has_allowed_extension(path: str, allowed_extensions: list[str]) -> bool:
    p = PurePosixPath(path)
    return p.name == "Makefile" or p.suffix in set(allowed_extensions)


def validate_patch(cfg: dict, unified_diff: str) -> PatchDecision:
    policy = cfg["policy"]
    repo_root = cfg.get("remote", {}).get("repo_root", "").rstrip("/")
    touched = [
        normalize_patch_path(path, repo_root) if repo_root else path
        for path in extract_touched_files(unified_diff)
    ]

    if not unified_diff.strip():
        return PatchDecision(False, "Patch is empty", [])

    if unified_diff.lstrip().startswith("*** Begin Patch"):
        return PatchDecision(False, "Patch uses Codex apply_patch format, not unified diff", [])

    if len(unified_diff.encode("utf-8")) > int(policy.get("max_patch_bytes", 120000)):
        return PatchDecision(False, "Patch is too large", touched)

    if not touched:
        return PatchDecision(False, "Patch contains no touched files", [])

    if len(touched) > policy.get("max_files_per_patch", 3):
        return PatchDecision(False, f"Patch touches too many files: {len(touched)}", touched)

    if "diff --git " not in unified_diff and not unified_diff.startswith("--- "):
        return PatchDecision(False, "Patch is not a recognizable unified diff", touched)

    for line in unified_diff.splitlines():
        if line.startswith("@@") and not HUNK_HEADER_RE.match(line):
            return PatchDecision(False, f"Patch has malformed hunk header: {line}", touched)

    for line in unified_diff.splitlines():
        if line.startswith("rename ") or line.startswith("deleted file mode"):
            return PatchDecision(False, "Patch changes file metadata", touched)
        if line.startswith("Binary files "):
            return PatchDecision(False, "Patch contains binary diff content", touched)

    for path in touched:
        if path.startswith("../") or path.startswith("/"):
            return PatchDecision(False, f"Patch touches path outside repo: {path}", touched)
        if _is_blocked_extension(path, policy.get("blocked_extensions", [])):
            return PatchDecision(False, f"Blocked file extension in patch: {path}", touched)
        if policy.get("block_generated_proc_output", True) and _looks_generated(
            path, policy.get("generated_path_keywords", [])
        ):
            return PatchDecision(False, f"Generated path touched by patch: {path}", touched)
        if not _has_allowed_extension(path, policy.get("allowed_source_extensions", [])):
            return PatchDecision(False, f"Path not in allowed source extensions: {path}", touched)

    return PatchDecision(True, "Patch accepted by guard", touched)

def normalize_patch_path(path: str, repo_root: str) -> str:
    path = path.strip()
    if path.startswith(repo_root + "/"):
        return posixpath.relpath(path, repo_root)
    return path
