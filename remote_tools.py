from __future__ import annotations

import shlex
import time
import posixpath
import re
from pathlib import Path, PurePosixPath

from models import CodeContext, ToolResult
from ssh_exec import SSHExecutor

def sanitize_patch_paths(patch_text: str, repo_root: str) -> str:
    repo_root = repo_root.rstrip("/")
    repo_prefix = repo_root + "/"

    out_lines = []
    for line in patch_text.splitlines():
        if line.startswith("--- ") and not line.startswith("--- /dev/null"):
            path = line[len("--- "):].strip()
            prefix = ""
            if path.startswith("a/"):
                prefix = "a/"
                path = path[2:]
            if path.startswith(repo_prefix):
                path = posixpath.relpath(path, repo_root)
            out_lines.append(f"--- {prefix}{path}")
            continue

        if line.startswith("+++ ") and not line.startswith("+++ /dev/null"):
            path = line[len("+++ "):].strip()
            prefix = ""
            if path.startswith("b/"):
                prefix = "b/"
                path = path[2:]
            if path.startswith(repo_prefix):
                path = posixpath.relpath(path, repo_root)
            out_lines.append(f"+++ {prefix}{path}")
            continue

        out_lines.append(line)

    return "\n".join(out_lines) + "\n"

def _read_exit_code(ssh: SSHExecutor, path: str) -> int:
    try:
        text = ssh.read_text(path).strip()
        return int(text)
    except Exception:
        return 1


def _tool_script(cfg: dict, name: str) -> str:
    return str(PurePosixPath(cfg["remote"]["script_dir"]) / name)


def _quote(value: str) -> str:
    return shlex.quote(value)


def remote_prepare_workspace(ssh: SSHExecutor, cfg: dict) -> ToolResult:
    remote = cfg["remote"]
    paths = [
        remote["workspace_root"],
        remote["script_dir"],
        remote["logs_dir"],
        remote["patches_dir"],
    ]
    cmd = "mkdir -p " + " ".join(_quote(p) for p in paths)
    rc, out, err = ssh.run(cmd)
    return ToolResult(
        tool_name="remote_prepare_workspace",
        ok=rc == 0,
        exit_code=rc,
        stdout=out,
        stderr=err,
        message="Prepared remote workspace" if rc == 0 else "Failed to prepare remote workspace",
        artifacts={"paths": paths},
    )




def remote_sync_scripts(ssh: SSHExecutor, cfg: dict, local_scripts_dir: str | Path) -> ToolResult:
    local_dir = Path(local_scripts_dir)
    if not local_dir.exists():
        return ToolResult(
            tool_name="remote_sync_scripts",
            ok=False,
            message=f"Local scripts dir not found: {local_dir}",
        )

    remote_dir = cfg["remote"]["script_dir"]
    uploaded: list[str] = []
    ssh.ensure_dir(remote_dir)
    for script in sorted(local_dir.glob("*.ksh")):
        remote_path = str(PurePosixPath(remote_dir) / script.name)
        ssh.upload_bytes(remote_path, script.read_bytes())
        ssh.run(f"chmod +x {_quote(remote_path)}")
        uploaded.append(remote_path)

    return ToolResult(
        tool_name="remote_sync_scripts",
        ok=True,
        exit_code=0,
        message="Uploaded remote wrapper scripts",
        artifacts={"uploaded": uploaded},
    )

def remote_build(ssh: SSHExecutor, cfg: dict) -> ToolResult:
    remote = cfg["remote"]
    build = cfg["build"]
    log_path = str(PurePosixPath(remote["logs_dir"]) / "build.log")
    exit_path = str(PurePosixPath(remote["logs_dir"]) / "build.exit")
    script = _tool_script(cfg, "build_target.ksh")
    cmd = " ".join([
        _quote("ksh"),
        _quote(script),
        _quote(remote["repo_root"]),
        _quote(build["build_command"]),
        _quote(log_path),
        _quote(exit_path),
    ])
    rc, out, err = ssh.run(cmd, timeout=build.get("build_timeout_seconds"))
    log_text = ssh.read_text(log_path) if ssh.path_exists(log_path) else (out + "\n" + err)
    exit_code = _read_exit_code(ssh, exit_path) if ssh.path_exists(exit_path) else rc
    return ToolResult(
        tool_name="remote_build",
        ok=exit_code == 0,
        exit_code=exit_code,
        stdout=out,
        stderr=err,
        message="Build succeeded" if exit_code == 0 else "Build failed",
        artifacts={"log_path": log_path, "exit_path": exit_path},
        data={"log_text": log_text},
    )


