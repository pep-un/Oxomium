#!/usr/bin/env bash
# Retry only the original artifact, never overwrite a conflicting version.
set -euo pipefail
image=docker.io/pepun/oxomium
immutable="$image:$VERSION"
authfile="${DOCKER_CONFIG:-$HOME/.docker}/config.json"
current_main() {
  [[ "$(gh api "repos/$GH_REPO/git/ref/heads/main" --jq .object.sha)" == "$GITHUB_SHA" ]]
}
inspect() {
  local tag=$1
  skopeo inspect --raw --authfile "$authfile" "docker://$tag"
}
push() {
  local tag=$1
  current_main || { echo "::error::Main advanced; manual recovery required."; exit 1; }
  skopeo copy --preserve-digests --retry-times 3 --authfile "$authfile" "oci:$RUNNER_TEMP/candidate/oci" "docker://$tag"
  [[ "sha256:$(inspect "$tag" | sha256sum | cut -d ' ' -f1)" == "$OCI_DIGEST" ]]
}
expected=("$immutable")
if [[ "$VERSION" != *-* ]]; then
  expected+=("$image:${VERSION%.*}" "$image:${VERSION%%.*}" "$image:latest")
fi
[[ "$(printf '%s\n' "${expected[@]}" | sort)" == "$(printf '%s\n' "$DOCKER_TAGS" | sort)" ]]
current_main
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
if inspect "$immutable" > "$scratch/manifest" 2>"$scratch/error"; then
  [[ "$(skopeo manifest-digest "$scratch/manifest")" == "$OCI_DIGEST" ]]
  [[ "$BUILD_ATTEMPT" -lt "$GITHUB_RUN_ATTEMPT" ]] || { echo "::error::Existing version: use the original failed run."; exit 1; }
else
  # Only an explicit registry manifest-not-found response permits a first push.
  grep -qi 'manifest unknown' "$scratch/error" || { cat "$scratch/error" >&2; exit 1; }
  push "$immutable"
fi
while IFS= read -r tag; do
  if [[ "$tag" != "$immutable" ]]; then push "$tag"; fi
done <<< "$DOCKER_TAGS"
printf 'Published OCI digest: `%s`\n' "$OCI_DIGEST" >> "$GITHUB_STEP_SUMMARY"
