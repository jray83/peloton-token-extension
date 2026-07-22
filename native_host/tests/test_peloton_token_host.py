"""Tests for the Peloton native messaging host.

Covers the four units of peloton_token_host.py:
  * read_message / send_message  — native-messaging length-prefix framing
  * write_to_keychain            — add-then-update fallback
  * run_setup_script             — optional post-write hook
  * main                         — end-to-end request handling + error paths
"""
import io
import json
import struct
import subprocess

import pytest


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _frame(payload: dict) -> bytes:
    """Encode a dict the way a Chrome native-messaging client would."""
    body = json.dumps(payload).encode("utf-8")
    return struct.pack("<I", len(body)) + body


class _FakeStdin:
    """Minimal stand-in for sys.stdin with a .buffer that reads bytes."""

    def __init__(self, data: bytes):
        self.buffer = io.BytesIO(data)


class _FakeStdout:
    def __init__(self):
        self.buffer = io.BytesIO()


class _CompletedProc:
    def __init__(self, returncode=0, stderr=b""):
        self.returncode = returncode
        self.stderr = stderr


# --------------------------------------------------------------------------
# read_message
# --------------------------------------------------------------------------
def test_read_message_parses_framed_payload(host, monkeypatch):
    monkeypatch.setattr(host.sys, "stdin", _FakeStdin(_frame({"token": "abc123"})))
    assert host.read_message() == {"token": "abc123"}


def test_read_message_exits_on_truncated_length_prefix(host, monkeypatch):
    # Fewer than 4 bytes means the stream is closing — host should exit cleanly.
    monkeypatch.setattr(host.sys, "stdin", _FakeStdin(b"\x01\x02"))
    with pytest.raises(SystemExit) as exc:
        host.read_message()
    assert exc.value.code == 0


def test_read_message_raises_on_invalid_json(host, monkeypatch):
    bad = struct.pack("<I", 5) + b"not{}"
    monkeypatch.setattr(host.sys, "stdin", _FakeStdin(bad))
    with pytest.raises(json.JSONDecodeError):
        host.read_message()


# --------------------------------------------------------------------------
# send_message
# --------------------------------------------------------------------------
def test_send_message_writes_length_prefixed_json(host, monkeypatch):
    out = _FakeStdout()
    monkeypatch.setattr(host.sys, "stdout", out)

    host.send_message({"success": True, "message": "ok"})

    raw = out.buffer.getvalue()
    length = struct.unpack("<I", raw[:4])[0]
    body = raw[4:]
    assert length == len(body)
    assert json.loads(body.decode("utf-8")) == {"success": True, "message": "ok"}


def test_send_then_read_roundtrips(host, monkeypatch):
    out = _FakeStdout()
    monkeypatch.setattr(host.sys, "stdout", out)
    payload = {"token": "roundtrip", "nested": [1, 2, 3]}
    host.send_message(payload)

    monkeypatch.setattr(host.sys, "stdin", _FakeStdin(out.buffer.getvalue()))
    assert host.read_message() == payload


