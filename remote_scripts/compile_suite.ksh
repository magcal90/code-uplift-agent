#!/bin/ksh

set +e

REPO_ROOT="$1"
LOG_FILE="$2"

mkdir -p "$(dirname "$LOG_FILE")"
: > "$LOG_FILE"

overall_rc=0

compile_one() {
    src="$1"
    obj="/tmp/$(basename "$src" .cpp).o"
    cmd="g++ -Wall -Wextra -Werror -std=c++17 -c \"$REPO_ROOT/$src\" -o \"$obj\""

    print -- "===== COMPILE $src =====" >> "$LOG_FILE"
    print -- "$cmd" >> "$LOG_FILE"
    eval "$cmd" >> "$LOG_FILE" 2>&1
    rc=$?
    print -- "===== EXIT $src : $rc =====" >> "$LOG_FILE"
    print -- "" >> "$LOG_FILE"

    if [ $rc -ne 0 ]; then
        overall_rc=1
    fi
}

compile_one "bad_type.cpp"
compile_one "bad_iterator.cpp"
compile_one "missing_return_type.cpp"
compile_one "undeclared_symbol.cpp"
compile_one "const_discard.cpp"
compile_one "bad_function_call.cpp"
compile_one "sign_compare_warning.cpp"
compile_one "unused_variable_warning.cpp"

exit $overall_rc
