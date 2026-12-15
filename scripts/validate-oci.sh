#!/usr/bin/env bash
set -euo pipefail
candidate=$1
expected=$2
[[ "$(cat "$candidate/revision")" == "$(git rev-parse HEAD)" ]]
cmp VERSION "$candidate/version"
manifest=$(mktemp)
trap 'rm -f "$manifest"' EXIT
skopeo inspect --raw "oci:$candidate/oci" > "$manifest"
digest="$(skopeo manifest-digest "$manifest")"
[[ -z "$expected" || "$expected" == "$digest" ]]
jq -e '.mediaType == "application/vnd.oci.image.manifest.v1+json"
  and .config.mediaType == "application/vnd.oci.image.config.v1+json"
  and (.layers | length > 0)
  and all(.layers[]; .mediaType | startswith("application/vnd.oci.image.layer."))
  and all(.config, .layers[]; .digest | test("^sha256:[0-9a-f]{64}$"))' "$manifest"
(cd "$candidate/oci/blobs/sha256"; jq -r '.config.digest, .layers[].digest' "$manifest" |
  sed -E 's/^sha256:([0-9a-f]{64})$/\1  \1/' | sha256sum --check)
echo "digest=$digest" >> "$GITHUB_OUTPUT"
printf 'Source: `%s`\n\nOCI digest: `%s`\n' "$(git rev-parse HEAD)" "$digest" >> "$GITHUB_STEP_SUMMARY"
