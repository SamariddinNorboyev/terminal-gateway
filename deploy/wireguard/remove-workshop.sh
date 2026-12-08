#!/usr/bin/env bash
# Cuts one workshop off at once (e.g. a stolen laptop):  sudo ./remove-workshop.sh <laptop public key>
set -euo pipefail
KEY="${1:-}"
CONF=/etc/wireguard/wg0.conf
[[ -n "$KEY" ]] || { echo "usage: $0 <laptop public key>"; exit 1; }
wg set wg0 peer "$KEY" remove
# drop that [Peer] block (comment line + 3 lines) from the file so it stays gone after a restart
python3 - "$CONF" "$KEY" <<'EOF'
import re, sys
path, key = sys.argv[1], sys.argv[2]
text = open(path).read()
new = re.sub(r"\n\[Peer\]\n(#[^\n]*\n)?PublicKey = " + re.escape(key) + r"\nAllowedIPs = [^\n]*\n?", "\n", text)
if new == text:
    sys.exit("key not found in " + path)
open(path, "w").write(new)
EOF
echo "Removed. The laptop can no longer connect."
