# shellcheck shell=bash
# common.sh — Shared by the scan_*.sh scripts. Source it with the project root:
#   source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh" "${1:-.}"
#
# The scanned tree is untrusted: nothing in it may disable a check, stop a
# scanner or forge its report. A check that could not run is never a clean result.
# Exit status of every scanner:
#   0 = no findings, 1 = findings, 2 = a check failed (results are incomplete)

set -euo pipefail
# grep -P only works in a UTF-8 (or unibyte) locale
export LC_ALL=C.UTF-8
unset CDPATH

PROJECT_ROOT="$1"
FINDING_COUNT=0
SCAN_ERRORS=0
TRUNCATED=0

# shellcheck disable=SC2034  # used by the scripts that source this file
{
    RED='\033[0;31m'
    YELLOW='\033[0;33m'
    GREEN='\033[0;32m'
    CYAN='\033[0;36m'
    MAGENTA='\033[0;35m'
    NC='\033[0m'
}

# find would take a root that starts with "-" as an option
case "$PROJECT_ROOT" in -*) PROJECT_ROOT="./$PROJECT_ROOT" ;; esac
if ! (cd -- "$PROJECT_ROOT") 2>/dev/null; then
    printf 'Cannot open project root: %s\n' "$PROJECT_ROOT" >&2
    exit 2
fi

# clean TEXT — leaves TEXT in CLEAN with control characters (escape sequences,
# carriage returns) as "?". Print it with printf '%s', never with echo -e.
clean() {
    CLEAN="${1//[[:cntrl:]]/?}"
}

# scan_error MESSAGE — a check could not run.
scan_error() {
    SCAN_ERRORS=$((SCAN_ERRORS + 1))
    clean "$1"
    printf '%bWarning: %s%b\n' "$YELLOW" "$CLEAN" "$NC" >&2
}

# The functions below leave their result in a global instead of printing it: a
# $(...) would run them in a subshell and lose SCAN_ERRORS. grep exits 1 when
# nothing matches; anything above 1 is a failed search.

# limit_results LIMIT WHAT — keeps the first LIMIT lines of RESULTS. It does not
# pipe into head: head closes the pipe early, and with pipefail that SIGPIPE
# would let a file with many matches stop the scanner.
limit_results() {
    local limit="$1" lines=()
    mapfile -t -n "$((limit + 1))" lines <<< "$RESULTS"
    if [ "${#lines[@]}" -gt "$limit" ]; then
        printf -v RESULTS '%s\n' "${lines[@]:0:limit}"
        RESULTS="${RESULTS%$'\n'}"
        TRUNCATED=$((TRUNCATED + 1))
        printf '%bWarning: more than %s matches, only the first %s are listed: %s%b\n' \
            "$YELLOW" "$limit" "$limit" "$2" "$NC" >&2
    fi
}

# search LIMIT PATTERN [grep options...]
# Leaves up to LIMIT "file:line:content" lines in RESULTS (LIMIT 0: all of them).
# The caller sets GREP_EXCLUDES. grep runs from inside the project, so paths are
# relative: an absolute Windows path ("C:/...") would break the parsing.
# -a: files with a NUL byte are still searched; skipping "binary" files would let
# one NUL hide a finding. --include already limits this to text files.
search() {
    local limit="$1" pattern="$2" status=0
    shift 2
    RESULTS=$(cd -- "$PROJECT_ROOT" && grep -rnaP "${GREP_EXCLUDES[@]}" "$@" -e "$pattern" -- . 2>/dev/null | tr -d '\000') || status=$?
    if [ "$status" -gt 1 ]; then
        scan_error "search failed (grep exit $status) for pattern: ${pattern:0:120}"
    fi
    if [ "$limit" -gt 0 ]; then
        limit_results "$limit" "${pattern:0:120}"
    fi
}

# file_has FILE GREP_OPTIONS PATTERN — true if FILE has a match. An unreadable
# file or a pattern that hits the PCRE limits counts as a scan error.
file_has() {
    local status=0
    grep -qa "$2" -e "$3" -- "$1" 2>/dev/null || status=$?
    if [ "$status" -gt 1 ]; then
        scan_error "could not check $1 (grep exit $status)"
    fi
    return "$status"
}

# file_lines FILE GREP_OPTIONS PATTERN — leaves the matching lines of FILE in
# RESULTS and how many there are in MATCH_COUNT.
file_lines() {
    local status=0 lines=()
    RESULTS=$(grep -a "$2" -e "$3" -- "$1" 2>/dev/null | tr -d '\000') || status=$?
    if [ "$status" -gt 1 ]; then
        scan_error "could not check $1 (grep exit $status)"
    fi
    if [ -n "$RESULTS" ]; then
        mapfile -t lines <<< "$RESULTS"
    fi
    MATCH_COUNT=${#lines[@]}
}

# list_files DIR FIND_EXPRESSION... — leaves the matching paths under DIR in FOUND.
# -mindepth 1: DIR itself is never pruned, even if it is named "build" or "dist".
list_files() {
    local dir="$1" status=0
    shift
    mapfile -d '' -t FOUND < <(find "$dir" -mindepth 1 "$@" -print0 2>/dev/null)
    wait "$!" || status=$?
    if [ "$status" -ne 0 ]; then
        scan_error "could not list every file in $dir (find exit $status)"
    fi
}

# print_scan_status CLEAN_MESSAGE — CLEAN_MESSAGE only if everything was checked
# and nothing was found.
print_scan_status() {
    if [ "$SCAN_ERRORS" -gt 0 ]; then
        echo -e "${YELLOW}$SCAN_ERRORS checks failed: results are incomplete.${NC}"
    elif [ "$FINDING_COUNT" -eq 0 ]; then
        echo -e "${GREEN}$1${NC}"
    fi
    if [ "$TRUNCATED" -gt 0 ]; then
        echo -e "${YELLOW}$TRUNCATED searches reached their limit: there are more matches than listed.${NC}"
    fi
}

exit_with_status() {
    if [ "$SCAN_ERRORS" -gt 0 ]; then
        exit 2
    elif [ "$FINDING_COUNT" -gt 0 ]; then
        exit 1
    fi
    exit 0
}
