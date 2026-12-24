#!/usr/bin/env bash
# scan_configs.sh — Audit configuration files for security issues
# Usage: bash scan_configs.sh [project_root]
# Exit status: 0 = no findings, 1 = findings, 2 = a check failed (results are incomplete)

# shellcheck source=common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh" "${1:-.}"

finding() {
    local severity="$1" category="$2" file="$3" detail="$4"
    FINDING_COUNT=$((FINDING_COUNT + 1))
    clean "$file"
    printf '  %b[%s]%b %s | %s: %s\n' "$RED" "$severity" "$NC" "$category" "$CLEAN" "$detail"
}

scanning() {
    clean "$1"
    printf '  Scanning: %s\n' "$CLEAN"
}

GREP_EXCLUDES=(--exclude-dir=.git --exclude-dir=node_modules)

# config_files FIND_TESTS... — leaves every matching file in FOUND. There is no
# limit on how many: the ones left out could be the ones with problems.
config_files() {
    list_files "$PROJECT_ROOT" -type d \( -name .git -o -name node_modules \) -prune -o \
        -xtype f \( "$@" \)
}

# yaml_files_with PATTERN — leaves in FOUND the YAML files that match PATTERN.
yaml_files_with() {
    local status=0
    mapfile -d '' -t FOUND < <(cd -- "$PROJECT_ROOT" && grep -rlaZP "${GREP_EXCLUDES[@]}" \
        --include="*.yaml" --include="*.yml" -e "$1" -- . 2>/dev/null)
    wait "$!" || status=$?
    if [ "$status" -gt 1 ]; then
        scan_error "search failed (grep exit $status) for pattern: $1"
    fi
    FOUND=("${FOUND[@]/#./$PROJECT_ROOT}")
}

echo "=== Security Review: Configuration Auditor ==="
echo "Project: $PROJECT_ROOT"
echo "Date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"

# ═══════════════════════════════════════════════
# DOCKERFILE SECURITY
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── Docker Configuration ──${NC}"

config_files -name "Dockerfile*"
for dockerfile in "${FOUND[@]}"; do
    scanning "$dockerfile"

    # Check for :latest tag
    if file_has "$dockerfile" -P '^FROM\s+\S+:latest'; then
        finding "HIGH" "Docker" "$dockerfile" "Using :latest tag — pin to specific version"
    fi
    if file_has "$dockerfile" -P '^FROM\s+\S+\s*$'; then
        finding "HIGH" "Docker" "$dockerfile" "No tag specified (implies :latest)"
    fi

    # Check for root user
    if ! file_has "$dockerfile" -G '^USER '; then
        finding "HIGH" "Docker" "$dockerfile" "No USER directive — container runs as root"
    fi

    # Check for secrets in ENV/ARG
    if file_has "$dockerfile" -iP '(?:ENV|ARG)\s+(?:.*(?:PASSWORD|SECRET|KEY|TOKEN|CREDENTIAL))\s*='; then
        finding "CRITICAL" "Docker" "$dockerfile" "Sensitive value in ENV/ARG directive"
    fi

    # Check for COPY . .
    if file_has "$dockerfile" -P '^COPY\s+\.\s+'; then
        if ! [ -f "$(dirname "$dockerfile")/.dockerignore" ]; then
            finding "MEDIUM" "Docker" "$dockerfile" "COPY . without .dockerignore — may copy secrets"
        fi
    fi

    # Check for ADD with URL (prefer COPY + explicit download)
    if file_has "$dockerfile" -P '^ADD\s+https?://'; then
        finding "MEDIUM" "Docker" "$dockerfile" "ADD with URL — use COPY + explicit download with checksum"
    fi
done

# docker-compose
config_files -name "docker-compose*.yml" -o -name "docker-compose*.yaml" -o -name "compose.yml" -o -name "compose.yaml"
for composefile in "${FOUND[@]}"; do
    scanning "$composefile"

    if file_has "$composefile" -G "privileged:\s*true"; then
        finding "CRITICAL" "Docker" "$composefile" "Container running in privileged mode"
    fi
    if file_has "$composefile" -G "network_mode:\s*host"; then
        finding "HIGH" "Docker" "$composefile" "Container using host network mode"
    fi
    if file_has "$composefile" -P "docker\.sock"; then
        finding "CRITICAL" "Docker" "$composefile" "Docker socket mounted — container escape risk"
    fi
    if file_has "$composefile" -P '^\s+-\s+/:/\w'; then
        finding "CRITICAL" "Docker" "$composefile" "Host root filesystem mounted"
    fi
    # Inline env vars with secrets
    if file_has "$composefile" -iP '(?:PASSWORD|SECRET|KEY|TOKEN)=(?!\$\{)[^\s]+'; then
        finding "HIGH" "Docker" "$composefile" "Hardcoded credential in environment directive"
    fi
