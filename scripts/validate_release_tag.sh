#!/usr/bin/env bash
# Strict Docker-tag-compatible version, including historic two-component tags.
set -euo pipefail
tag="${1:-}"
[[ $# == 1 && ${#tag} -le 128 ]] || { echo 'Invalid release tag' >&2; exit 1; }
pattern='^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)(-([0-9A-Za-z-]+)(\.[0-9A-Za-z-]+)*)?)?$'
[[ "$tag" =~ $pattern ]] || { echo 'Invalid release tag' >&2; exit 1; }
if [[ "$tag" == *-* ]]; then
    IFS=. read -r -a identifiers <<< "${tag#*-}"
    for part in "${identifiers[@]}"; do
        [[ ! "$part" =~ ^0[0-9]+$ ]] || { echo 'Invalid numeric prerelease identifier' >&2; exit 1; }
    done
fi
