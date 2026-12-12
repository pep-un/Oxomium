#!/bin/bash
# Installed root-owned at /usr/local/libexec/oxomium-demo-ssh.
# This is a forced command for the unprivileged SSH deployment account.
set -euo pipefail
command="${SSH_ORIGINAL_COMMAND:-}"
[[ -n "$command" && "$command" != *$'\n'* && "$command" != *$'\r'* ]] || exit 1
printf '%s\n' "$command" | /usr/bin/sudo -n /usr/local/libexec/oxomium-demo-dispatch
