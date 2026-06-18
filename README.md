# Code Uplift Agent

Code Uplift Agent is a local, human-supervised agent for repairing remote C/C++
build failures with an AI-assisted, policy-guarded loop.

It is designed for compiler uplift, platform migration, and legacy codebase
modernization work, especially when the source tree and build toolchain live on
a remote WSL, Linux, or AIX environment. The controller runs locally, talks to
the remote machine over SSH, captures compiler diagnostics, asks an AI model for
a minimal patch, validates that patch, and applies it only through a constrained
remote patch workflow.

The goal is not to give the agent arbitrary shell access. The AI receives only the
parsed build failure and nearby source context, then returns a unified diff. The
controller decides whether that diff is structurally valid and allowed by local
policy before anything is applied remotely.

## What It Does

Each iteration performs the same controlled workflow:

1. Prepare a remote workspace over SSH.
2. Sync small remote helper scripts.
3. Run the configured remote build command.
4. Parse the first actionable compiler or linker failure.
5. Read source context around the reported file and line.
6. Ask the AI model for a diagnosis and a minimal unified diff.
7. Validate the patch against local policy rules.
8. Prompt the operator before applying the patch.
9. Apply the patch remotely using `git apply` or `patch`.
10. Rebuild and repeat until the build is clean or the iteration limit is hit.

## Architecture

The code is intentionally split by responsibility:

- `controller.py` - main orchestration loop
- `ssh_exec.py` - low-level SSH and SFTP wrapper using Paramiko
- `remote_tools.py` - remote build, context, patch, and smoke-test tools
- `ai_client.py` - OpenAI Responses API client
- `log_parser.py` - compiler and linker diagnostic parser
- `patch_guard.py` - local patch validation and safety policy
- `prompts.py` - diagnosis and patch prompt construction
- `models.py` - dataclasses for issues, tool results, context, and state
- `state_store.py` - JSONL audit log writer
- `remote_scripts/*.ksh` - remote shell wrappers for build/context/patch/test

This separation keeps remote execution in one layer and AI reasoning in another.
The AI is never handed an open-ended command runner.

## Patch Safety Model

Before a patch can be applied, the guard checks that it:

- is a recognizable unified diff
- has valid `---` and `+++` file headers
- has valid hunk headers such as `@@ -12,7 +12,7 @@`
- uses `/dev/null` correctly for new files
- touches no more than the configured file limit
- does not touch paths outside the repository
- does not touch blocked binary/object extensions
- does not touch generated output paths when configured to block them
- does not contain binary diff content
- does not rename or delete files

New source files are supported through normal unified diff syntax, for example:

```diff
--- /dev/null
+++ example.cpp
@@ -0,0 +1,5 @@
+#include <iostream>
+
+int main() {
+    return 0;
+}
```

## Operator Prompt

By default, the controller prints the proposed patch and asks before applying it:

```text
Apply this patch remotely? [Y/n] auto-y in 3s:
```

The default is configurable:

```json
"apply_prompt_default": true,
"apply_prompt_timeout_seconds": 3
```

If no response is entered before the timeout, the controller proceeds with the
configured default. Set `allow_apply_without_prompt` to `true` only for trusted
automation scenarios.

## Requirements

Local machine:

- Python 3.10+
- network access to the remote build host over SSH
- `OPENAI_API_KEY` set in the environment

Remote machine:

- SSH server
- `ksh` for the provided wrapper scripts
- `git` or `patch`
- the compiler and build toolchain for the target project

For WSL/Linux environments without `ksh`, either install `ksh` or adapt the
scripts in `remote_scripts/` to use `bash`.

## Installation

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Set your OpenAI API key in the shell environment:

```powershell
$env:OPENAI_API_KEY = "your-api-key"
```

## Configuration

Copy the example config and edit it for your environment:

```powershell
Copy-Item config.example.json config.json
```

Configure:

- SSH host, port, user, and authentication
- remote repository root
- remote workspace, log, script, and patch directories
- build command
- rebuild command
- optional smoke test command
- AI model settings
- patch policy limits

Do not commit real credentials, private host details, or API keys. Keep
`config.json` local or provide a sanitized example.

## Usage

Run the controller:

```powershell
python controller.py --config config.json --max-iterations 5
```

The controller writes an audit trail to `controller_state.jsonl` by default.
Each entry records the iteration status, parsed issue, patch decision, tool
results, and relevant log excerpts.

## Demo Harness

The included `remote_scripts/compile_suite.ksh` is a small demo-oriented build
script that compiles a list of example C++ files such as:

- `bad_type.cpp`
- `bad_iterator.cpp`
- `missing_return_type.cpp`
- `undeclared_symbol.cpp`
- `const_discard.cpp`
- `bad_function_call.cpp`
- `sign_compare_warning.cpp`
- `unused_variable_warning.cpp`

For a real project, replace the configured build command with your normal build
or migration command.

## Limitations

- The parser focuses on common gcc/clang, IBM XL C/C++, and simple linker
  diagnostics.
- Linker errors without a source file are reported for manual triage.
- The controller works one actionable issue at a time.
- The smoke test script is a placeholder until replaced for the target project.
- This is a guarded automation starter, not a full migration platform.

## Security Notes

Treat this project as automation that can modify a remote source tree. Keep the
guardrails on unless you have a controlled CI-style environment.

- Use SSH keys instead of passwords where possible.
- Keep `OPENAI_API_KEY` in the environment, not in files.
- Do not publish real `config.json` values.
- Review generated patches before enabling fully unattended apply.
- Run against a clean branch or disposable working tree when testing.
