#!/usr/bin/env bash
# Installs the Peloton Token Refresher native messaging host for Chrome.
# Usage: ./install.sh <your-extension-id>
#
# Find your extension ID in chrome://extensions after loading the unpacked extension.

set -euo pipefail

EXTENSION_ID="${1:-}"
if [[ -z "$EXTENSION_ID" ]]; then
  echo "Usage: $0 <extension-id>"
  echo ""
  echo "Load the extension in Chrome (chrome://extensions > Load unpacked),"
  echo "then copy the ID shown there and pass it as the argument."
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST_SCRIPT="$SCRIPT_DIR/native_host/peloton_token_host.py"
HOST_MANIFEST_TEMPLATE="$SCRIPT_DIR/native_host/com.peloton.tokenhost.json"
HOST_MANIFEST_DEST="$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts/com.peloton.tokenhost.json"

# Make sure Python 3.12 is available
if ! command -v python3.12 &>/dev/null; then
  echo "ERROR: python3.12 not found in PATH. Install it and retry."
  exit 1
fi

# Make host script executable
chmod +x "$HOST_SCRIPT"

# Add shebang sanity check
head -1 "$HOST_SCRIPT" | grep -q "python3.12" || {
  echo "WARNING: $HOST_SCRIPT shebang doesn't reference python3.12 — check the file."
}

# Write the NativeMessagingHosts manifest with real values substituted
mkdir -p "$(dirname "$HOST_MANIFEST_DEST")"
sed \
  -e "s|__INSTALL_PATH__|$HOST_SCRIPT|g" \
  -e "s|__EXTENSION_ID__|$EXTENSION_ID|g" \
  "$HOST_MANIFEST_TEMPLATE" \
  > "$HOST_MANIFEST_DEST"

echo "✓ Native messaging host manifest written to:"
echo "  $HOST_MANIFEST_DEST"
echo ""
echo "✓ Host script: $HOST_SCRIPT"
echo ""
echo "Restart Chrome, then browse to app.onepeloton.com."
echo "The extension will capture the Bearer token automatically and store it in Keychain."
