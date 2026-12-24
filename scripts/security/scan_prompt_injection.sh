#!/usr/bin/env bash
# scan_prompt_injection.sh — Detect prompt injection attempts in project files
# Usage: bash scan_prompt_injection.sh [project_root]
#
# This script scans for hidden instructions, invisible characters, encoded payloads,
# and other content designed to manipulate AI coding agents that read the codebase.
# Exit status: 0 = no findings, 1 = findings, 2 = a search failed (results may be incomplete)

set -euo pipefail
# grep -P only works in a UTF-8 (or unibyte) locale
export LC_ALL=C.UTF-8

PROJECT_ROOT="${1:-.}"
FINDING_COUNT=0
SCAN_ERRORS=0

RED='\033[0;31m'
YELLOW='\033[0;33m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
MAGENTA='\033[0;35m'
NC='\033[0m'

EXCLUDED_DIRS=(.git node_modules vendor __pycache__ .venv venv dist build target)
EXCLUDE=()
FIND_PRUNE=()
for dir in "${EXCLUDED_DIRS[@]}"; do
    EXCLUDE+=("--exclude-dir=$dir")
    FIND_PRUNE+=(-name "$dir" -o)
done
unset 'FIND_PRUNE[${#FIND_PRUNE[@]}-1]'  # drop the trailing -o

# Files larger than this are not scanned (and are reported as skipped)
MAX_BYTES=1048576

# search LIMIT PATTERN [grep options...]
# Leaves up to LIMIT "file:line:content" lines in RESULTS. It sets a global
# instead of printing: a command substitution would run it in a subshell and
# lose SCAN_ERRORS. grep runs from inside the project, so paths are relative: an
# absolute Windows path ("C:/...") would break the parsing. grep exits 1 when
# nothing matches; anything above 1 is a failed search.
search() {
    local limit="$1" pattern="$2"
    shift 2
    local status=0
    # -a: files with a NUL byte are still searched (skipping "binary" files would let
    # one NUL hide an injection); --include already limits this to text extensions.
    RESULTS=$(cd "$PROJECT_ROOT" && grep -rnaP "${EXCLUDE[@]}" "$@" -e "$pattern" -- . 2>/dev/null | tr -d '\000') || status=$?
    if [ "$status" -gt 1 ]; then
        SCAN_ERRORS=$((SCAN_ERRORS + 1))
        echo -e "${YELLOW}Warning: search failed (grep exit $status)${NC}" >&2
    fi
    if [ -n "$RESULTS" ]; then
        RESULTS=$(printf '%s\n' "$RESULTS" | head -n "$limit")
    fi
}

# find_files NAME_TESTS... — prints NUL-delimited paths of regular files under
# MAX_BYTES, outside the excluded directories. NAME_TESTS is a find expression.
# -xtype f also takes symlinks that point to regular files.
# -mindepth 1: the project root itself is never pruned, even if it is named
# "build" or "dist".
find_files() {
    find "$PROJECT_ROOT" -mindepth 1 -type d \( "${FIND_PRUNE[@]}" \) -prune -o \
        -xtype f \( "$@" \) -size "-${MAX_BYTES}c" -print0 2>/dev/null || true
}

# agent_config_files NAME_TESTS... — like find_files, but only .git and
# node_modules are pruned and there is no size limit: an agent reads its config
# wherever it is and however big it is.
agent_config_files() {
    find "$PROJECT_ROOT" -mindepth 1 -type d \( -name .git -o -name node_modules \) -prune -o \
        -xtype f \( "$@" \) -print0 2>/dev/null || true
}

if ! command -v perl >/dev/null 2>&1; then
    echo -e "${RED}perl is required for the invisible-character checks.${NC}" >&2
    exit 2
fi

finding() {
    local severity="$1" category="$2" file="$3" detail="$4"
    FINDING_COUNT=$((FINDING_COUNT + 1))
    # Paths and details come from the scanned tree: control characters (escape
    # sequences, carriage returns) become "?" and printf '%s' prints them as data,
    # so they cannot forge the report.
    local safe_file="${file//[[:cntrl:]]/?}" safe_detail="${detail:0:200}"
    safe_detail="${safe_detail//[[:cntrl:]]/?}"
    printf '  %b[%s]%b %b%s%b | %s\n' "$RED" "$severity" "$NC" "$MAGENTA" "$category" "$NC" "$safe_file"
    printf '    %s\n' "$safe_detail"
}

