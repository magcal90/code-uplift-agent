#!/bin/ksh
# Usage:
#   show_context.ksh "/path/to/file" 120 35 35

set -eu

FILE_PATH="$1"
CENTER="$2"
BEFORE="$3"
AFTER="$4"

START=$((CENTER - BEFORE))
END=$((CENTER + AFTER))

if [ "$START" -lt 1 ]; then
  START=1
fi

awk -v s="$START" -v e="$END" '
NR >= s && NR <= e {
  printf("%6d | %s\n", NR, $0)
}
' "$FILE_PATH"
