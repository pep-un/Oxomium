#!/bin/bash
# Forced command. No direct Docker access or invocation of the rebuild script.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
exec /usr/bin/python3 -I /usr/local/libexec/oxomium-demo/trigger_socket.py client