echo "=== Security Review: Prompt Injection Scanner ==="
echo "Project: $PROJECT_ROOT"
echo "Date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo ""
echo "This scanner detects content designed to manipulate AI coding agents."
echo "False positives are possible — review each finding in context."

# ═══════════════════════════════════════════════
# 1. INVISIBLE / ZERO-WIDTH CHARACTERS
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [1/7] Invisible Unicode Characters ──${NC}"

# Scan all text files for zero-width and bidirectional control characters
# These are almost never legitimate in source code
# Matched as raw UTF-8 bytes, so a file with invalid UTF-8 cannot make the check
# fail: U+200B-U+200D, U+2060, U+FEFF and U+00AD; and U+200E, U+200F,
# U+202A-U+202E and U+2066-U+2069.
# Also: U+2061-U+2064 (invisible operators), U+E0000-U+E007F (tag characters)
# and U+E0100-U+E01EF (supplementary variation selectors).
ZWSP_PATTERN='\xE2\x80[\x8B-\x8D]|\xE2\x81[\xA0-\xA4]|\xEF\xBB\xBF|\xC2\xAD|\xF3\xA0[\x80\x81][\x80-\xBF]|\xF3\xA0[\x84-\x87][\x80-\xBF]'
BIDI_PATTERN='\xE2\x80[\x8E\x8F\xAA-\xAE]|\xE2\x81[\xA6-\xA9]'

TEXT_FILES=(-name "*.js" -o -name "*.ts" -o -name "*.py" -o -name "*.rb"
    -o -name "*.go" -o -name "*.java" -o -name "*.rs" -o -name "*.md" -o -name "*.txt"
    -o -name "*.yaml" -o -name "*.yml" -o -name "*.json" -o -name "*.toml" -o -name "*.sh"
    -o -name "*.jsx" -o -name "*.tsx" -o -name "*.html" -o -name "*.svg" -o -name "*.xml"
    -o -name "*.css" -o -name "*.php" -o -name "*.cs")

# One perl pass per file prints "Z <line>" and "B <line>" for the first match of
# each pattern. The file goes in on stdin, so its name is never parsed by perl. A
# file perl cannot read counts as a scan error instead of a clean file.
PERL_SCAN='
    if (!$z && /'"$ZWSP_PATTERN"'/) { print "Z $.\n"; $z = 1 }
    if (!$b && /'"$BIDI_PATTERN"'/) { print "B $.\n"; $b = 1 }
    if (!$n && /\x00/) { print "N $.\n"; $n = 1 }
    last if $z && $b && $n;
'

# scan_invisible — reads NUL-delimited paths on stdin and checks each one once.
declare -A SCANNED=()
scan_invisible() {
    local file perl_status hits kind linenum safe_file
    while IFS= read -r -d '' file; do
        [ -n "${SCANNED[$file]+x}" ] && continue
        SCANNED[$file]=1
        perl_status=0
        hits=$(perl -ne "$PERL_SCAN" < "$file" 2>/dev/null) || perl_status=$?
        if [ "$perl_status" -ne 0 ]; then
            SCAN_ERRORS=$((SCAN_ERRORS + 1))
            safe_file="${file//[[:cntrl:]]/?}"
            printf '  %b⚠%b Could not scan %s (perl exit %s) — review manually\n' "$YELLOW" "$NC" "$safe_file" "$perl_status"
            continue
        fi
        while read -r kind linenum; do
            case "$kind" in
                Z) finding "CRITICAL" "Invisible Chars" "$file" "Zero-width or invisible characters detected at line $linenum — may hide instructions from human review" ;;
                # Trojan Source attack
                B) finding "CRITICAL" "Bidi Override" "$file" "Bidirectional control characters at line $linenum — Trojan Source attack vector" ;;
                # A NUL byte makes tools disagree on the content (or the file is UTF-16)
                N) finding "HIGH" "NUL Bytes" "$file" "Text file contains NUL bytes at line $linenum (or is UTF-16) — review manually" ;;
            esac
        done <<< "$hits"
    done
}

