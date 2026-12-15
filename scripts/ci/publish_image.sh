#!/usr/bin/env bash
# Publish the already-verified OCI layout, immutable tag first.
set -euo pipefail
layout="$RUNNER_TEMP/validated-oci"
authfile="${DOCKER_CONFIG:-$HOME/.docker}/config.json"
existing="$(python3 -m scripts.ci.release_policy before-push --version "$VERSION" --digest "$OCI_DIGEST" --checksum "$ASSET_CHECKSUM")"
tags="$(python3 -m scripts.ci.release_policy tags --version "$VERSION")"
while IFS= read -r tag; do
  python3 -m scripts.ci.release_policy fresh
  target="docker.io/pepun/oxomium:$tag"
  if [[ "$tag" != "$VERSION" || "$existing" == absent ]]; then
    skopeo copy --preserve-digests --authfile "$authfile" "oci:$layout" "docker://$target"
  fi
  remote="sha256:$(skopeo inspect --raw --authfile "$authfile" "docker://$target" | sha256sum | cut -d ' ' -f1)"
  [[ "$remote" == "$OCI_DIGEST" ]] || { echo "::error::Registry manifest digest mismatch for $target"; exit 1; }
  printf 'Verified %s @ %s\n' "$target" "$remote" >> "$GITHUB_STEP_SUMMARY"
done <<< "$tags"
printf 'digest=%s\n' "$OCI_DIGEST" >> "$GITHUB_OUTPUT"
