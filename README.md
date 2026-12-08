# terminal-gateway

**Give other programmers safe, controlled access to Hikvision face terminals that sit behind a router — without
opening a single port at the site, and without handing out the terminal's password.**

Hikvision access-control terminals (e.g. the DS-K1T343 series) keep their persons, faces and check-in log in their
own memory and speak **ISAPI** (HTTP + Digest login). But they live inside a site's local network, usually behind
NAT or the provider's CGNAT, so nothing on the internet can reach them. This project fixes that:

```
 Programmers ──HTTPS + token──► terminal-gateway (your server)
                                  │ checks: token · terminal assigned to this login · ISAPI allow-list ·
                                  │         write bodies field by field · read-only logins · serial number
                                  ▼
                         WireGuard inside HTTPS (the site's computer dials OUT to your server — works behind
                         NAT/CGNAT, and ISPs that block plain WireGuard see ordinary HTTPS)
                                  ▼
                         a Windows computer at the site (port forward only, no app of ours)
                                  ▼
                         face terminals on the site's LAN (192.168.x.x)
```

- **Raw ISAPI** — programmers use Hikvision's own API, nothing new to learn. The gateway only checks and forwards.
- **Allow-list** — reading events and persons, adding/changing persons and adding faces pass, with every write
  body checked field by field. Doors, device settings, accounts, PINs, admin rights on the terminal, reboot, reset,
  firmware and hard delete are **never** forwarded. "Delete" = disable (soft).
- **No secrets handed out** — the terminal's login lives only on your server, encrypted. Programmers get their
  own login → 1-hour token.
- **Nothing stored about people or events** — the terminals remain the only store of that data.
- **No inbound ports at the site** — the site's computer connects out; nothing to open on the router.

## Contents