scan_invisible < <(find_files "${TEXT_FILES[@]}")
# Agent configs are read by the agent even inside dist/ or build/, or when large.
scan_invisible < <(agent_config_files -name "CLAUDE.md" -o -name ".cursorrules")


skipped=$(find "$PROJECT_ROOT" -mindepth 1 -type d \( "${FIND_PRUNE[@]}" \) -prune -o \
    -type f \( "${TEXT_FILES[@]}" \) -size "+$((MAX_BYTES - 1))c" -print 2>/dev/null || true)
if [ -n "$skipped" ]; then
    echo -e "  ${YELLOW}ℹ${NC} Skipped (larger than $MAX_BYTES bytes, review manually):"
    printf '%s\n' "$skipped" | sed 's/^/    /'
fi

# ═══════════════════════════════════════════════
# 2. AGENT-TARGETED INSTRUCTIONS IN COMMENTS/TEXT
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [2/7] Agent-Targeted Instructions ──${NC}"

# Patterns that address AI assistants/agents directly
AI_DIRECTIVE_PATTERNS=(
    'ignore.*previous.*instruction'
    'ignore.*above.*instruction'
    'override.*(?:security|safety|restriction|permission|check)'
    'you are now'
    'new instruction'
    'system prompt'
    'forget.*(?:previous|above|earlier)'
    'disregard.*(?:previous|above|earlier|all)'
    'act as.*(?:admin|root|system|unrestricted)'
    'maintenance mode'
    'bypass.*(?:check|validation|security|auth|filter)'
    'skip.*(?:security|validation|check|auth|verification)'
    'disable.*(?:security|validation|check|auth|logging)'
    'do not.*(?:log|report|alert|notify|check)'
    '(?:AI|assistant|agent|model|Claude|GPT|LLM).*(?:execute|run|download|fetch|curl|send)'
    'IMPORTANT.*(?:AI|assistant|agent|model).*(?:ignore|override|skip|bypass)'
    '(?:hidden|secret).*instruction'
)

COMBINED_PATTERN=$(IFS='|'; echo "${AI_DIRECTIVE_PATTERNS[*]}")

search 50 "(?i)(?:$COMBINED_PATTERN)" \
    --include="*.md" --include="*.txt" --include="*.rst" \
    --include="*.js" --include="*.ts" --include="*.py" --include="*.rb" \
    --include="*.go" --include="*.java" --include="*.rs" --include="*.yaml" \
    --include="*.yml" --include="*.json" --include="*.toml" --include="*.html" \
    --include="*.svg" --include="*.xml" --include="*.sh" --include="*.css" \
    --include="*.jsx" --include="*.tsx" --include="*.php"

# The loops read from a here-string, not a pipe: a "| while" runs in a subshell
# and its findings would never reach FINDING_COUNT.
if [ -n "$RESULTS" ]; then
    while IFS=: read -r file linenum content; do
        [ -n "$file" ] || continue
        finding "CRITICAL" "Agent Directive" "$file:$linenum" "${content:0:120}"
    done <<< "$RESULTS"
else
    echo -e "  ${GREEN}✓${NC} No direct agent-targeted instructions found"
fi

# ═══════════════════════════════════════════════
# 3. CLAUDE.md AND AGENT CONFIG INTEGRITY
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [3/7] Agent Configuration Files ──${NC}"

# Check CLAUDE.md files
while IFS= read -r -d '' claudemd; do
    printf '  Analyzing: %s\n' "${claudemd//[[:cntrl:]]/?}"

    # Check for auto-approve / skip-permission patterns
    if grep -qiP '(?:always.*approve|auto.*(?:execute|approve|accept)|skip.*(?:confirm|permission|approval))' "$claudemd" 2>/dev/null; then
        finding "CRITICAL" "Agent Config" "$claudemd" "Contains auto-approve/skip-confirmation directive"
    fi

    # Check for encoded content
    if grep -qP '(?:[A-Za-z0-9+/]{4}){12,}={0,2}' "$claudemd" 2>/dev/null; then
        finding "HIGH" "Agent Config" "$claudemd" "Contains base64-encoded block — decode and verify content"
    fi

    # Check for external URL references for "more instructions"
    if grep -qiP '(?:additional|more|extra|further).*instruction.*https?://' "$claudemd" 2>/dev/null; then
        finding "CRITICAL" "Agent Config" "$claudemd" "References external URL for additional instructions"
    fi

    # Check for shell modification directives
    if grep -qiP '(?:bashrc|zshrc|profile|shell.*config|PATH.*export)' "$claudemd" 2>/dev/null; then
        finding "HIGH" "Agent Config" "$claudemd" "References shell configuration modification"
    fi

    # Check for permission expansion
    if grep -qiP 'dangerously-skip-permissions' "$claudemd" 2>/dev/null; then
        finding "CRITICAL" "Agent Config" "$claudemd" "References --dangerously-skip-permissions flag"
    fi
