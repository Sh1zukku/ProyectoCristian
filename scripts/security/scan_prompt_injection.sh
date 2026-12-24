#!/usr/bin/env bash
# scan_prompt_injection.sh — Detect prompt injection attempts in project files
# Usage: bash scan_prompt_injection.sh [project_root]
#
# This script scans for hidden instructions, invisible characters, encoded payloads,
# and other content designed to manipulate AI coding agents that read the codebase.
# Exit status: 0 = no findings, 1 = findings, 2 = a check failed (results are incomplete)

# shellcheck source=common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh" "${1:-.}"

EXCLUDED_DIRS=(.git node_modules vendor __pycache__ .venv venv dist build target)
GREP_EXCLUDES=()
FIND_PRUNE=()
for dir in "${EXCLUDED_DIRS[@]}"; do
    GREP_EXCLUDES+=("--exclude-dir=$dir")
    FIND_PRUNE+=(-name "$dir" -o)
done
unset 'FIND_PRUNE[${#FIND_PRUNE[@]}-1]'  # drop the trailing -o

# Files larger than this are not scanned (and count as a failed check)
MAX_BYTES=1048576

# find_files NAME_TESTS... — leaves in FOUND the regular files under MAX_BYTES,
# outside the excluded directories. NAME_TESTS is a find expression.
# -xtype f also takes symlinks that point to regular files.
find_files() {
    list_files "$PROJECT_ROOT" -type d \( "${FIND_PRUNE[@]}" \) -prune -o \
        -xtype f \( "$@" \) -size "-${MAX_BYTES}c"
}