# --------------------------------------------------------------------------
# write_to_keychain
# --------------------------------------------------------------------------
def test_write_to_keychain_add_succeeds_no_update(host, monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return _CompletedProc(returncode=0)

    monkeypatch.setattr(host.subprocess, "run", fake_run)
    host.write_to_keychain("tok")

    assert len(calls) == 1
    assert "-U" not in calls[0]
    assert calls[0][:2] == ["security", "add-generic-password"]


def test_write_to_keychain_falls_back_to_update(host, monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        # First (add) fails → item exists; second (update) succeeds.
        return _CompletedProc(returncode=0 if "-U" in cmd else 1)

    monkeypatch.setattr(host.subprocess, "run", fake_run)
    host.write_to_keychain("tok")

    assert len(calls) == 2
    assert "-U" in calls[1]
    # The token value is passed after -w on both attempts.
    assert "tok" in calls[1]


def test_write_to_keychain_update_failure_propagates(host, monkeypatch):
    def fake_run(cmd, **kwargs):
        if "-U" in cmd and kwargs.get("check"):
            raise subprocess.CalledProcessError(1, cmd, stderr=b"denied")
        return _CompletedProc(returncode=1)

    monkeypatch.setattr(host.subprocess, "run", fake_run)
    with pytest.raises(subprocess.CalledProcessError):
        host.write_to_keychain("tok")


# --------------------------------------------------------------------------
# run_setup_script
# --------------------------------------------------------------------------
def test_run_setup_script_noop_when_absent(host, monkeypatch):
    monkeypatch.setattr(host.os.path, "isfile", lambda p: False)
    ran = []
    monkeypatch.setattr(host.subprocess, "run", lambda *a, **k: ran.append(a))
    host.run_setup_script("tok")
    assert ran == []


def test_run_setup_script_passes_token_via_env(host, monkeypatch):
    monkeypatch.setattr(host.os.path, "isfile", lambda p: True)
    captured = {}

    def fake_run(cmd, env=None, **kwargs):
        captured["cmd"] = cmd
        captured["env"] = env
        return _CompletedProc(returncode=0)

    monkeypatch.setattr(host.subprocess, "run", fake_run)
    host.run_setup_script("secret-token")

    assert captured["env"]["PELOTON_BEARER_TOKEN"] == "secret-token"
    assert captured["cmd"][0] == host.sys.executable


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
@pytest.fixture
def capture_sent(host, monkeypatch):
    """Capture whatever main() passes to send_message."""
    sent = []
    monkeypatch.setattr(host, "send_message", lambda payload: sent.append(payload))
    return sent


def test_main_happy_path(host, monkeypatch, capture_sent):
    monkeypatch.setattr(host, "read_message", lambda: {"token": "abc"})
    monkeypatch.setattr(host, "write_to_keychain", lambda t: None)
    monkeypatch.setattr(host, "run_setup_script", lambda t: None)

    host.main()

    assert capture_sent[-1]["success"] is True
    assert "Keychain" in capture_sent[-1]["message"]


def test_main_read_failure(host, monkeypatch, capture_sent):
    def boom():
        raise ValueError("stream broke")

    monkeypatch.setattr(host, "read_message", boom)
    host.main()

    assert capture_sent[-1]["success"] is False
    assert "Failed to read message" in capture_sent[-1]["error"]


@pytest.mark.parametrize("msg", [{}, {"token": ""}, {"token": "   "}])
def test_main_missing_or_empty_token(host, monkeypatch, capture_sent, msg):
    monkeypatch.setattr(host, "read_message", lambda: msg)
    host.main()

    assert capture_sent[-1]["success"] is False
    assert capture_sent[-1]["error"] == "No token in message"


def test_main_keychain_failure(host, monkeypatch, capture_sent):
    monkeypatch.setattr(host, "read_message", lambda: {"token": "abc"})

    def fail(_t):
        raise subprocess.CalledProcessError(1, ["security"], stderr=b"nope")

    monkeypatch.setattr(host, "write_to_keychain", fail)
    host.main()

    assert capture_sent[-1]["success"] is False
    assert "Keychain write failed" in capture_sent[-1]["error"]
    assert "nope" in capture_sent[-1]["error"]


def test_main_setup_script_failure(host, monkeypatch, capture_sent):
    monkeypatch.setattr(host, "read_message", lambda: {"token": "abc"})
    monkeypatch.setattr(host, "write_to_keychain", lambda t: None)

    def fail(_t):
        raise subprocess.CalledProcessError(1, ["python"], stderr=b"setup boom")

    monkeypatch.setattr(host, "run_setup_script", fail)
    host.main()

    assert capture_sent[-1]["success"] is False
    assert "setup_credentials.py failed" in capture_sent[-1]["error"]
    assert "setup boom" in capture_sent[-1]["error"]
