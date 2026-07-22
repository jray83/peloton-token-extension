"""Tests for install.sh — the native-messaging-host installer.

The script is driven as a black box via subprocess in a throwaway working
directory, so it never touches the real repo tree or the developer's
`$HOME`. To keep the `python3.12` presence check deterministic regardless of
what is installed on the host/CI runner, tests run with a *controlled* PATH
containing only the coreutils the script needs, plus (optionally) a fake
`python3.12` stub.
"""
import os
import pathlib
import shutil
import subprocess

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
_BASH = shutil.which("bash")

# External commands install.sh invokes (everything else is a bash builtin).
_REQUIRED_TOOLS = ["dirname", "chmod", "head", "grep", "mkdir", "sed"]

pytestmark = pytest.mark.skipif(_BASH is None, reason="bash not available")


def _make_controlled_bin(tmp_path, *, with_python312: bool):
    """Build a bin dir with just the tools the script needs on PATH."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in _REQUIRED_TOOLS:
        real = shutil.which(tool)
        if real is None:
            pytest.skip(f"required tool not found: {tool}")
        os.symlink(real, bindir / tool)
    if with_python312:
        stub = bindir / "python3.12"
        stub.write_text("#!/bin/sh\nexit 0\n")
        stub.chmod(0o755)
    return bindir


def _staged_repo(tmp_path):
    """Copy install.sh + native_host/ into an isolated workdir."""
    work = tmp_path / "repo"
    (work / "native_host").mkdir(parents=True)
    shutil.copy(_REPO_ROOT / "install.sh", work / "install.sh")
    shutil.copy(
        _REPO_ROOT / "native_host" / "peloton_token_host.py",
        work / "native_host" / "peloton_token_host.py",
    )
    shutil.copy(
        _REPO_ROOT / "native_host" / "com.peloton.tokenhost.json",
        work / "native_host" / "com.peloton.tokenhost.json",
    )
    return work


def _run_install(work, bindir, home, *args):
    return subprocess.run(
        [_BASH, str(work / "install.sh"), *args],
        capture_output=True,
        text=True,
        env={"PATH": str(bindir), "HOME": str(home)},
    )


def test_missing_extension_id_prints_usage(tmp_path):
    work = _staged_repo(tmp_path)
    bindir = _make_controlled_bin(tmp_path, with_python312=True)
    home = tmp_path / "home"
    home.mkdir()

    result = _run_install(work, bindir, home)  # no extension id

    assert result.returncode == 1
    assert "Usage:" in result.stdout


def test_errors_when_python312_missing(tmp_path):
    work = _staged_repo(tmp_path)
    bindir = _make_controlled_bin(tmp_path, with_python312=False)
    home = tmp_path / "home"
    home.mkdir()

    result = _run_install(work, bindir, home, "myextensionid")

    assert result.returncode == 1
    assert "python3.12 not found" in (result.stdout + result.stderr)


def test_happy_path_writes_substituted_manifest(tmp_path):
    work = _staged_repo(tmp_path)
    bindir = _make_controlled_bin(tmp_path, with_python312=True)
    home = tmp_path / "home"
    home.mkdir()
    ext_id = "abcdefghijklmnop"

    result = _run_install(work, bindir, home, ext_id)

    assert result.returncode == 0, result.stderr

    dest = (
        home
        / "Library"
        / "Application Support"
        / "Google"
        / "Chrome"
        / "NativeMessagingHosts"
        / "com.peloton.tokenhost.json"
    )
    assert dest.is_file()

    content = dest.read_text()
    # Placeholders are fully substituted.
    assert "__EXTENSION_ID__" not in content
    assert "__INSTALL_PATH__" not in content
    # Real values are present.
    assert f"chrome-extension://{ext_id}/" in content
    assert str(work / "native_host" / "peloton_token_host.py") in content


def test_happy_path_marks_host_script_executable(tmp_path):
    work = _staged_repo(tmp_path)
    bindir = _make_controlled_bin(tmp_path, with_python312=True)
    home = tmp_path / "home"
    home.mkdir()

    host_script = work / "native_host" / "peloton_token_host.py"
    host_script.chmod(0o644)  # start non-executable

    result = _run_install(work, bindir, home, "extid")

    assert result.returncode == 0, result.stderr
    assert os.access(host_script, os.X_OK)
