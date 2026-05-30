#!/usr/bin/env python3.12
"""
Native messaging host for the Peloton Token Refresher Chrome extension.
Receives a Bearer token from the extension and stores it in the macOS Keychain
under service=peloton-mcp, account=bearer_token.

Optionally also runs setup_credentials.py if it exists alongside this script.
"""

import json
import os
import struct
import subprocess
import sys

KEYCHAIN_SERVICE = "peloton-mcp"
KEYCHAIN_ACCOUNT = "bearer_token"
SETUP_SCRIPT = os.path.join(os.path.dirname(__file__), "setup_credentials.py")


def read_message() -> dict:
    raw_len = sys.stdin.buffer.read(4)
    if len(raw_len) < 4:
        sys.exit(0)
    msg_len = struct.unpack("<I", raw_len)[0]
    raw_msg = sys.stdin.buffer.read(msg_len)
    return json.loads(raw_msg.decode("utf-8"))


def send_message(payload: dict) -> None:
    encoded = json.dumps(payload).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(encoded)))
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


def write_to_keychain(token: str) -> None:
    """
    Write (or update) the token in the macOS Keychain using the `security` CLI.
    Tries to add first; if it already exists, updates it.
    """
    add_cmd = [
        "security", "add-generic-password",
        "-s", KEYCHAIN_SERVICE,
        "-a", KEYCHAIN_ACCOUNT,
        "-w", token,
    ]
    result = subprocess.run(add_cmd, capture_output=True)

    if result.returncode != 0:
        # Item already exists — update it
        update_cmd = [
            "security", "add-generic-password",
            "-s", KEYCHAIN_SERVICE,
            "-a", KEYCHAIN_ACCOUNT,
            "-w", token,
            "-U",  # update flag
        ]
        subprocess.run(update_cmd, capture_output=True, check=True)


def run_setup_script(token: str) -> None:
    """Run setup_credentials.py if present, passing token via env var."""
    if not os.path.isfile(SETUP_SCRIPT):
        return
    env = os.environ.copy()
    env["PELOTON_BEARER_TOKEN"] = token
    subprocess.run(
        [sys.executable, SETUP_SCRIPT],
        env=env,
        capture_output=True,
        check=True,
    )


def main() -> None:
    try:
        msg = read_message()
    except Exception as e:
        send_message({"success": False, "error": f"Failed to read message: {e}"})
        return

    token = msg.get("token", "").strip()
    if not token:
        send_message({"success": False, "error": "No token in message"})
        return

    try:
        write_to_keychain(token)
    except subprocess.CalledProcessError as e:
        send_message({"success": False, "error": f"Keychain write failed: {e.stderr.decode()}"})
        return

    try:
        run_setup_script(token)
    except subprocess.CalledProcessError as e:
        send_message({
            "success": False,
            "error": f"setup_credentials.py failed: {e.stderr.decode()}",
        })
        return

    send_message({"success": True, "message": "Token saved to Keychain (peloton-mcp / bearer_token)"})


if __name__ == "__main__":
    main()