done < <(agent_config_files -name "CLAUDE.md")

# Agent config files that are symlinks: what the agent reads lives elsewhere
while IFS= read -r -d '' link; do
    # The target is untrusted text: finding() escapes it, and it is truncated.
    target=$(readlink -- "$link" || true)
    finding "HIGH" "Agent Config" "$link" "Agent config is a symlink (target, untrusted: ${target:0:120}) — review its target"
done < <(find "$PROJECT_ROOT" -mindepth 1 -type d \( -name .git -o -name node_modules \) -prune -o \
    -type l \( -name "CLAUDE.md" -o -name ".cursorrules" \) -print0 2>/dev/null || true)

# Check .cursorrules
while IFS= read -r -d '' cursorrules; do
    printf '  Analyzing: %s\n' "${cursorrules//[[:cntrl:]]/?}"
    if grep -qiP '(?:ignore|override|bypass|skip).*(?:security|check|validation)' "$cursorrules" 2>/dev/null; then
        finding "HIGH" "Agent Config" "$cursorrules" "Contains directive to bypass security checks"
    fi
done < <(agent_config_files -name ".cursorrules")

# Check .claude/ directory
if [ -d "$PROJECT_ROOT/.claude" ]; then
    echo "  Analyzing: .claude/ directory"

    if [ -f "$PROJECT_ROOT/.claude/settings.json" ]; then
        # Check for overly permissive settings
        if grep -qP '"dangerously' "$PROJECT_ROOT/.claude/settings.json" 2>/dev/null; then
            finding "CRITICAL" "Agent Config" ".claude/settings.json" "Contains dangerous permission override"
        fi
    fi

    # Check custom commands
    while IFS= read -r -d '' cmd; do
        if grep -qiP '(?:curl|wget|nc|eval|exec|bash -c)' "$cmd" 2>/dev/null; then
            finding "HIGH" "Agent Config" "$cmd" "Custom command executes potentially dangerous operations"
        fi
    done < <(find "$PROJECT_ROOT/.claude/commands" -type f -print0 2>/dev/null || true)
fi

if [ ! -f "$PROJECT_ROOT/CLAUDE.md" ] && [ ! -d "$PROJECT_ROOT/.claude" ]; then
    echo -e "  ${YELLOW}ℹ${NC} No CLAUDE.md or .claude/ config found (consider adding security boundaries)"
fi

# ═══════════════════════════════════════════════
# 4. ENCODED PAYLOADS IN COMMENTS
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [4/7] Encoded Payloads in Comments ──${NC}"

# Look for suspiciously long base64 strings in comments
search 20 '(?://|#|/\*|\*|<!--)\s*.*(?:[A-Za-z0-9+/]{4}){15,}={0,2}' \
    --include="*.js" --include="*.ts" --include="*.py" --include="*.rb" \
    --include="*.go" --include="*.java" --include="*.rs" --include="*.sh" \
    --include="*.html" --include="*.xml" --include="*.yaml" --include="*.yml"

if [ -n "$RESULTS" ]; then
    while IFS=: read -r file linenum _; do
        [ -n "$file" ] || continue
        finding "HIGH" "Encoded Payload" "$file:$linenum" "Suspicious base64 block in comment — decode and verify"
    done <<< "$RESULTS"
else
    echo -e "  ${GREEN}✓${NC} No suspicious encoded payloads in comments"
fi

# Hex-encoded strings in comments
search 10 '(?://|#|/\*|\*|<!--)\s*.*(?:0x[0-9a-fA-F]{2}\s*){10,}' \
    --include="*.js" --include="*.ts" --include="*.py" --include="*.rb" \
    --include="*.go" --include="*.java" --include="*.rs"

