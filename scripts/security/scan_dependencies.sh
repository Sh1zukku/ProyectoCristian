#!/usr/bin/env bash
# scan_dependencies.sh — Audit dependencies for security issues
# Usage: bash scan_dependencies.sh [project_root]
# Exit status: 0 = no findings, 1 = findings, 2 = a check failed (results are incomplete)

# shellcheck source=common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh" "${1:-.}"

# print_lines — prints the first 10 lines of RESULTS as data.
print_lines() {
    local line lines=()
    mapfile -t -n 10 lines <<< "$RESULTS"
    for line in "${lines[@]}"; do
        clean "$line"
        printf '    %s\n' "$CLEAN"
    done
}

echo "=== Security Review: Dependency & Supply Chain Scanner ==="
echo "Project: $PROJECT_ROOT"
echo "Date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "---"

# ── Detect ecosystems ──
echo -e "\n${CYAN}[1/6] Detecting package ecosystems...${NC}"

ECOSYSTEMS=()
[ -f "$PROJECT_ROOT/package.json" ] && ECOSYSTEMS+=("nodejs")
[ -f "$PROJECT_ROOT/requirements.txt" ] || [ -f "$PROJECT_ROOT/pyproject.toml" ] || [ -f "$PROJECT_ROOT/Pipfile" ] && ECOSYSTEMS+=("python")
[ -f "$PROJECT_ROOT/go.mod" ] && ECOSYSTEMS+=("go")
[ -f "$PROJECT_ROOT/Cargo.toml" ] && ECOSYSTEMS+=("rust")
[ -f "$PROJECT_ROOT/Gemfile" ] && ECOSYSTEMS+=("ruby")
[ -f "$PROJECT_ROOT/composer.json" ] && ECOSYSTEMS+=("php")
[ -f "$PROJECT_ROOT/pom.xml" ] || [ -f "$PROJECT_ROOT/build.gradle" ] && ECOSYSTEMS+=("java")