done

# ═══════════════════════════════════════════════
# CI/CD SECURITY
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── CI/CD Pipeline Configuration ──${NC}"

# GitHub Actions
FOUND=()
if [ -d "$PROJECT_ROOT/.github/workflows" ]; then
    list_files "$PROJECT_ROOT/.github/workflows" -xtype f \( -name "*.yml" -o -name "*.yaml" \)
fi
for workflow in "${FOUND[@]}"; do
    scanning "$workflow"

    # Unpinned actions (using @v3 instead of @sha256:...)
    file_lines "$workflow" -P 'uses:\s+[^@]+@v\d'
    if [ "$MATCH_COUNT" -gt 0 ]; then
        finding "MEDIUM" "CI/CD" "$workflow" "$MATCH_COUNT actions pinned to tag instead of SHA"
    fi

    # pull_request_target with checkout
    if file_has "$workflow" -G "pull_request_target"; then
        if file_has "$workflow" -P 'ref.*pull_request\.head'; then
            finding "CRITICAL" "CI/CD" "$workflow" "pull_request_target with PR head checkout — RCE risk"
        else
            finding "HIGH" "CI/CD" "$workflow" "pull_request_target trigger — review carefully for injection"
        fi
    fi

    # Overly permissive permissions
    if file_has "$workflow" -P 'permissions:\s*write-all'; then
        finding "HIGH" "CI/CD" "$workflow" "Workflow has write-all permissions"
    fi

    # Script injection via github context
    if file_has "$workflow" -P '\$\{\{\s*github\.event\.'; then
        finding "MEDIUM" "CI/CD" "$workflow" "GitHub event context used — check for injection"
    fi

    # Self-hosted runners
    if file_has "$workflow" -P 'runs-on:\s*self-hosted'; then
        finding "MEDIUM" "CI/CD" "$workflow" "Self-hosted runners — ensure isolated from untrusted PRs"
    fi
done

# GitLab CI
if [ -f "$PROJECT_ROOT/.gitlab-ci.yml" ]; then
    echo "  Scanning: .gitlab-ci.yml"

    if file_has "$PROJECT_ROOT/.gitlab-ci.yml" -iP '(?:PASSWORD|SECRET|TOKEN|KEY)\s*:\s*(?!\$)'; then
        finding "CRITICAL" "CI/CD" ".gitlab-ci.yml" "Hardcoded secret in pipeline config"
    fi
    if file_has "$PROJECT_ROOT/.gitlab-ci.yml" -G "allow_failure:\s*true"; then
        # Check if it's on a security-related job
        # Not "| grep -q": it closes the pipe early and, with pipefail, a match in a
        # big file would look like no match
        context=$(grep -aB5 'allow_failure:\s*true' "$PROJECT_ROOT/.gitlab-ci.yml" || true)
        if [[ "${context,,}" =~ security|scan|audit|sast|dast ]]; then
            finding "HIGH" "CI/CD" ".gitlab-ci.yml" "Security scanning job allows failure"
        fi
    fi
fi

# ═══════════════════════════════════════════════
# TERRAFORM / IAC
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── Infrastructure-as-Code ──${NC}"

config_files -name "*.tf" -not -path "*/.terraform/*"
for tffile in "${FOUND[@]}"; do
    # Open security groups
    if file_has "$tffile" -P 'cidr_blocks\s*=\s*\["0\.0\.0\.0/0"\]'; then
        context=$(grep -aB10 'cidr_blocks\s*=\s*\["0.0.0.0/0"\]' "$tffile" || true)
        if [[ "$context" =~ from_port[[:space:]]*=[[:space:]]*(22|3389|3306|5432|27017) ]]; then
            finding "CRITICAL" "IaC" "$tffile" "Security group allows 0.0.0.0/0 on management/DB port"
        fi
    fi

    # Hardcoded secrets
    if file_has "$tffile" -iP '(?:password|secret_key|access_key)\s*=\s*"(?!\$\{)'; then
        finding "CRITICAL" "IaC" "$tffile" "Hardcoded credential in Terraform"
    fi

    # Public S3 buckets
    if file_has "$tffile" -G "acl.*public"; then
        finding "HIGH" "IaC" "$tffile" "S3 bucket with public ACL"
    fi

    # Unencrypted storage
    if file_has "$tffile" -G "encrypted\s*=\s*false"; then
        finding "HIGH" "IaC" "$tffile" "Resource with encryption disabled"
    fi
