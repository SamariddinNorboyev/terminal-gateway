#!/usr/bin/env bash
# Adds one workshop laptop to the tunnel.
#   sudo ./add-workshop.sh <number 2-254> <name> <laptop public key>
# The laptop makes its own key (install-bridge.ps1) and prints its PUBLIC key — the private key never leaves
# the laptop. The workshop gets 10.8.<number>.2; its terminals are then http://10.8.<number>.2:8081, :8082, ...
set -euo pipefail

NUM="${1:-}"; NAME="${2:-}"; KEY="${3:-}"
CONF=/etc/wireguard/wg0.conf

[[ "$NUM" =~ ^[0-9]{1,3}$ ]] || { echo "number must be 2..254"; exit 1; }
NUM=$((10#$NUM))                     # "08" -> 8, never octal
(( NUM >= 2 && NUM <= 254 )) || { echo "number must be 2..254"; exit 1; }
[[ "$NAME" =~ ^[A-Za-z0-9_-]{1,40}$ ]] || { echo "name: letters, digits, - _ (max 40)"; exit 1; }
[[ "$KEY" =~ ^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw480]=$ ]] || { echo "not a WireGuard public key"; exit 1; }
grep -q "AllowedIPs = 10.8.$NUM.2/32" "$CONF" && { echo "workshop $NUM already exists"; exit 1; }
grep -q "PublicKey = $KEY" "$CONF" && { echo "this key is already used"; exit 1; }

cat >> "$CONF" <<EOF

[Peer]
# $NAME (workshop $NUM), added $(date +%F)
PublicKey = $KEY
AllowedIPs = 10.8.$NUM.2/32
EOF

wg set wg0 peer "$KEY" allowed-ips "10.8.$NUM.2/32"
echo "Added $NAME as 10.8.$NUM.2."
echo "In the gateway admin, terminals of this workshop: http://10.8.$NUM.2:8081, http://10.8.$NUM.2:8082, ..."
echo "Check:  sudo wg show wg0   (latest handshake appears once the laptop is online)"
