#!/bin/bash
# Root-owned sudo target; accepts only one release request on stdin.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $# == 0 ]] || exit 1
IFS= read -r request || exit 1
pattern='^release (docker\.io/pepun/oxomium@sha256:[0-9a-f]{64}) ([0-9a-f]{40}) ([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)$'
[[ "$request" =~ $pattern ]] || { echo 'Invalid demo release request' >&2; exit 1; }
image="${BASH_REMATCH[1]}"
revision="${BASH_REMATCH[2]}"
published="${BASH_REMATCH[3]}"
exec /opt/oxomium-demo/rebuild-demo.sh release "$image" "$revision" "$published"