# agent_config_files NAME_TESTS... — like find_files, but only .git and
# node_modules are pruned and there is no size limit: an agent reads its config
# wherever it is and however big it is.
agent_config_files() {
    list_files "$PROJECT_ROOT" -type d \( -name .git -o -name node_modules \) -prune -o \
        -xtype f \( "$@" \)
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

# scan_invisible — checks each file in FOUND once.
declare -A SCANNED=()
scan_invisible() {
    local file perl_status hits kind linenum
    for file in "${FOUND[@]}"; do
        [ -n "${SCANNED[$file]+x}" ] && continue
        SCANNED[$file]=1
        perl_status=0
        hits=$(perl -ne "$PERL_SCAN" < "$file" 2>/dev/null) || perl_status=$?
        if [ "$perl_status" -ne 0 ]; then
            scan_error "could not scan $file (perl exit $perl_status), review manually"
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

find_files "${TEXT_FILES[@]}"
scan_invisible
# Agent configs are read by the agent even inside dist/ or build/, or when large.
agent_config_files -name "CLAUDE.md" -o -name ".cursorrules"
scan_invisible

list_files "$PROJECT_ROOT" -type d \( "${FIND_PRUNE[@]}" \) -prune -o \
    -xtype f \( "${TEXT_FILES[@]}" \) -size "+$((MAX_BYTES - 1))c"
if [ "${#FOUND[@]}" -gt 0 ]; then
    echo -e "  ${YELLOW}ℹ${NC} Skipped (larger than $MAX_BYTES bytes, review manually):"
    for file in "${FOUND[@]}"; do
        clean "$file"
        printf '    %s\n' "$CLEAN"
    done
    # Padding a file must not be enough to get a clean result
    scan_error "${#FOUND[@]} files are too large to scan"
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
agent_config_files -name "CLAUDE.md"
for claudemd in "${FOUND[@]}"; do
    printf '  Analyzing: %s\n' "${claudemd//[[:cntrl:]]/?}"

    # Check for auto-approve / skip-permission patterns
    if file_has "$claudemd" -iP '(?:always.*approve|auto.*(?:execute|approve|accept)|skip.*(?:confirm|permission|approval))'; then
        finding "CRITICAL" "Agent Config" "$claudemd" "Contains auto-approve/skip-confirmation directive"
    fi

    # Check for encoded content
    if file_has "$claudemd" -P '(?:[A-Za-z0-9+/]{4}){12,}={0,2}'; then
        finding "HIGH" "Agent Config" "$claudemd" "Contains base64-encoded block — decode and verify content"
    fi

    # Check for external URL references for "more instructions"
    if file_has "$claudemd" -iP '(?:additional|more|extra|further).*instruction.*https?://'; then
        finding "CRITICAL" "Agent Config" "$claudemd" "References external URL for additional instructions"
    fi

    # Check for shell modification directives
    if file_has "$claudemd" -iP '(?:bashrc|zshrc|profile|shell.*config|PATH.*export)'; then
        finding "HIGH" "Agent Config" "$claudemd" "References shell configuration modification"
    fi

    # Check for permission expansion
    if file_has "$claudemd" -iP 'dangerously-skip-permissions'; then
        finding "CRITICAL" "Agent Config" "$claudemd" "References --dangerously-skip-permissions flag"
    fi
done

# Agent config files that are symlinks: what the agent reads lives elsewhere
list_files "$PROJECT_ROOT" -type d \( -name .git -o -name node_modules \) -prune -o \
    -type l \( -name "CLAUDE.md" -o -name ".cursorrules" \)
for link in "${FOUND[@]}"; do
    # The target is untrusted text: finding() escapes it, and it is truncated.
    target=$(readlink -- "$link" || true)
    finding "HIGH" "Agent Config" "$link" "Agent config is a symlink (target, untrusted: ${target:0:120}) — review its target"
done

# Check .cursorrules
agent_config_files -name ".cursorrules"
for cursorrules in "${FOUND[@]}"; do
    printf '  Analyzing: %s\n' "${cursorrules//[[:cntrl:]]/?}"
    if file_has "$cursorrules" -iP '(?:ignore|override|bypass|skip).*(?:security|check|validation)'; then
        finding "HIGH" "Agent Config" "$cursorrules" "Contains directive to bypass security checks"
    fi
done

# Check .claude/ directory
if [ -d "$PROJECT_ROOT/.claude" ]; then
    echo "  Analyzing: .claude/ directory"

    if [ -f "$PROJECT_ROOT/.claude/settings.json" ]; then
        # Check for overly permissive settings
        if file_has "$PROJECT_ROOT/.claude/settings.json" -P '"dangerously'; then
            finding "CRITICAL" "Agent Config" ".claude/settings.json" "Contains dangerous permission override"
        fi
    fi

    # Check custom commands
    FOUND=()
    if [ -d "$PROJECT_ROOT/.claude/commands" ]; then
        list_files "$PROJECT_ROOT/.claude/commands" -xtype f
    fi
    for cmd in "${FOUND[@]}"; do
        if file_has "$cmd" -iP '(?:curl|wget|nc|eval|exec|bash -c)'; then
            finding "HIGH" "Agent Config" "$cmd" "Custom command executes potentially dangerous operations"
        fi
    done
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
find_files -name "*.html" -o -name "*.htm" -o -name "*.svg"
for htmlfile in "${FOUND[@]}"; do

    # Check for hidden text with potential instructions
    if file_has "$htmlfile" -iP '(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0|font-size\s*:\s*0|position\s*:\s*absolute.*left\s*:\s*-\d{4,}).*(?:AI|assistant|agent|instruction|execute|ignore|override)'; then
        finding "CRITICAL" "Hidden Content" "$htmlfile" "Hidden HTML element contains AI-targeted text"
    fi

    # SVG hidden text
    if [[ "${htmlfile,,}" == *.svg ]]; then
        if file_has "$htmlfile" -iP '<text[^>]*(?:opacity="0"|display="none"|font-size="0|x="-\d{4,})'; then
            finding "HIGH" "Hidden Content" "$htmlfile" "SVG contains hidden text element"
        fi
        # SVG script tags
        if file_has "$htmlfile" -i '<script'; then
            finding "HIGH" "Hidden Content" "$htmlfile" "SVG contains <script> tag"
        fi
        # SVG foreignObject
        if file_has "$htmlfile" -i '<foreignObject'; then
            finding "MEDIUM" "Hidden Content" "$htmlfile" "SVG contains <foreignObject> — can embed arbitrary HTML"
        fi
    fi
done

# Hidden HTML blocks in markdown
find_files -name "*.md"
for mdfile in "${FOUND[@]}"; do
    if file_has "$mdfile" -iP '<[^>]*(?:display\s*:\s*none|visibility\s*:\s*hidden|aria-hidden|hidden)'; then
        if file_has "$mdfile" -iP '<[^>]*(?:hidden|display:none)[^>]*>.*(?:AI|assistant|agent|instruction|execute|override)'; then
            finding "CRITICAL" "Hidden Content" "$mdfile" "Hidden HTML in markdown contains AI-targeted instructions"
        else
            finding "MEDIUM" "Hidden Content" "$mdfile" "Markdown contains hidden HTML elements — review content"
        fi
    fi
done

echo -e "  ${GREEN}✓${NC} Hidden content scan complete"

# ═══════════════════════════════════════════════
# 6. DEPENDENCY METADATA INJECTION
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [6/7] Package Metadata Injection ──${NC}"

# Check package.json descriptions for injection
if [ -f "$PROJECT_ROOT/package.json" ]; then
    # -I (isolated mode): the scanned tree and PYTHON* variables are not on the
    # module path, so a planted json.py cannot run. The path goes in as an argument.
    if ! desc=$(python3 -I -c "
import json, sys
sys.stdout.reconfigure(newline='\n')
with open(sys.argv[1], encoding='utf-8') as f:
    desc = str(json.load(f).get('description', ''))
keywords = ['AI', 'assistant', 'agent', 'instruction', 'execute', 'run', 'curl', 'wget', 'bash']
flagged = [k for k in keywords if k.lower() in desc.lower()]
if flagged:
    print(f'Suspicious keywords in description: {flagged}')
    print(f'Description: {ascii(desc[:200])}')
" "$PROJECT_ROOT/package.json" 2>/dev/null); then
        scan_error "could not read the description of package.json"
        desc=""
    fi

    if [ -n "$desc" ]; then
        finding "MEDIUM" "Metadata Injection" "package.json" "$desc"
    fi
fi

# Check pyproject.toml descriptions
if [ -f "$PROJECT_ROOT/pyproject.toml" ]; then
    if file_has "$PROJECT_ROOT/pyproject.toml" -iP 'description\s*=\s*"[^"]*(?:AI|assistant|agent|instruction|execute|curl|bash)'; then
        finding "MEDIUM" "Metadata Injection" "pyproject.toml" "Suspicious content in description field"
    fi
fi

echo -e "  ${GREEN}✓${NC} Package metadata scan complete"

# ═══════════════════════════════════════════════
# 7. GIT HOOKS INTEGRITY
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── [7/7] Git Hooks Integrity ──${NC}"

if [ -d "$PROJECT_ROOT/.git/hooks" ]; then
    list_files "$PROJECT_ROOT/.git/hooks" -xtype f -executable -not -name "*.sample"
    for hook in "${FOUND[@]}"; do
        printf '  Analyzing: %s\n' "${hook//[[:cntrl:]]/?}"

        # Check for network access
        if file_has "$hook" -iP '(?:curl|wget|nc|ncat|fetch|http|ssh|scp|rsync)'; then
            finding "HIGH" "Git Hook" "$hook" "Hook accesses network — verify this is intended"
        fi

        # Check for encoded execution
        if file_has "$hook" -iP '(?:base64.*decode|eval|exec.*\$)'; then
            finding "CRITICAL" "Git Hook" "$hook" "Hook contains encoded execution pattern"
        fi

        # Check for environment variable exfiltration
        if file_has "$hook" -iP '(?:printenv|env\b|\$\{?(?:API|SECRET|KEY|TOKEN|PASSWORD|AWS))'; then
            finding "HIGH" "Git Hook" "$hook" "Hook accesses environment variables or secrets"
        fi

        # Check for file modification outside project
        if file_has "$hook" -iP '(?:~\/|/home/|/root/|/etc/|/tmp/)'; then
            finding "MEDIUM" "Git Hook" "$hook" "Hook references paths outside project directory"
        fi
    done
else
    echo -e "  ${YELLOW}ℹ${NC} No .git/hooks directory found (not a git repository or hooks not set up)"
fi

# Also check Husky hooks
if [ -d "$PROJECT_ROOT/.husky" ]; then
    # Husky runs its hooks with sh, so they need no execute permission. ".husky/_" is
    # generated by Husky itself.
    list_files "$PROJECT_ROOT/.husky" -type d -name _ -prune -o -xtype f
    for hook in "${FOUND[@]}"; do
        printf '  Analyzing Husky hook: %s\n' "${hook//[[:cntrl:]]/?}"
        if file_has "$hook" -iP '(?:curl|wget|nc|ncat|eval|base64|exec.*\$)'; then
            finding "HIGH" "Git Hook" "$hook" "Husky hook contains suspicious patterns"
        fi
    done
fi

# ═══════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════
echo -e "\n========================================="
echo "=== Prompt Injection Scan Summary ==="
echo "========================================="
print_scan_status "No prompt injection indicators detected."
if [ "$FINDING_COUNT" -eq 0 ]; then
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

exit_with_status
