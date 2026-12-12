"""Unit tests for the restricted deployment request transport."""
import importlib.util
from pathlib import Path
import socket
import struct
import os
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
import unittest

SPEC = importlib.util.spec_from_file_location(
    "trigger_socket", Path(__file__).resolve().parents[1] / "trigger_socket.py"
)
TRIGGER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TRIGGER)
IMAGE = b"docker.io/pepun/oxomium@sha256:" + b"a" * 64
REVISION = b"b" * 40
PUBLISHED = b"2026-12-12T20:00:00Z"
VALID = b"trigger " + b" ".join((IMAGE, REVISION, PUBLISHED))


class TriggerSocketTests(unittest.TestCase):
    def test_exact_request(self):
        self.assertEqual(TRIGGER.parse_request(VALID),
                         [part.decode("ascii") for part in (IMAGE, REVISION, PUBLISHED)])

    def test_invalid_requests(self):
        for request in (
            b"", b"bash", b"nightly", b"recover " + VALID, VALID + b"\n",
            VALID + b"; id", VALID + b"\x00", VALID + b" extra",
            VALID.replace(b"pepun", b"other"), VALID.replace(b"sha256:", b"latest:"),
            VALID.replace(REVISION, b"b" * 39), VALID.replace(b"trigger ", b"trigger  "),
        ):
            with self.subTest(request=request), self.assertRaises(ValueError):
                TRIGGER.parse_request(request)

    def test_eof_framing(self):
        client, server = socket.socketpair()
        with client, server:
            client.sendall(VALID)
            client.shutdown(socket.SHUT_WR)
            self.assertEqual(TRIGGER.read_bounded(server, 256), VALID)

    def test_oversized_message(self):
        client, server = socket.socketpair()
        with client, server:
            client.sendall(b"x" * 257)
            client.shutdown(socket.SHUT_WR)
            with self.assertRaises(ValueError):
                TRIGGER.read_bounded(server, 256)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.accounts = {"oxomium-demo": 1003, "docker-rootless": 1002}
        lookup = patch.object(TRIGGER.pwd, "getpwnam",
                              side_effect=lambda name: SimpleNamespace(pw_uid=self.accounts[name]))
        lookup.start()
        self.addCleanup(lookup.stop)

    def test_deadline_is_enforced(self):
        with patch.object(TRIGGER.time, "monotonic", return_value=6):
            with self.assertRaises(TimeoutError):
                TRIGGER.read_bounded(MagicMock(), 256, deadline=5)

    def test_client_propagates_status_and_sends_only_validated_request(self):
        for response, expected in ((b"0\n", 0), (b"23\n", 23), (b"255\n", 255)):
            with self.subTest(response=response):
                connection = MagicMock()
                connection.__enter__.return_value = connection
                connection.recv.side_effect = [response, b""]
                with patch.object(TRIGGER.os, "getuid", return_value=1003), \
                     patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": VALID.decode()}), \
                     patch.object(TRIGGER.socket, "socket", return_value=connection), \
                     patch("builtins.print"):
                    self.assertEqual(TRIGGER.client(), expected)
                connection.connect.assert_called_once_with(TRIGGER.SOCKET_PATH)
                connection.sendall.assert_called_once_with(VALID)
                connection.shutdown.assert_called_once_with(socket.SHUT_WR)

    def test_client_rejects_bad_response(self):
        for response in (b"256\n", b"01\n", b"bad\n", b""):
            with self.subTest(response=response):
                connection = MagicMock()
                connection.__enter__.return_value = connection
                connection.recv.side_effect = [response, b""]
                with patch.object(TRIGGER.os, "getuid", return_value=1003), \
                     patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": VALID.decode()}), \
                     patch.object(TRIGGER.socket, "socket", return_value=connection):
                    with self.assertRaises(ValueError):
                        TRIGGER.client()

    def test_wrong_local_identity(self):
        with patch.object(TRIGGER.os, "getuid", return_value=0):
            for function in (TRIGGER.client, TRIGGER.server):
                with self.assertRaises(PermissionError):
                    function()

    def test_server_checks_peer_and_returns_subprocess_status(self):
        for uid, request, code, expected, called in (
            (1003, VALID, 0, 0, True),
            (1003, VALID, 23, 23, True),
            (1003, VALID, -9, 1, True),
            (1004, VALID, 0, 1, False),
            (1003, b"invalid", 0, 1, False),
        ):
            with self.subTest(uid=uid, request=request, code=code):
                connection = MagicMock()
                connection.__enter__.return_value = connection
                connection.getsockopt.return_value = struct.pack("3i", 123, uid, uid)
                connection.recv.side_effect = [request, b""]
                with patch.object(TRIGGER.os, "getuid", return_value=1002), \
                     patch.object(TRIGGER.os, "dup", return_value=99), \
                     patch.object(TRIGGER.socket, "socket", return_value=connection), \
                     patch.object(TRIGGER.subprocess, "run", return_value=SimpleNamespace(returncode=code)) as run, \
                     patch("builtins.print"):
                    self.assertEqual(TRIGGER.server(), expected)
                connection.sendall.assert_called_once_with(f"{expected}\n".encode())
                if called:
                    run.assert_called_once()
                    self.assertEqual(run.call_args.args[0],
                                     [TRIGGER.REBUILD, "release", *TRIGGER.parse_request(VALID)])
                    self.assertNotIn("shell", run.call_args.kwargs)
                else:
                    run.assert_not_called()

    def test_main_dispatch_and_fail_closed(self):
        for mode in ("client", "server"):
            with patch.object(TRIGGER.sys, "argv", ["trigger_socket.py", mode]), \
                 patch.object(TRIGGER, mode, return_value=23):
                self.assertEqual(TRIGGER.main(), 23)
            with patch.object(TRIGGER.sys, "argv", ["trigger_socket.py", mode]), \
                 patch.object(TRIGGER, mode, side_effect=OSError), patch("builtins.print"):
                self.assertEqual(TRIGGER.main(), 1)
        with patch.object(TRIGGER.sys, "argv", ["trigger_socket.py", "other"]):
            self.assertEqual(TRIGGER.main(), 1)
