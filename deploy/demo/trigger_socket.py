#!/usr/bin/env python3
"""Restricted synchronous SSH-to-systemd deployment transport.

Install as a root-owned file. The SSH account uses client mode; only the
socket-activated service running as the existing rootless owner uses server
mode. Neither mode accepts paths, shell commands or caller-defined options.
"""
import os
import pwd
import re
import socket
import struct
import subprocess
import sys
import time

SOCKET_PATH = "/run/oxomium-demo/deploy.sock"
REBUILD = "/opt/docker/rootless/oxomium-demo/scripts/rebuild-demo.sh"
REQUEST_LIMIT = 256
REQUEST = re.compile(
    rb"trigger (docker\.io/pepun/oxomium@sha256:[0-9a-f]{64}) "
    rb"([0-9a-f]{40}) ([0-9]{4}-[0-9]{2}-[0-9]{2}T"
    rb"[0-9]{2}:[0-9]{2}:[0-9]{2}Z)"
)


def parse_request(data):
    """Return only the three fixed, validated arguments."""
    match = REQUEST.fullmatch(data)
    if not match:
        raise ValueError("Invalid demo trigger request")
    return [part.decode("ascii") for part in match.groups()]


def read_bounded(connection, limit, deadline=None):
    """Read exactly one EOF-terminated message with a strict size bound."""
    data = bytearray()
    while len(data) <= limit:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Demo request timed out")
            connection.settimeout(remaining)
        chunk = connection.recv(limit + 1 - len(data))
        if not chunk:
            return bytes(data)
        data.extend(chunk)
    raise ValueError("Oversized demo message")


def client():
    if os.getuid() != pwd.getpwnam("oxomium-demo").pw_uid:
        raise PermissionError("Unexpected SSH identity")
    request = os.environ.get("SSH_ORIGINAL_COMMAND", "").encode("utf-8")
    parse_request(request)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(1860)
        connection.connect(SOCKET_PATH)
        connection.sendall(request)
        connection.shutdown(socket.SHUT_WR)
        response = read_bounded(connection, 4)
    if not re.fullmatch(rb"(0|[1-9][0-9]{0,2})\n", response):
        raise ValueError("Invalid deployment response")
    status = int(response)
    if status > 255:
        raise ValueError("Invalid deployment status")
    print("Demo deployment succeeded" if status == 0 else "Demo deployment failed")
    return status


def server():
    if os.getuid() != pwd.getpwnam("docker-rootless").pw_uid:
        raise PermissionError("Unexpected runtime identity")
    with socket.socket(fileno=os.dup(0)) as connection:
        connection.settimeout(5)
        status = 1
        try:
            credentials = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                                struct.calcsize("3i"))
            _, uid, _ = struct.unpack("3i", credentials)
            if uid != pwd.getpwnam("oxomium-demo").pw_uid:
                raise PermissionError("Unexpected trigger peer")
            arguments = parse_request(read_bounded(connection, REQUEST_LIMIT, time.monotonic() + 5))
            # Never pass request text to a shell. Keep operational logs in the journal.
            result = subprocess.run([REBUILD, "release", *arguments], check=False,
                                    stdin=subprocess.DEVNULL, stdout=sys.stderr,
                                    stderr=sys.stderr)
            status = result.returncode if 0 <= result.returncode <= 255 else 1
        except (OSError, ValueError):
            print("Demo request rejected or execution failed", file=sys.stderr)
        connection.sendall(f"{status}\n".encode("ascii"))
        return status


def main():
    try:
        if sys.argv[1:] == ["client"]:
            return client()
        if sys.argv[1:] == ["server"]:
            return server()
        return 1
    except (OSError, ValueError, KeyError):
        print("Demo trigger unavailable or rejected", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