if [ ${#ECOSYSTEMS[@]} -eq 0 ]; then
    echo "No recognized package ecosystems found."
    exit 0
fi

echo "Found ecosystems: ${ECOSYSTEMS[*]}"

# ── Check lockfile existence ──
echo -e "\n${CYAN}[2/6] Checking lockfile status...${NC}"

check_lockfile() {
    local manifest="$1" lockfiles="$2" ecosystem="$3"
    if [ -f "$PROJECT_ROOT/$manifest" ]; then
        local found=false
        for lf in $lockfiles; do
            if [ -f "$PROJECT_ROOT/$lf" ]; then
                found=true
                echo -e "  ${GREEN}✓${NC} $ecosystem: $lf exists"
                break
            fi
        done
        if [ "$found" = false ]; then
            echo -e "  ${RED}✗ CRITICAL:${NC} $ecosystem: $manifest exists but NO lockfile found"
            echo "    Expected one of: $lockfiles"
            FINDING_COUNT=$((FINDING_COUNT + 1))
        fi
    fi
}

check_lockfile "package.json" "package-lock.json yarn.lock pnpm-lock.yaml bun.lockb" "Node.js"
check_lockfile "requirements.txt" "requirements.txt" "Python (requirements.txt is self-locking if pinned)"
check_lockfile "pyproject.toml" "poetry.lock uv.lock pdm.lock" "Python"
check_lockfile "Pipfile" "Pipfile.lock" "Python (Pipenv)"
check_lockfile "go.mod" "go.sum" "Go"
check_lockfile "Cargo.toml" "Cargo.lock" "Rust"
check_lockfile "Gemfile" "Gemfile.lock" "Ruby"
check_lockfile "composer.json" "composer.lock" "PHP"

# ── Check .gitignore for lockfiles (they should NOT be ignored) ──
if [ -f "$PROJECT_ROOT/.gitignore" ]; then
    for lockfile in "package-lock.json" "yarn.lock" "pnpm-lock.yaml" "Cargo.lock" "go.sum" "Gemfile.lock" "composer.lock" "poetry.lock"; do
        if file_has "$PROJECT_ROOT/.gitignore" -F "$lockfile"; then
            echo -e "  ${RED}✗ HIGH:${NC} $lockfile is in .gitignore — lockfiles should be committed"
            FINDING_COUNT=$((FINDING_COUNT + 1))
        fi
    done
fi

# ── Version pinning analysis ──
echo -e "\n${CYAN}[3/6] Analyzing version pinning...${NC}"

if [ -f "$PROJECT_ROOT/package.json" ]; then
    echo "  Node.js dependencies:"
    # Check for wildcard/loose versions
    file_lines "$PROJECT_ROOT/package.json" -nP '"[*]"|"latest"|">=\d'
    if [ "$MATCH_COUNT" -gt 0 ]; then
        echo -e "  ${RED}✗ HIGH:${NC} Found $MATCH_COUNT wildcard/loose version ranges in package.json"
        print_lines
        FINDING_COUNT=$((FINDING_COUNT + MATCH_COUNT))
    else
        echo -e "  ${GREEN}✓${NC} No wildcard versions detected"
    fi

    # Check for 0.x with caret (unstable semver)
    file_lines "$PROJECT_ROOT/package.json" -P '"\^0\.'
    if [ "$MATCH_COUNT" -gt 0 ]; then
        echo -e "  ${YELLOW}⚠ MEDIUM:${NC} Found $MATCH_COUNT dependencies on ^0.x (unstable semver range)"
        FINDING_COUNT=$((FINDING_COUNT + 1))
    fi
fi

if [ -f "$PROJECT_ROOT/requirements.txt" ]; then
    echo "  Python dependencies:"
    file_lines "$PROJECT_ROOT/requirements.txt" -P '^[a-zA-Z](?!.*==\d)'
    if [ "$MATCH_COUNT" -gt 0 ]; then
        echo -e "  ${RED}✗ HIGH:${NC} Found $MATCH_COUNT unpinned dependencies in requirements.txt"
        print_lines
        FINDING_COUNT=$((FINDING_COUNT + MATCH_COUNT))
    else
        echo -e "  ${GREEN}✓${NC} All Python dependencies appear pinned"
    fi
fi

# ── Run native audit tools ──
echo -e "\n${CYAN}[4/6] Running vulnerability audit...${NC}"

# Python runs isolated (-I): neither the current directory nor PYTHON* variables go
# on its module path, so a planted json.py in the scanned tree cannot run.
# It prints "<critical + high>" and then the report. Anything that is not a full
# audit result (npm reports its own errors as JSON too) is a failure, not zero.
AUDIT_REPORT='
import json, sys
sys.stdout.reconfigure(encoding="utf-8", newline="\n")
vulns = json.load(sys.stdin.buffer)["vulnerabilities"]
def named(*severities):
    return [(n, v) for n, v in vulns.items() if v["severity"] in severities]
critical, high, moderate = (len(named(s)) for s in ("critical", "high", "moderate"))
print(critical + high)
print(f"npm audit: {critical} critical, {high} high, {moderate} moderate")
for name, info in named("critical", "high"):
    print(ascii(name)[1:-1], info["severity"], ascii(info.get("via", "?")), sep=" - ")
'

run_npm_audit() {
    local file audit_json report
    echo "  Running npm audit..."
    # npm expands ${VARIABLES} in the .npmrc of the project, so a hostile one could
    # send secrets from the environment to its own registry. The audit only needs
    # these files, so it runs on a copy without .npmrc.
    AUDIT_DIR=$(mktemp -d)
    trap 'rm -rf -- "$AUDIT_DIR"' EXIT
    for file in package.json package-lock.json npm-shrinkwrap.json; do
        if [ -f "$PROJECT_ROOT/$file" ]; then
            cp -- "$PROJECT_ROOT/$file" "$AUDIT_DIR/$file" || return 1
        fi
    done
    # npm audit also exits 1 when it finds vulnerabilities: its JSON decides
    audit_json=$(cd -- "$AUDIT_DIR" && npm audit --production --json 2>/dev/null || true)
    report=$(printf '%s' "$audit_json" | python3 -I -c "$AUDIT_REPORT" 2>/dev/null) || return 1
    FINDING_COUNT=$((FINDING_COUNT + ${report%%$'\n'*}))
    printf '%s\n' "${report#*$'\n'}" | sed 's/^/  /'
}

for ecosystem in "${ECOSYSTEMS[@]}"; do
    if [ "$ecosystem" != nodejs ]; then
        echo -e "  ${YELLOW}ℹ${NC} $ecosystem: no vulnerability audit here, run its own tool"
    elif ! command -v npm &>/dev/null; then
        scan_error "npm is not installed: Node.js vulnerabilities were not checked"
    elif ! run_npm_audit; then
        scan_error "npm audit failed: Node.js vulnerabilities were not checked"
    fi
done

# ── Check for post-install scripts ──
echo -e "\n${CYAN}[5/6] Checking for suspicious install scripts...${NC}"

if [ -f "$PROJECT_ROOT/package.json" ]; then
    # -I (isolated mode) and the path as an argument, never written into the code.
    # ascii() escapes control characters, so a script cannot forge the report.
    if ! postinstall=$(python3 -I -c "
import json, sys
sys.stdout.reconfigure(newline='\n')
with open(sys.argv[1], encoding='utf-8') as f:
    pkg = json.load(f)
for k, v in pkg.get('scripts', {}).items():
    if k in ('postinstall','preinstall','install','prepare') and any(x in v for x in ['curl','wget','sh ','bash ','eval','exec','nc ','http']):
        print(f'{k}: {ascii(v)[1:-1]}')
" "$PROJECT_ROOT/package.json" 2>/dev/null); then
        scan_error "could not read the scripts of package.json"
    elif [ -n "$postinstall" ]; then
        while IFS= read -r script; do
            printf '  %bCRITICAL: %s%b\n' "$RED" "$script" "$NC"
            FINDING_COUNT=$((FINDING_COUNT + 1))
        done <<< "$postinstall"
    else
        echo -e "  ${GREEN}✓${NC} No suspicious install scripts in package.json"
    fi
fi

# ── Check for dependency confusion risk ──
echo -e "\n${CYAN}[6/6] Checking for dependency confusion risks...${NC}"

if [ -f "$PROJECT_ROOT/.npmrc" ]; then
    if file_has "$PROJECT_ROOT/.npmrc" -G "registry="; then
        echo -e "  ${GREEN}✓${NC} Custom registry configured in .npmrc"
        # Check if scoped packages are properly configured
        if file_has "$PROJECT_ROOT/.npmrc" -P '@[a-z]+:registry='; then
            echo -e "  ${GREEN}✓${NC} Scoped registry configuration found"
        fi
    fi
elif [ -f "$PROJECT_ROOT/package.json" ]; then
    # Check if there are scoped private packages without .npmrc
    file_lines "$PROJECT_ROOT/package.json" -P '"@[a-z]+/'
    if [ "$MATCH_COUNT" -gt 0 ]; then
        echo -e "  ${YELLOW}⚠ MEDIUM:${NC} Found scoped packages but no .npmrc with registry config"
        echo "    This may be fine if using public scopes, but verify for private packages"
        FINDING_COUNT=$((FINDING_COUNT + 1))
    fi
fi

if [ -f "$PROJECT_ROOT/pip.conf" ]; then
    if file_has "$PROJECT_ROOT/pip.conf" -G "extra-index-url"; then
        echo -e "  ${YELLOW}⚠ MEDIUM:${NC} Using extra-index-url — verify private packages can't be squatted on PyPI"
        FINDING_COUNT=$((FINDING_COUNT + 1))
    fi
fi

# ── Summary ──
echo -e "\n=== Summary ==="
print_scan_status "No supply chain issues detected."
if [ "$FINDING_COUNT" -gt 0 ]; then
    echo -e "${RED}Found $FINDING_COUNT potential supply chain issues.${NC}"
fi
echo "Recommendation: Run dedicated tools (npm audit, pip-audit, cargo audit) for comprehensive vulnerability data."

exit_with_status
