#!/bin/ksh
# Usage:
#   build_target.ksh "/path/to/repo" "make -k all" "/path/to/logfile" "/path/to/exitfile"

set -u

REPO_ROOT="$1"
BUILD_CMD="$2"
LOG_PATH="$3"
EXIT_PATH="$4"

mkdir -p "$(dirname "$LOG_PATH")"
cd "$REPO_ROOT" || exit 99

ksh -c "$BUILD_CMD" > "$LOG_PATH" 2>&1
RC=$?
printf '%s\n' "$RC" > "$EXIT_PATH"
exit "$RC"
