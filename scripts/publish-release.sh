#!/usr/bin/env bash
# Same-run retry: verify the draft/release identity and exact asset bytes.
set -euo pipefail
cd assets
files=("$PREFIX.tar.gz" "$PREFIX.sbom.cdx.json" "$PREFIX-docker.sbom.cdx.json" "$PREFIX-trivy.json" SHA256SUMS)
[[ "$(wc -l < SHA256SUMS)" == 4 ]]
sha256sum --check SHA256SUMS
notes="Source SHA: $GITHUB_SHA
OCI digest: $OCI_DIGEST"
current_main() {
  [[ "$(gh api "repos/$GH_REPO/git/ref/heads/main" --jq .object.sha)" == "$GITHUB_SHA" ]]
}
current_main || { echo "::error::Main advanced; manual recovery required."; exit 1; }
# List with pagination so network/API errors never mean 'absent'.
release="$(gh api --paginate "repos/$GH_REPO/releases" | jq -s --arg tag "$RELEASE_TAG" 'add | map(select(.tag_name == $tag))')"
if jq -e 'length == 0' <<< "$release" >/dev/null; then
  args=(--draft --target "$GITHUB_SHA" --title "$RELEASE_TAG" --generate-notes --notes "$notes")
  if [[ "$RELEASE_TAG" == *-* ]]; then args+=(--prerelease); fi
  gh release create "$RELEASE_TAG" "${args[@]}"
fi
metadata="$(gh release view "$RELEASE_TAG" --json isDraft,isPrerelease,targetCommitish,body,assets)"
jq -e --arg sha "$GITHUB_SHA" --arg notes "$notes" '(.isDraft == false or .targetCommitish == $sha) and (.body | contains($notes))' <<< "$metadata"
prerelease=false
if [[ "$RELEASE_TAG" == *-* ]]; then prerelease=true; fi
jq -e --argjson prerelease "$prerelease" '.isPrerelease == $prerelease' <<< "$metadata"
expected="$(printf '%s\n' "${files[@]}" | jq -R . | jq -s 'sort')"
jq -e --argjson expected "$expected" '([.assets[].name] - $expected | length) == 0' <<< "$metadata"
remote=$(mktemp -d)
trap 'rm -rf "$remote"' EXIT
if jq -e '.assets | length > 0' <<< "$metadata" >/dev/null; then
  gh release download "$RELEASE_TAG" --dir "$remote" --pattern '*'
  for file in "$remote"/*; do cmp -- "${file##*/}" "$file"; done
fi
for file in "${files[@]}"; do
  if [[ ! -f "$remote/$file" ]]; then
    jq -e '.isDraft' <<< "$metadata"
    current_main
    gh release upload "$RELEASE_TAG" "$file"
    gh release download "$RELEASE_TAG" --dir "$remote" --pattern "$file"
    cmp -- "$file" "$remote/$file"
  fi
done
gh release view "$RELEASE_TAG" --json assets | jq -e --argjson expected "$expected" '([.assets[].name] | sort) == $expected'
current_main
if jq -e '.isDraft' <<< "$metadata" >/dev/null; then
  gh api "repos/$GH_REPO/git/matching-refs/tags/$RELEASE_TAG" | jq -e --arg ref "refs/tags/$RELEASE_TAG" 'all(.[]; .ref != $ref)'
  gh release edit "$RELEASE_TAG" --draft=false
fi
# The Git tag must resolve to the exact candidate revision.
git_tag="$(gh api "repos/$GH_REPO/commits/$RELEASE_TAG" --jq .sha)"
[[ "$git_tag" == "$GITHUB_SHA" ]]
published_at="$(gh release view "$RELEASE_TAG" --json isDraft,publishedAt --jq 'select(.isDraft == false) | .publishedAt')"
[[ "$published_at" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]]
echo "published_at=$published_at" >> "$GITHUB_OUTPUT"