done

# Check for .tfvars with secrets
config_files -name "*.tfvars"
for tfvars in "${FOUND[@]}"; do
    if file_has "$tfvars" -iP '(?:password|secret|key|token)\s*='; then
        finding "CRITICAL" "IaC" "$tfvars" ".tfvars file contains credentials — should use vault"
    fi
done

# Check terraform state in repo
config_files -name "*.tfstate"
if [ "${#FOUND[@]}" -gt 0 ]; then
    finding "CRITICAL" "IaC" "*.tfstate" "Terraform state file in project — contains secrets, must be remote"
fi

# ═══════════════════════════════════════════════
# KUBERNETES
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── Kubernetes Configuration ──${NC}"

yaml_files_with 'kind:\s*(?:Deployment|Pod|DaemonSet|StatefulSet)'
for k8sfile in "${FOUND[@]}"; do
    scanning "$k8sfile"

    if file_has "$k8sfile" -G "privileged:\s*true"; then
        finding "CRITICAL" "K8s" "$k8sfile" "Privileged container"
    fi
    if ! file_has "$k8sfile" -G "runAsNonRoot:\s*true"; then
        finding "HIGH" "K8s" "$k8sfile" "Missing runAsNonRoot: true"
    fi
    if ! file_has "$k8sfile" -G "readOnlyRootFilesystem:\s*true"; then
        finding "MEDIUM" "K8s" "$k8sfile" "Missing readOnlyRootFilesystem: true"
    fi
    if file_has "$k8sfile" -G "hostPath:"; then
        finding "HIGH" "K8s" "$k8sfile" "hostPath volume mount — potential node escape"
    fi
    if file_has "$k8sfile" -G "hostNetwork:\s*true"; then
        finding "HIGH" "K8s" "$k8sfile" "hostNetwork enabled"
    fi
    if ! file_has "$k8sfile" -G "resources:"; then
        finding "LOW" "K8s" "$k8sfile" "No resource limits — DoS risk"
    fi
done

# Check for plaintext secrets in K8s manifests
yaml_files_with 'kind:\s*Secret'
for k8sfile in "${FOUND[@]}"; do
    finding "HIGH" "K8s" "$k8sfile" "Kubernetes Secret manifest — should use sealed-secrets or external-secrets"
done

# ═══════════════════════════════════════════════
# PACKAGE MANAGER CONFIGS
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── Package Manager Configuration ──${NC}"

# .npmrc with auth tokens
if [ -f "$PROJECT_ROOT/.npmrc" ]; then
    if file_has "$PROJECT_ROOT/.npmrc" -P '_authToken|_auth\s*='; then
        finding "CRITICAL" "Config" ".npmrc" "Auth token in .npmrc — use environment variable"
    fi
fi

# pip.conf with credentials
if [ -f "$PROJECT_ROOT/pip.conf" ]; then
    if file_has "$PROJECT_ROOT/pip.conf" -iP '(?:password|token)'; then
        finding "HIGH" "Config" "pip.conf" "Credentials in pip.conf"
    fi
fi

# ═══════════════════════════════════════════════
# CORS AND SECURITY HEADERS
# ═══════════════════════════════════════════════
echo -e "\n${CYAN}── Security Headers & CORS ──${NC}"

# Wide-open CORS
# The loop reads from a here-string, not a pipe: a "| while" runs in a subshell
# and its findings would never reach FINDING_COUNT.
search 10 "Access-Control-Allow-Origin.*\*|cors\(\s*\)|origin:\s*(?:true|\*|['\"]?\*)" \
    --include="*.js" --include="*.ts" --include="*.py" --exclude-dir=vendor
while IFS=: read -r file _; do
    [ -n "$file" ] || continue
    finding "HIGH" "CORS" "$file" "Unrestricted CORS — allows any origin"
done <<< "$RESULTS"

# ═══════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════
echo -e "\n=== Summary ==="
print_scan_status "No configuration issues detected."
if [ "$FINDING_COUNT" -gt 0 ]; then
    echo -e "${RED}Found $FINDING_COUNT configuration security issues.${NC}"
fi

exit_with_status
