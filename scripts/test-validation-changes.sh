#!/usr/bin/env bash
# Local, isolated regression test of the two PR path filters.
set -euo pipefail
filter="$(cd "$(dirname "$0")" && pwd)/detect-validation-changes.sh"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
git init -q
git config user.name test
git config user.email test@example.invalid
git commit -qm base --allow-empty
base=$(git rev-parse HEAD)
export GITHUB_OUTPUT="$tmp/output" GITHUB_STEP_SUMMARY="$tmp/summary"
check() {
  local path=$1 expected=$2
  git reset -q --hard "$base"
  mkdir -p "$(dirname "$path")"
  printf 'test\n' > "$path"
  git add -- "$path"
  git commit -qm check
  : > "$GITHUB_OUTPUT"
  bash "$filter" "$base" HEAD
  diff -u <(printf '%s\n' "$expected") "$GITHUB_OUTPUT"
}
check docs/example.md $'docker=false\noci=false'
check compose.yaml $'docker=true\noci=false'
check requirements.txt $'docker=false\noci=true'
check Dockerfile $'docker=true\noci=true'
check .github/actions/build-oci/action.yml $'docker=true\noci=true'
check $'docker/line\nbreak' $'docker=true\noci=true'
echo 'All six path filter cases passed.'
