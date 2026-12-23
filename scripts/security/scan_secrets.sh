#!/usr/bin/env bash
# scan_secrets.sh — Detects hardcoded secrets, API keys, and credentials
# Usage: bash scan_secrets.sh [project_root]
# Output: JSON findings to stdout
# Exit status: 0 = no findings, 1 = findings, 2 = a search failed (results may be incomplete)

set -euo pipefail
# grep -P only works in a UTF-8 (or unibyte) locale
export LC_ALL=C.UTF-8

PROJECT_ROOT="${1:-.}"
FINDING_COUNT=0
SCAN_ERRORS=0

# Colors for terminal
RED='\033[0;31m'
YELLOW='\033[0;33m'
GREEN='\033[0;32m'
NC='\033[0m'

log_finding() {
    local severity="$1" file="$2" line="$3" pattern="$4" match="$5"
    FINDING_COUNT=$((FINDING_COUNT + 1))
    # Mask the actual secret value (show first 4 and last 4 chars)
    local masked
    if [ ${#match} -gt 12 ]; then
        masked="${match:0:4}...${match: -4}"
    else
        masked="[REDACTED]"
    fi
    echo "{\"id\":$FINDING_COUNT,\"severity\":\"$severity\",\"file\":\"$file\",\"line\":$line,\"pattern\":\"$pattern\",\"match\":\"$masked\"}"
}

echo "=== Security Review: Secrets & Credentials Scanner ==="
echo "Project: $PROJECT_ROOT"
echo "Date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "---"
echo "["

# Directories that are never scanned (grep-native exclusions, one argument each)
EXCLUDED_DIRS=(.git node_modules vendor __pycache__ .venv venv .tox dist build .next target)
GREP_EXCLUDES=()
for dir in "${EXCLUDED_DIRS[@]}"; do
    GREP_EXCLUDES+=("--exclude-dir=$dir")
done

# Files to scan: one --include per extension, plus files identified by name
SCAN_EXTENSIONS=(js ts jsx tsx py rb go java rs php cs swift kt sh bash json yaml yml toml ini cfg conf
    properties xml env md txt ipynb tf tfvars dockerfile)
SOURCE_INCLUDES=()
for ext in "${SCAN_EXTENSIONS[@]}"; do
    SOURCE_INCLUDES+=("--include=*.$ext")
done
SOURCE_INCLUDES+=("--include=Makefile" "--include=Dockerfile" "--include=.env" "--include=.env.*")

# search LIMIT PATTERN [include options...]
# Leaves up to LIMIT "file:line:match" lines in RESULTS. It sets a global instead
# of printing: a $(search ...) would run in a subshell and lose SCAN_ERRORS.
# grep exits 1 when nothing matches; anything above 1 is a failed search.
search() {
    local limit="$1" pattern="$2"
    shift 2
    local status=0
    # Search from inside the project so paths are relative: an absolute Windows
    # path ("C:/...") would break the "file:line:match" parsing.
    # -a: files with a NUL byte are still searched; skipping "binary" files would
    # let one NUL hide a secret. --include already limits this to text files.
    RESULTS=$(cd "$PROJECT_ROOT" && grep -rnaP "${GREP_EXCLUDES[@]}" "$@" -e "$pattern" -- . 2>/dev/null | tr -d '\000') || status=$?
    if [ "$status" -gt 1 ]; then
        SCAN_ERRORS=$((SCAN_ERRORS + 1))
        echo -e "${YELLOW}Warning: search failed (grep exit $status) for pattern: $pattern${NC}" >&2
    fi
    if [ -n "$RESULTS" ]; then
        RESULTS=$(printf '%s\n' "$RESULTS" | head -n "$limit")
    fi
}

# report SEVERITY LABEL LIMIT PATTERN [include options...]
report() {
    local severity="$1" label="$2" limit="$3" pattern="$4"
    shift 4
    local file line match
    search "$limit" "$pattern" "$@"
    while IFS=: read -r file line match; do
        [ -n "$file" ] || continue
        log_finding "$severity" "$file" "$line" "$label" "$match"
    done <<< "$RESULTS"
}

report CRITICAL "AWS Access Key" 50 '(?:AKIA|ABIA|ACCA|ASIA)[0-9A-Z]{16}' "${SOURCE_INCLUDES[@]}"
report CRITICAL "Private Key" 50 '-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----' \
    "${SOURCE_INCLUDES[@]}" --include="*.pem" --include="*.key"
report CRITICAL "Anthropic API Key" 50 'sk-ant-[a-zA-Z0-9_-]{20,}' "${SOURCE_INCLUDES[@]}"
report CRITICAL "OpenAI API Key" 50 'sk-[a-zA-Z0-9]{48,}' "${SOURCE_INCLUDES[@]}"
report CRITICAL "GitHub Token" 50 'gh[pousr]_[A-Za-z0-9_]{36,}' "${SOURCE_INCLUDES[@]}"
report CRITICAL "Database Connection String" 50 \
    '(?:mongodb(?:\+srv)?|postgres(?:ql)?|mysql|redis|amqp)://[^\s'"'"'"]+:[^\s'"'"'"]+@' "${SOURCE_INCLUDES[@]}"
report HIGH "Stripe Key" 50 '[sr]k_(?:live|test)_[A-Za-z0-9]{20,}' "${SOURCE_INCLUDES[@]}"
report HIGH "Slack Token" 50 'xox[boaprs]-[0-9a-zA-Z-]{10,}' "${SOURCE_INCLUDES[@]}"
report HIGH "Google API Key" 50 'AIza[0-9A-Za-z_-]{35}' "${SOURCE_INCLUDES[@]}"
report HIGH "SendGrid API Key" 50 'SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}' "${SOURCE_INCLUDES[@]}"

# ── Generic Password/Secret Assignments ──
search 100 \
    '(?i)(?:api[_-]?key|api[_-]?secret|access[_-]?key|secret[_-]?key|auth[_-]?token|password|passwd)\s*[=:]\s*['"'"'"][A-Za-z0-9+/=_-]{16,}['"'"'"]' \
    "${SOURCE_INCLUDES[@]}"
while IFS=: read -r file line match; do
    [ -n "$file" ] || continue
    # Filter false positives
    if echo "$match" | grep -qiP '(example|placeholder|changeme|xxx|test|dummy|TODO|your.?key|INSERT|REPLACE)'; then
        continue
    fi
    log_finding "HIGH" "$file" "$line" "Hardcoded Secret" "$match"
done <<< "$RESULTS"

# ── Text files with NUL bytes (or UTF-16): the patterns above may not match them ──
search 50 '\x00' "${SOURCE_INCLUDES[@]}" --include="*.pem" --include="*.key" -l
while IFS= read -r file; do
    [ -n "$file" ] || continue
    log_finding "MEDIUM" "$file" "0" "NUL bytes or UTF-16 — scan manually" "file could not be fully scanned"
done <<< "$RESULTS"

# ── .env files present in the tree ──
FIND_PRUNE=()
for dir in "${EXCLUDED_DIRS[@]}"; do
    FIND_PRUNE+=(-name "$dir" -o)
done
unset 'FIND_PRUNE[${#FIND_PRUNE[@]}-1]'  # drop the trailing -o
while IFS= read -r -d '' envfile; do
    local_count=$(grep -cP '^\s*[A-Z_]+=\S+' -- "$envfile" 2>/dev/null || true)
    if [ "${local_count:-0}" -gt 0 ]; then
        log_finding "HIGH" "$envfile" "0" ".env file with secrets" "$local_count variables found"
    fi
done < <(find "$PROJECT_ROOT" -mindepth 1 -type d \( "${FIND_PRUNE[@]}" \) -prune -o \
    -type f \( -name ".env" -o -name ".env.local" -o -name ".env.production" \) -print0 2>/dev/null || true)

report CRITICAL "MCP Hardcoded Credential" 50 '"(?:password|secret|key|token|api_key)":\s*"(?!\$\{)[^"]{8,}"' \
    --include="*mcp*.json" --include="*claude*.json" --include="settings.json"
report MEDIUM "JWT Token in Source" 30 'eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}' "${SOURCE_INCLUDES[@]}"

echo "]"
echo "---"
echo "Total findings: $FINDING_COUNT"

if [ "$SCAN_ERRORS" -gt 0 ]; then
    echo -e "${YELLOW}$SCAN_ERRORS searches failed: results are incomplete.${NC}"
fi
if [ $FINDING_COUNT -eq 0 ]; then
    echo -e "${GREEN}No secrets detected.${NC}"
else
    echo -e "${RED}Found $FINDING_COUNT potential secrets. Review each finding carefully.${NC}"
fi

if [ "$SCAN_ERRORS" -gt 0 ]; then
    exit 2
elif [ $FINDING_COUNT -gt 0 ]; then
    exit 1
fi
exit 0
