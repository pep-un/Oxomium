"""Unit tests for the restricted deployment request transport."""
import importlib.util
from pathlib import Path
import socket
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
