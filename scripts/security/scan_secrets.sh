#!/usr/bin/env bash
# scan_secrets.sh — Detects hardcoded secrets, API keys, and credentials
# Usage: bash scan_secrets.sh [project_root]
# Output: JSON findings to stdout
# Exit status: 0 = no findings, 1 = findings, 2 = a check failed (results are incomplete)

# shellcheck source=common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh" "${1:-.}"

# json_text TEXT — leaves TEXT in JSON_TEXT, safe inside a JSON string.
json_text() {
    clean "$1"
    JSON_TEXT="${CLEAN//\\/\\\\}"
    JSON_TEXT="${JSON_TEXT//\"/\\\"}"
}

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
    # A file name with ":" can leave something else where the line number goes
    [[ "$line" =~ ^[0-9]+$ ]] || line=0
    json_text "$file"
    file="$JSON_TEXT"
    json_text "$masked"
    printf '{"id":%s,"severity":"%s","file":"%s","line":%s,"pattern":"%s","match":"%s"}\n' \
        "$FINDING_COUNT" "$severity" "$file" "$line" "$pattern" "$JSON_TEXT"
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
# All matches are read and the limit applies after the filter: otherwise 100
# placeholders would hide a real secret. -o gives each assignment by itself.
search 0 \
    '(?i)(?:api[_-]?key|api[_-]?secret|access[_-]?key|secret[_-]?key|auth[_-]?token|password|passwd)\s*[=:]\s*['"'"'"][A-Za-z0-9+/=_-]{16,}['"'"'"]' \
    "${SOURCE_INCLUDES[@]}" -o
FILTERED=()
PLACEHOLDERS=0
while IFS=: read -r file line match; do
    [ -n "$file" ] || continue
    # Placeholders are recognized by the value only: a "# test" comment next to a
    # real secret must not hide it. The word cannot be the end of another ("latest").
    value="${match#*[\'\"]}"
    if [[ "${value,,}" =~ (^|[^a-z])(example|placeholder|changeme|xxx|test|dummy|todo|your.?key|insert|replace) ]]; then
        PLACEHOLDERS=$((PLACEHOLDERS + 1))
        continue
    fi
    FILTERED+=("$file:$line:$match")
done <<< "$RESULTS"
printf -v RESULTS '%s\n' "${FILTERED[@]}"
limit_results 100 "hardcoded secrets"
while IFS=: read -r file line match; do
    [ -n "$file" ] || continue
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
list_files "$PROJECT_ROOT" -type d \( "${FIND_PRUNE[@]}" \) -prune -o \
    -type f \( -name ".env" -o -name ".env.local" -o -name ".env.production" \)
for envfile in "${FOUND[@]}"; do
    file_lines "$envfile" -P '^\s*[A-Z_]+=\S+'
    if [ "$MATCH_COUNT" -gt 0 ]; then
        log_finding "HIGH" "$envfile" "0" ".env file with secrets" "$MATCH_COUNT variables found"
    fi
done

report CRITICAL "MCP Hardcoded Credential" 50 '"(?:password|secret|key|token|api_key)":\s*"(?!\$\{)[^"]{8,}"' \
    --include="*mcp*.json" --include="*claude*.json" --include="settings.json"
report MEDIUM "JWT Token in Source" 30 'eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}' "${SOURCE_INCLUDES[@]}"

echo "]"
echo "---"
echo "Total findings: $FINDING_COUNT"

print_scan_status "No secrets detected."
if [ "$PLACEHOLDERS" -gt 0 ]; then
    echo -e "${YELLOW}$PLACEHOLDERS values look like placeholders and are not listed.${NC}"
fi
if [ "$FINDING_COUNT" -gt 0 ]; then
    echo -e "${RED}Found $FINDING_COUNT potential secrets. Review each finding carefully.${NC}"
fi

exit_with_status