def remote_rebuild(ssh: SSHExecutor, cfg: dict) -> ToolResult:
    remote = cfg["remote"]
    build = cfg["build"]
    target = build.get("rebuild_target", "all")
    rebuild_cmd = build["rebuild_command_template"].format(target=target)
    log_path = str(PurePosixPath(remote["logs_dir"]) / "rebuild.log")
    exit_path = str(PurePosixPath(remote["logs_dir"]) / "rebuild.exit")
    script = _tool_script(cfg, "build_target.ksh")
    cmd = " ".join([
        _quote("ksh"),
        _quote(script),
        _quote(remote["repo_root"]),
        _quote(rebuild_cmd),
        _quote(log_path),
        _quote(exit_path),
    ])
    rc, out, err = ssh.run(cmd, timeout=build.get("rebuild_timeout_seconds"))
    log_text = ssh.read_text(log_path) if ssh.path_exists(log_path) else (out + "\n" + err)
    exit_code = _read_exit_code(ssh, exit_path) if ssh.path_exists(exit_path) else rc
    return ToolResult(
        tool_name="remote_rebuild",
        ok=exit_code == 0,
        exit_code=exit_code,
        stdout=out,
        stderr=err,
        message="Rebuild succeeded" if exit_code == 0 else "Rebuild failed",
        artifacts={"log_path": log_path, "exit_path": exit_path, "target": target},
        data={"log_text": log_text},
    )


def remote_read_log(ssh: SSHExecutor, log_path: str) -> ToolResult:
    if not ssh.path_exists(log_path):
        return ToolResult(
            tool_name="remote_read_log",
            ok=False,
            message=f"Log not found: {log_path}",
            artifacts={"log_path": log_path},
        )
    text = ssh.read_text(log_path)
    return ToolResult(
        tool_name="remote_read_log",
        ok=True,
        message="Read remote log",
        artifacts={"log_path": log_path},
        data={"text": text},
    )


def remote_read_context(
    ssh: SSHExecutor,
    cfg: dict,
    file_path: str,
    center_line: int,
    before: int,
    after: int,
) -> ToolResult:
    script = _tool_script(cfg, "show_context.ksh")
    cmd = " ".join([
        _quote("ksh"),
        _quote(script),
        _quote(file_path),
        _quote(str(center_line)),
        _quote(str(before)),
        _quote(str(after)),
    ])
    rc, out, err = ssh.run(cmd)
    start_line = max(1, center_line - before)
    end_line = center_line + after
    context = CodeContext(
        file_path=file_path,
        start_line=start_line,
        end_line=end_line,
        content=out.strip(),
        related_declarations=[],
    )
    return ToolResult(
        tool_name="remote_read_context",
        ok=rc == 0,
        exit_code=rc,
        stdout=out,
        stderr=err,
        message="Read remote context" if rc == 0 else "Failed to read remote context",
        artifacts={"file_path": file_path, "line": center_line},
        data={"context": context.to_dict()},
    )


def remote_apply_patch(ssh, cfg, unified_diff):
    remote = cfg["remote"]

    try:
        patch_text = unified_diff or ""

        if patch_text.startswith("```"):
            lines = patch_text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            patch_text = "\n".join(lines)

        patch_text = sanitize_patch_paths(patch_text, remote["repo_root"])

        if not patch_text.endswith("\n"):
            patch_text += "\n"

        patch_name = f"patch_{int(time.time())}.diff"
        patch_path = str(PurePosixPath(remote["patches_dir"]) / patch_name)

        ssh.upload_bytes(patch_path, patch_text.encode("utf-8"))

        script = _tool_script(cfg, "apply_patch.ksh")
        cmd = " ".join([
            _quote("ksh"),
            _quote(script),
            _quote(remote["repo_root"]),
            _quote(patch_path),
        ])

        rc, out, err = ssh.run(cmd)

        return ToolResult(
            tool_name="remote_apply_patch",
            ok=(rc == 0),
            exit_code=rc,
            stdout=out,
            stderr=err,
            message="Patch applied" if rc == 0 else "Patch apply failed",
            artifacts={"patch_path": patch_path},
            data={},
        )

    except Exception as e:
        return ToolResult(
            tool_name="remote_apply_patch",
            ok=False,
            exit_code=1,
            stdout="",
            stderr=str(e),
            message="remote_apply_patch crashed",
            artifacts={},
            data={},
        )


def remote_smoke_test(ssh: SSHExecutor, cfg: dict) -> ToolResult:
    build = cfg["build"]
    command = build.get("smoke_test_command")
    if not command:
        return ToolResult(
            tool_name="remote_smoke_test",
            ok=True,
            exit_code=0,
            message="Smoke test skipped (no command configured)",
        )

    rc, out, err = ssh.run(command, timeout=build.get("smoke_timeout_seconds"))
    return ToolResult(
        tool_name="remote_smoke_test",
        ok=rc == 0,
        exit_code=rc,
        stdout=out,
        stderr=err,
        message="Smoke test passed" if rc == 0 else "Smoke test failed",
    )
