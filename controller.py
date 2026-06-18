from __future__ import annotations
from multiprocessing import context
import posixpath
import argparse
import sys
import time
from pathlib import Path

from ai_client import AIClient
from config import load_config
from log_parser import parse_first_actionable_issue
from models import CodeContext, IterationRecord
from patch_guard import validate_patch
from prompts import build_diagnosis_prompt, build_patch_prompt
from remote_tools import (
    remote_apply_patch,
    remote_build,
    remote_prepare_workspace,
    remote_read_context,
    remote_rebuild,
    remote_smoke_test,
    remote_sync_scripts,
)
from ssh_exec import SSHExecutor
from state_store import StateStore


def maybe_confirm(prompt_text: str, default: bool = True, timeout_seconds: int | float | None = 3) -> bool:
    default_label = "Y/n" if default else "y/N"
    default_text = "y" if default else "n"

    if timeout_seconds is None or timeout_seconds < 0:
        reply = input(f"{prompt_text} [{default_label}]: ").strip().lower()
        return default if not reply else reply in {"y", "yes"}

    deadline = time.monotonic() + float(timeout_seconds)
    prompt = f"{prompt_text} [{default_label}] auto-{default_text} in {int(timeout_seconds)}s: "
    print(prompt, end="", flush=True)

    if sys.platform == "win32":
        return _timed_confirm_windows(default, deadline)
    return _timed_confirm_posix(default, deadline)


def _parse_confirm_reply(reply: str, default: bool) -> bool:
    reply = reply.strip().lower()
    if not reply:
        return default
    return reply in {"y", "yes"}


def _timed_confirm_windows(default: bool, deadline: float) -> bool:
    import msvcrt

    chars: list[str] = []
    while time.monotonic() < deadline:
        if msvcrt.kbhit():
            ch = msvcrt.getwch()
            if ch in {"\r", "\n"}:
                print()
                return _parse_confirm_reply("".join(chars), default)
            if ch == "\b":
                if chars:
                    chars.pop()
                    print("\b \b", end="", flush=True)
                continue
            chars.append(ch)
            print(ch, end="", flush=True)
            if "".join(chars).strip().lower() in {"y", "yes", "n", "no"}:
                print()
                return _parse_confirm_reply("".join(chars), default)
        time.sleep(0.05)

    print()
    return default


def _timed_confirm_posix(default: bool, deadline: float) -> bool:
    import select

    chars: list[str] = []
    while time.monotonic() < deadline:
        remaining = max(0.0, deadline - time.monotonic())
        readable, _, _ = select.select([sys.stdin], [], [], min(0.05, remaining))
        if not readable:
            continue
        ch = sys.stdin.read(1)
        if ch in {"\n", "\r", ""}:
            print()
            return _parse_confirm_reply("".join(chars), default)
        chars.append(ch)
        print(ch, end="", flush=True)
        if "".join(chars).strip().lower() in {"y", "yes", "n", "no"}:
            print()
            return _parse_confirm_reply("".join(chars), default)

    print()
    return default