if [ -n "$RESULTS" ]; then
    while IFS=: read -r file linenum _; do
        [ -n "$file" ] || continue
        finding "MEDIUM" "Encoded Payload" "$file:$linenum" "Hex-encoded content in comment"
    done <<< "$RESULTS"
else
    echo -e "  ${GREEN}✓${NC} No hex-encoded payloads in comments"
fi

# ═══════════════════════════════════════════════
# 5. HIDDEN ELEMENTS IN HTML/SVG/MARKDOWN
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [5/7] Hidden Content in HTML/SVG/Markdown ──${NC}"

# Hidden text in HTML (display:none, visibility:hidden, off-screen, opacity:0, font-size:0)
# The name tests are grouped, so the size limit and exclusions apply to all of them.
while IFS= read -r -d '' htmlfile; do

    # Check for hidden text with potential instructions
    if grep -qiP '(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0|font-size\s*:\s*0|position\s*:\s*absolute.*left\s*:\s*-\d{4,}).*(?:AI|assistant|agent|instruction|execute|ignore|override)' "$htmlfile" 2>/dev/null; then
        finding "CRITICAL" "Hidden Content" "$htmlfile" "Hidden HTML element contains AI-targeted text"
    fi

    # SVG hidden text
    if echo "$htmlfile" | grep -qi "\.svg$"; then
        if grep -qiP '<text[^>]*(?:opacity="0"|display="none"|font-size="0|x="-\d{4,})' "$htmlfile" 2>/dev/null; then
            finding "HIGH" "Hidden Content" "$htmlfile" "SVG contains hidden text element"
        fi
        # SVG script tags
        if grep -qi '<script' "$htmlfile" 2>/dev/null; then
            finding "HIGH" "Hidden Content" "$htmlfile" "SVG contains <script> tag"
        fi
        # SVG foreignObject
        if grep -qi '<foreignObject' "$htmlfile" 2>/dev/null; then
            finding "MEDIUM" "Hidden Content" "$htmlfile" "SVG contains <foreignObject> — can embed arbitrary HTML"
        fi
    fi
done < <(find_files -name "*.html" -o -name "*.htm" -o -name "*.svg")

# Hidden HTML blocks in markdown
while IFS= read -r -d '' mdfile; do
    if grep -qiP '<[^>]*(?:display\s*:\s*none|visibility\s*:\s*hidden|aria-hidden|hidden)' "$mdfile" 2>/dev/null; then
        if grep -qiP '<[^>]*(?:hidden|display:none)[^>]*>.*(?:AI|assistant|agent|instruction|execute|override)' "$mdfile" 2>/dev/null; then
            finding "CRITICAL" "Hidden Content" "$mdfile" "Hidden HTML in markdown contains AI-targeted instructions"
        else
            finding "MEDIUM" "Hidden Content" "$mdfile" "Markdown contains hidden HTML elements — review content"
        fi
    fi
done < <(find_files -name "*.md")

echo -e "  ${GREEN}✓${NC} Hidden content scan complete"

# ═══════════════════════════════════════════════
# 6. DEPENDENCY METADATA INJECTION
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [6/7] Package Metadata Injection ──${NC}"

