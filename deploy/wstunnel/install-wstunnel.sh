#!/usr/bin/env bash
# Installs the server end of the HTTPS tunnel (wstunnel, pinned version, checksum checked). Run as root:
#   sudo deploy/wstunnel/install-wstunnel.sh
# Then nginx needs the /tgw-tunnel/ location from deploy/nginx-terminal-gateway.conf.
set -euo pipefail

VERSION=11.1.0
SHA256=512edf4e7bb64fc133522220123514868fae75b5bae4124b53e396787276aa23   # wstunnel_11.1.0_linux_amd64.tar.gz
URL="https://github.com/erebe/wstunnel/releases/download/v$VERSION/wstunnel_${VERSION}_linux_amd64.tar.gz"
HERE="$(cd "$(dirname "$0")" && pwd)"

[[ $EUID -eq 0 ]] || { echo "run as root"; exit 1; }
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
curl -fsSL "$URL" -o "$tmp/w.tgz"
echo "$SHA256  $tmp/w.tgz" | sha256sum -c --quiet - || { echo "checksum mismatch - nothing installed"; exit 1; }
tar -xzf "$tmp/w.tgz" -C "$tmp"
bin="$(find "$tmp" -type f -name wstunnel | head -n1)"
[[ -n "$bin" ]] || { echo "wstunnel not found in the archive"; exit 1; }
install -o root -g root -m 755 "$bin" /usr/local/bin/wstunnel

install -o root -g root -m 644 "$HERE/tgw-wstunnel.service" /etc/systemd/system/tgw-wstunnel.service
systemctl daemon-reload
systemctl enable --now tgw-wstunnel
systemctl restart tgw-wstunnel
sleep 1
systemctl is-active tgw-wstunnel
/usr/local/bin/wstunnel --version
