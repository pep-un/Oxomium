#!/bin/bash
# Root-owned forced command, running as the dedicated non-root SSH identity.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ "$(id -un)" == oxomium-demo && "$EUID" != 0 ]] || exit 1
request="${SSH_ORIGINAL_COMMAND:-}"
pattern='^trigger (docker\.io/pepun/oxomium@sha256:[0-9a-f]{64}) ([0-9a-f]{40}) ([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)$'
[[ "$request" =~ $pattern ]] || { echo 'Invalid demo trigger request' >&2; exit 1; }
exec /opt/oxomium-demo/rebuild-demo.sh release "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}"
