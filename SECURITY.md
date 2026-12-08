# Security

## Model

| Layer | Protects against |
|---|---|
| HTTPS (nginx) | Reading or changing requests on the way to your server |
| Programmer login → 1-hour token | Anyone on the internet using the gateway. Passwords are generated, shown once, kept only as Argon2 hashes; tokens only as SHA-256 hashes |
| Rate limits (nginx + app) | Flooding: token 10/min per IP; ISAPI 5/s per IP (nginx) and 120/min per programmer; writes 30/min and 500/day per programmer; 10 open connections per IP |
| Brute-force locks ([access/security.py](access/security.py)) | Password guessing: a programmer login locks after 10 failures (an IP after 30); an admin username after 5 (an IP after 10); 15 minutes after the last failure, even for the right password |
| nginx limits | Slow or oversized clients (short timeouts, small headers), unexpected methods (ISAPI: GET/POST/PUT only; /token: POST only), version banner hidden; no framing; referrer only sent to the gateway itself |
| Terminal assignment | A programmer reaching terminals that aren't theirs |
| ISAPI allow-list ([access/rules.py](access/rules.py)) | Doors, device settings, accounts, reboot/reset, firmware, hard delete, face replacement — never forwarded. Exact method + path + query (`format=json` only); the canonical path is what gets sent. Pictures: GET of `/LOCALS/pic/….jpeg` files only |
| Body checks on writes | Giving a person the terminal's local admin menu (`localUIRight`), a PIN, other door rights or another user type; making the terminal fetch a URL (`faceURL`). Only listed fields and values pass; faces are uploaded JPEGs only |
| Safe answers | A terminal answer being served as HTML on the gateway's domain: only JSON/XML/JPEG types pass (else `application/octet-stream`), with `nosniff`, a sandbox CSP, `no-store`; answers over 20 MB are refused |
| Read-only logins | Writes by logins that should only read |
| Serial check before every request (cached a few minutes, re-checked when the address or serial changes) | Talking to the wrong device if something else ends up behind the tunnel address |
| Terminal addresses limited to `http://10.8.<site>.2:<port>` | The admin panel being used to point the gateway at the server itself or other networks |
| Terminal password encrypted (Fernet), never shown | A database copy alone revealing the terminal's login |
| Stop after the terminal's first 401 | Locking the terminal out with repeated wrong logins |
| WireGuard | Faking either end of the tunnel, reading or injecting tunnel traffic |
| Tunnel inside HTTPS ([deploy/wstunnel/](deploy/wstunnel/)): certificate checked by the site computer; the server end listens on 127.0.0.1 only, sandboxed, and can forward to nothing but WireGuard's port; WireGuard's UDP port is closed to the internet | ISPs blocking WireGuard; the HTTPS path being used to reach anything else on the server |
| Server firewall ([deploy/wireguard/tgw.nft](deploy/wireguard/tgw.nft)) | A site opening anything on your server, sites reaching each other, other processes sending into the tunnel |
| Site firewall rule | Anyone but your server using the site computer's port proxy |
| Admin panel hidden from the internet (nginx answers 404 unless the request comes from the server itself — you reach it through SSH; optionally the app too: `GATEWAY_ADMIN_ALLOWED_IPS`); sessions end after 2 hours or when the browser closes; SameSite=Strict cookies | The admin login page being found or attacked from the internet; a stolen or forgotten session |
| Service sandbox ([deploy/terminal-gateway.service](deploy/terminal-gateway.service)) | Other local users reaching the gateway's socket or files; the service reaching anything but the tunnel |
| Request log, including failed logins; can't be edited or deleted in the admin | Not knowing who did what (no bodies are logged) |

## What it does not protect against

- **A compromised server.** Whoever controls the server can use the stored terminal logins within what those
  accounts may do on the terminals. Keep the server patched, give the gateway a non-admin terminal account, and keep
  the allow-list tight.
- **A compromised site computer.** It is inside the site's network already; the tunnel gives it nothing on your
  server (the firewall drops it), but it can reach the terminals like any device on that LAN.
- **Terminal firmware bugs.** The gateway forwards allowed requests unchanged; a flaw in the terminal's handling of
  an allowed request is the terminal's.
- **ISAPI over plain HTTP inside the site's LAN.** Between the site computer and the terminal, traffic is the
  terminal's own HTTP (Digest login). The tunnel encrypts everything between your server and the site.

## Operating it safely

- Keep `.env` at mode 600, owned by root. Never commit it.
- Write access is trust: a write login can change or disable any person on its terminals.
- Use a separate, lowest-privilege account on each terminal for the gateway — never the admin account.
- Give each programmer their own login, only the terminals they need, and read-only unless they must write.
- A lost laptop at a site: `deploy/wireguard/remove-workshop.sh "<its public key>"` cuts it off at once.
- A leaked programmer password: generate a new one in the admin panel — old password and tokens stop at once.
- Review the request log now and then.

## Reporting a vulnerability

Please don't open a public issue. Contact the maintainers privately (see the repository's profile) with steps to
reproduce. We'll confirm, fix, and credit you if you wish.
