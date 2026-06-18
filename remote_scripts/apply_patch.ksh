#!/bin/ksh
# Usage:
#   apply_patch.ksh "/path/to/repo" "/path/to/patch.diff"

set -eu

REPO_ROOT="$1"
PATCH_FILE="$2"

cd "$REPO_ROOT"

if command -v git >/dev/null 2>&1; then
  if git apply --check "$PATCH_FILE"; then
    git apply "$PATCH_FILE"
    exit $?
  fi

  if git apply --check --ignore-space-change --ignore-whitespace "$PATCH_FILE"; then
    git apply --ignore-space-change --ignore-whitespace "$PATCH_FILE"
    exit $?
  fi

  if git apply --check -p0 "$PATCH_FILE"; then
    git apply -p0 "$PATCH_FILE"
    exit $?
  fi
fi

if command -v patch >/dev/null 2>&1; then
  if patch --dry-run -p1 < "$PATCH_FILE" >/dev/null 2>&1; then
    patch -p1 < "$PATCH_FILE"
    exit $?
  fi

  if patch --dry-run -p0 < "$PATCH_FILE" >/dev/null 2>&1; then
    patch -p0 < "$PATCH_FILE"
    exit $?
  fi
fi

print -- "Patch did not apply with git apply or patch." >&2
exit 1