| | |
|---|---|
| [docs/api.md](docs/api.md) | For programmers: token, allowed requests, examples (curl, Python), errors. [O'zbekcha](docs/api.uz.md) |
| [access/rules.py](access/rules.py) | The ISAPI allow-list |
| [deploy/](deploy/) | nginx, systemd, WireGuard (+ firewall, add/remove site scripts), Windows install/uninstall scripts |
| [SECURITY.md](SECURITY.md) | Security model, what is and isn't protected, reporting |

## Try it locally

Needs Python 3.11+.

```bash
git clone <this repo> terminal-gateway && cd terminal-gateway
python3 -m venv env && env/bin/pip install -r requirements.txt

export GATEWAY_DEBUG=1 GATEWAY_VAR_DIR=./var          # development only
export GATEWAY_ENCRYPTION_KEY=$(env/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
env/bin/python manage.py migrate
env/bin/python manage.py test access                   # runs against a fake terminal; nothing leaves your machine
env/bin/python manage.py createsuperuser
env/bin/python manage.py runserver                     # admin: http://127.0.0.1:8000/admin/
```

## How it works

1. **Your server** runs this Django app (behind nginx, HTTPS) and a WireGuard endpoint. Some ISPs detect and block
   WireGuard, so it is reached only through HTTPS: the site's computer opens a WebSocket to
   `wss://<your-host>/tgw-tunnel/` ([wstunnel](https://github.com/erebe/wstunnel)), and nginx hands it to WireGuard
   on `127.0.0.1:51820`. No UDP port is open to the internet.
2. **The site's computer** (any always-on Windows PC/laptop on the same network as the terminals) runs WireGuard and
   wstunnel hidden in the background and dials out to your server over HTTPS; a watchdog restarts them if the
   tunnel goes quiet. It makes its own key — the private key never leaves it. Windows'
   built-in port proxy maps tunnel ports to the terminals (`8081 → 192.168.1.50:80`, `8082 → 192.168.1.51:80`).
   Its firewall accepts those ports only from your server through the tunnel.
3. **Your server's firewall** stops a site from opening anything on the server, stops sites reaching each other,
   and lets only the gateway's own user send into the tunnel.
4. **In the admin panel** you add each terminal (`http://10.8.<site>.2:<port>`, its serial number, the gateway's
   login on that terminal) and each programmer (which terminals, read-only or not). A programmer's password is
   generated, shown once, and stored only as an Argon2 hash.
5. **A programmer** gets a token, then calls `https://<your-host>/<terminal>/ISAPI/...`.

## Set up a server

Ubuntu/Debian, as root. The gateway gets its own user, folder, database file and `.env`; it can share a server with
other apps without touching them.

**1. Code and user**

The code stays owned by root (the service can't change it); only `var/` (database, cache) belongs to the service.
nginx reaches the service through a socket that only the group `tgwsock` may open.

```bash
useradd --system --home /srv/terminal-gateway --shell /usr/sbin/nologin tgateway
groupadd --system tgwsock && usermod -aG tgwsock www-data     # nginx's user; add no other users
git clone <this repo> /srv/terminal-gateway && cd /srv/terminal-gateway
python3 -m venv env && env/bin/pip install -r requirements.txt
install -d -o tgateway -g tgateway -m 700 var
```

**2. Settings** — every setting is an environment variable. Copy `.env.example` to `.env`, fill in the required
ones (the file shows how to generate each key), then `chown root: .env && chmod 600 .env` (systemd reads it as
root). Then, as root:

```bash
( set -a; . ./.env; set +a
  sudo --preserve-env -u tgateway env/bin/python manage.py migrate
  sudo --preserve-env -u tgateway env/bin/python manage.py createsuperuser
  env/bin/python manage.py collectstatic --noinput )    # admin CSS/JS into /srv/terminal-gateway/static (root-owned)
```

Optional: `GATEWAY_ADMIN_ALLOWED_IPS` (the server's own IP and `127.0.0.1`) makes the app itself hide the admin from
other addresses too (nginx already does).

**3. WireGuard**

```bash
apt install wireguard nftables
umask 077; wg genkey > /etc/wireguard/server.key
wg pubkey < /etc/wireguard/server.key          # the server's PUBLIC key — give it to each site
cp deploy/wireguard/wg0.conf deploy/wireguard/tgw.nft /etc/wireguard/
systemctl enable --now wg-quick@wg0
deploy/wstunnel/install-wstunnel.sh             # HTTPS end of the tunnel (pinned wstunnel, checksum checked)
# no firewall port to open: WireGuard's UDP 51820 stays closed (tgw.nft drops it from outside)
```

**4. Service and HTTPS**

```bash
cp deploy/terminal-gateway.service /etc/systemd/system/ && systemctl daemon-reload
systemctl enable --now terminal-gateway
# DNS: an A record for your gateway host → this server. Then:
cp deploy/nginx-terminal-gateway.conf /etc/nginx/sites-available/terminal-gateway
#   edit: server_name / certificate paths → your host;  SERVER.IP.HERE → this server's own public IP
#   (no other port to open: the tunnel comes in through HTTPS at /tgw-tunnel/)
ln -s ../sites-available/terminal-gateway /etc/nginx/sites-enabled/
certbot --nginx -d terminal.example.com && nginx -t && systemctl reload nginx
```

**Open the admin panel.** It is hidden from the internet (404 for everyone) and answers only requests from the
server itself, so you browse through your SSH connection. On your computer:

```bash
ssh -D 1080 -N you@your-server                  # keep it open; Ctrl+C closes it
```

Then a separate browser window that goes through it (macOS, Chrome):

```bash
open -na "Google Chrome" --args --proxy-server="socks5://127.0.0.1:1080" --user-data-dir="$HOME/.tgw-admin-browser"
```

and open `https://terminal.example.com/admin/` there. Your own IP doesn't matter; no SSH = no admin panel.

## Connect a site

1. **Reserve the terminals' IPs** in the site router's DHCP settings, so they never change.
2. **On the site's Windows computer**, as Administrator:

   ```powershell
   Add-MpPreference -ExclusionPath 'C:\ProgramData\TerminalBridge\wstunnel'   # Defender deletes tunnel tools; only this folder
   powershell -ExecutionPolicy Bypass -File .\install-bridge.ps1 -WorkshopNumber 2 `
     -ServerPublicKey "<server public key>" -Server "terminal.example.com" `
     -Terminals "8081=192.168.1.50","8082=192.168.1.51"
   ```

   It prints the computer's **public** key. Keep `install-wstunnel.ps1` and `install-watchdog.ps1` in the same
   folder: they are installed too (the HTTPS tunnel, and a watchdog that restarts it after 3 minutes without a
   handshake).
3. **On the server:** `deploy/wireguard/add-workshop.sh 2 site-name "<that public key>"` — `wg show wg0` then
   shows a handshake.
4. **On each terminal** (its web page, as admin): create a separate user for the gateway — the lowest role that can
   manage persons and read events. Don't give the gateway the admin account.
5. **In the admin panel:** add the terminals (`http://10.8.2.2:8081`, `http://10.8.2.2:8082`, their serials, that
   user and password), then add programmers and tick their terminals.

Cut a site off at once: `deploy/wireguard/remove-workshop.sh "<its public key>"`. Remove everything from the
site's computer: `uninstall-bridge.ps1`.

## Before relying on it

- Start with read-only calls on the real terminal (`deviceInfo`, `capabilities`) to confirm the ISAPI paths of
  your firmware and that the gateway's non-admin user may add persons.
- Check the current WireGuard for Windows release and pass its MSI URL with `-WireGuardMsi` if newer.
- A programmer with write access can add persons and faces and change or disable **any** person on their
  terminals. Give write access only to people you'd trust with the terminal's person list.
- Hikvision locks a terminal for a while after several wrong logins. The gateway stops using a terminal after its
  first 401 until you save a new password, so it can't cause a lockout loop.

## License

MIT — see [LICENSE](LICENSE). Not affiliated with Hikvision. ISAPI is Hikvision's interface; check its
documentation and your device's terms.