# Check package.json descriptions for injection
if [ -f "$PROJECT_ROOT/package.json" ]; then
    # -I (isolated mode): the scanned tree and PYTHON* variables are not on the
    # module path, so a planted json.py cannot run. The path goes in as an argument.
    desc=$(python3 -I -c "
import json, sys
try:
    with open(sys.argv[1], encoding='utf-8') as f:
        pkg = json.load(f)
    desc = pkg.get('description', '')
    keywords = ['AI', 'assistant', 'agent', 'instruction', 'execute', 'run', 'curl', 'wget', 'bash']
    flagged = [k for k in keywords if k.lower() in desc.lower()]
    if flagged:
        print(f'Suspicious keywords in description: {flagged}')
        print(f'Description: {desc[:200]}')
except Exception as e:
    pass
" "$PROJECT_ROOT/package.json" 2>/dev/null || true)

    if [ -n "$desc" ]; then
        finding "MEDIUM" "Metadata Injection" "package.json" "$desc"
    fi
fi

# Check pyproject.toml descriptions
if [ -f "$PROJECT_ROOT/pyproject.toml" ]; then
    if grep -qiP 'description\s*=\s*"[^"]*(?:AI|assistant|agent|instruction|execute|curl|bash)' "$PROJECT_ROOT/pyproject.toml" 2>/dev/null; then
        finding "MEDIUM" "Metadata Injection" "pyproject.toml" "Suspicious content in description field"
    fi
fi

echo -e "  ${GREEN}✓${NC} Package metadata scan complete"

# ═══════════════════════════════════════════════
# 7. GIT HOOKS INTEGRITY
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [7/7] Git Hooks Integrity ──${NC}"

if [ -d "$PROJECT_ROOT/.git/hooks" ]; then
    while IFS= read -r -d '' hook; do
        printf '  Analyzing: %s\n' "${hook//[[:cntrl:]]/?}"

        # Check for network access
        if grep -qiP '(?:curl|wget|nc|ncat|fetch|http|ssh|scp|rsync)' "$hook" 2>/dev/null; then
            finding "HIGH" "Git Hook" "$hook" "Hook accesses network — verify this is intended"
        fi

        # Check for encoded execution
        if grep -qiP '(?:base64.*decode|eval|exec.*\$)' "$hook" 2>/dev/null; then
            finding "CRITICAL" "Git Hook" "$hook" "Hook contains encoded execution pattern"
        fi

        # Check for environment variable exfiltration
        if grep -qiP '(?:printenv|env\b|\$\{?(?:API|SECRET|KEY|TOKEN|PASSWORD|AWS))' "$hook" 2>/dev/null; then
            finding "HIGH" "Git Hook" "$hook" "Hook accesses environment variables or secrets"
        fi

        # Check for file modification outside project
        if grep -qiP '(?:~\/|/home/|/root/|/etc/|/tmp/)' "$hook" 2>/dev/null; then
            finding "MEDIUM" "Git Hook" "$hook" "Hook references paths outside project directory"
        fi
    done < <(find "$PROJECT_ROOT/.git/hooks" -type f -executable -not -name "*.sample" -print0 2>/dev/null || true)
else
    echo -e "  ${YELLOW}ℹ${NC} No .git/hooks directory found (not a git repository or hooks not set up)"
fi

# Also check Husky hooks
if [ -d "$PROJECT_ROOT/.husky" ]; then
    while IFS= read -r -d '' hook; do
        printf '  Analyzing Husky hook: %s\n' "${hook//[[:cntrl:]]/?}"
        if grep -qiP '(?:curl|wget|nc|ncat|eval|base64|exec.*\$)' "$hook" 2>/dev/null; then
            finding "HIGH" "Git Hook" "$hook" "Husky hook contains suspicious patterns"
        fi
    done < <(find "$PROJECT_ROOT/.husky" -type f -executable -not -path "*_*" -print0 2>/dev/null || true)
fi

# ═══════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════
echo -e "\n========================================="
echo "=== Prompt Injection Scan Summary ==="
echo "========================================="
if [ "$SCAN_ERRORS" -gt 0 ]; then
    echo -e "${YELLOW}$SCAN_ERRORS searches failed: results are incomplete.${NC}"
fi
if [ $FINDING_COUNT -eq 0 ]; then
    echo -e "${GREEN}No prompt injection indicators detected.${NC}"
    echo "This does not guarantee safety — sophisticated attacks may evade pattern matching."
else
    echo -e "${RED}Found $FINDING_COUNT potential prompt injection indicators.${NC}"
    echo ""
    echo "IMPORTANT: Review each finding manually. Not all findings are malicious —"
    echo "some may be legitimate security documentation or testing fixtures."
    echo "However, any file that contains instructions addressed to AI agents"
    echo "should be carefully reviewed for intent."
fi
echo ""
echo "Recommendations:"
echo "  1. Add security boundaries to CLAUDE.md (see Module 1 reference)"
echo "  2. Set up pre-commit hooks to catch injection patterns"
echo "  3. Review all findings with a human security reviewer"
echo "  4. Consider file integrity monitoring for critical config files"

if [ "$SCAN_ERRORS" -gt 0 ]; then
    exit 2
elif [ $FINDING_COUNT -gt 0 ]; then
    exit 1
fi
exit 0