def resolve_remote_source_path(cfg: dict, path: str | None) -> str | None:
    if not path:
        return path
    normalized = path.strip().strip('"').strip("'")
    if normalized.startswith("/"):
        return normalized
    return posixpath.normpath(
        posixpath.join(cfg["remote"]["repo_root"], normalized)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Code Uplift Agent")
    parser.add_argument("--config", required=True, help="Path to JSON config file")
    parser.add_argument("--max-iterations", type=int, default=None)
    args = parser.parse_args()

    cfg = load_config(args.config)
    max_iterations = args.max_iterations or cfg["policy"].get("max_iterations", 5)

    state = StateStore(cfg["state"].get("path", "controller_state.jsonl"))
    ai = AIClient(cfg)

    with SSHExecutor(cfg) as ssh:
        prep = remote_prepare_workspace(ssh, cfg)
        if not prep.ok:
            print(prep.message)
            print(prep.stderr)
            return 10

        local_scripts_dir = Path(__file__).resolve().parent / "remote_scripts"
        sync_result = remote_sync_scripts(ssh, cfg, local_scripts_dir)
        if not sync_result.ok:
            print(sync_result.message)
            print(sync_result.stderr)
            return 12

        for iteration in range(1, max_iterations + 1):
            print(f"\n=== Iteration {iteration} ===")
            build_result = remote_build(ssh, cfg)
            tools = {"remote_build": build_result.to_dict()}

            if build_result.ok:
                smoke_result = remote_smoke_test(ssh, cfg)
                tools["remote_smoke_test"] = smoke_result.to_dict()
                state.append(
                    IterationRecord(
                        iteration=iteration,
                        status="build-green",
                        issue=None,
                        patch_decision=None,
                        tools=tools,
                        notes=smoke_result.message,
                    )
                )
                print("Build succeeded.")
                print("Smoke:", "PASS" if smoke_result.ok else "FAIL")
                return 0 if smoke_result.ok else 2

            build_log = build_result.data.get("log_text", "")
            issue = parse_first_actionable_issue(build_log)
            if issue is None:
                state.append(
                    IterationRecord(
                        iteration=iteration,
                        status="unparsed-build-failure",
                        issue=None,
                        patch_decision=None,
                        tools=tools,
                        notes=build_log[-5000:],
                    )
                )
                print("Build failed but no actionable issue was parsed.")
                return 3

            print(f"Parsed issue: {issue.issue_type}: {issue.message}")
            if not issue.file_path or not issue.line:
                state.append(
                    IterationRecord(
                        iteration=iteration,
                        status="manual-triage-required",
                        issue=issue.to_dict(),
                        patch_decision=None,
                        tools=tools,
                        notes="Issue has no file/line context.",
                    )
                )
                print("Issue has no file/line context; manual triage required.")
                return 4

            resolved_file_path = resolve_remote_source_path(cfg, issue.file_path)
            repo_root = cfg["remote"]["repo_root"]
            relative_file_path = posixpath.relpath(resolved_file_path, repo_root)

            print(f"Context file: raw={issue.file_path} resolved={resolved_file_path} relative={relative_file_path}")

            context_result = remote_read_context(
                ssh=ssh,
                cfg=cfg,
                file_path=resolved_file_path,
                center_line=issue.line,
                before=cfg["policy"].get("context_before", 35),
                after=cfg["policy"].get("context_after", 35),
            )
            tools["remote_read_context"] = context_result.to_dict()
            if not context_result.ok:
                state.append(
                    IterationRecord(
                        iteration=iteration,
                        status="context-read-failed",
                        issue=issue.to_dict(),
                        patch_decision=None,
                        tools=tools,
                        notes=context_result.stderr[-5000:],
                    )
                )
                print("Failed to read remote context.")
                return 11

            context = CodeContext(**context_result.data["context"])
            context.file_path = relative_file_path
            diagnosis = ai.diagnose(build_diagnosis_prompt(issue, context))
            print("\nDiagnosis:\n")
            print(diagnosis[:4000])

            patch_text = ai.propose_patch(build_patch_prompt(issue, context))
            decision = validate_patch(cfg, patch_text)
            if not decision.accepted and (
                "no touched files" in decision.reason
                or "apply_patch format" in decision.reason
                or "not a recognizable unified diff" in decision.reason
                or "malformed hunk header" in decision.reason
            ):
                retry_prompt = (
                    build_patch_prompt(issue, context)
                    + "\n\nYour previous response was rejected because it was not a unified diff. "
                    "Return only a standard unified diff with --- and +++ file headers and valid @@ -old,count +new,count @@ hunk headers. "
                    "If creating a new file, use --- /dev/null and a hunk starting at -0,0. "
                    "Do not use *** Begin Patch format."
                )
                patch_text = ai.propose_patch(retry_prompt)
                decision = validate_patch(cfg, patch_text)
            print(f"\nPatch guard: {'ACCEPT' if decision.accepted else 'REJECT'} - {decision.reason}")

            if not decision.accepted:
                state.append(
                    IterationRecord(
                        iteration=iteration,
                        status="patch-rejected",
                        issue=issue.to_dict(),
                        patch_decision=decision.to_dict(),
                        tools=tools,
                        notes=patch_text[:4000],
                    )
                )
                return 5

            if not cfg["policy"].get("allow_apply_without_prompt", False):
                print("\nProposed patch:\n")
                print(patch_text[:8000])
                if not maybe_confirm(
                    "Apply this patch remotely?",
                    default=bool(cfg["policy"].get("apply_prompt_default", True)),
                    timeout_seconds=cfg["policy"].get("apply_prompt_timeout_seconds", 3),
                ):
                    state.append(
                        IterationRecord(
                            iteration=iteration,
                            status="patch-declined-by-operator",
                            issue=issue.to_dict(),
                            patch_decision=decision.to_dict(),
                            tools=tools,
                            notes="Patch rejected by operator.",
                        )
                    )
                    return 6

            apply_result = remote_apply_patch(ssh, cfg, patch_text)

            if apply_result is None:
                state.append(
                    IterationRecord(
                        iteration=iteration,
                        status="patch-apply-crashed",
                        issue=issue.to_dict(),
                        patch_decision=decision.to_dict(),
                        tools=tools,
                        notes="remote_apply_patch returned None",
                    )
                )
                print("remote_apply_patch returned None.")
                return 13

            tools["remote_apply_patch"] = apply_result.to_dict()
            if not apply_result.ok:
                state.append(
                    IterationRecord(
                        iteration=iteration,
                        status="patch-apply-failed",
                        issue=issue.to_dict(),
                        patch_decision=decision.to_dict(),
                        tools=tools,
                        notes=(apply_result.stdout + "\n" + apply_result.stderr)[-5000:],
                    )
                )
                print("Patch apply failed.")
                print(apply_result.stderr or apply_result.stdout)
                return 7

            rebuild_result = remote_rebuild(ssh, cfg)
            tools["remote_rebuild"] = rebuild_result.to_dict()
            state.append(
                IterationRecord(
                    iteration=iteration,
                    status="rebuild-pass" if rebuild_result.ok else "rebuild-fail",
                    issue=issue.to_dict(),
                    patch_decision=decision.to_dict(),
                    tools=tools,
                    notes=rebuild_result.data.get("log_text", "")[-5000:],
                )
            )

            print("Rebuild:", "PASS" if rebuild_result.ok else "FAIL")
            if rebuild_result.ok:
                continue

        print("Reached max iterations without clean build.")
        return 8


if __name__ == "__main__":
    sys.exit(main())
