#!/usr/bin/env bash
set -euo pipefail
files=$(mktemp)
trap 'rm -f "$files"' EXIT
git diff --no-renames --name-only -z "$1" "$2" > "$files"
docker='^(Dockerfile$|\.dockerignore$|compose\.ya?ml$|\.env\.example$|docker/|deploy/|conformity/demo\.py$|conformity/management/commands/(initialize_demo|smoke_demo|loadframeworks|tagframeworks|describeframeworks)\.py$|conformity/fixtures/|oxomium/(settings|urls)\.py$|\.github/workflows/(ci-main|ci-pull-request|validate-pr|validate-develop|deploy-demo|release)\.yml$|\.github/actions/|scripts/(detect-validation-changes|test-validation-changes|validate_release_tag|validate-oci|publish-oci|publish-release)\.sh$)'
oci='^(Dockerfile|\.dockerignore|requirements\.txt|docker/|\.github/workflows/(release|docker-publish|validate-pr|publish-dev-image|ci-pull-request|validate-develop)\.yml$|\.github/actions/|scripts/(detect-validation-changes|test-validation-changes|validate-oci|publish-oci|publish-release)\.sh$)'
for check in docker oci; do
  enabled=false
  if grep -zaEq "${!check}" "$files"; then enabled=true; fi
  echo "$check=$enabled" >> "$GITHUB_OUTPUT"
  printf '%s checks: %s (relevant paths %s)\n\n' "$check" "$enabled" "$([ "$enabled" = true ] && echo changed || echo unchanged)" >> "$GITHUB_STEP_SUMMARY"
done
