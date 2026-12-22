# Installation guide

For Shalamar's IT team: setting up, running, backing up and updating the paediatric triage
chatbot. Commands are run on the server, as the chatbot's user, from the project folder
(`/srv/triage` below).

## 1. What runs

Four Docker containers on one Linux server, from one image, sharing one data volume:

| Container | Purpose | Port (inside) |
|---|---|---|
| `whatsapp` | Receives families' WhatsApp messages from Meta and replies | 8001 |
| `web` | The staff portal | 8000 |
| `maintenance` | Daily: backup (test-restored), audit log check, log trimming | none |
| `proxy` | Caddy: HTTPS for the two addresses; the only container reachable from outside | 80, 443 |

```
 Meta ─────HTTPS─▶ BOT_DOMAIN   ─┐                  ┌─▶ whatsapp (8001)
                                 ├─▶ Caddy (443) ───┤
 Staff ────HTTPS─▶ STAFF_DOMAIN ─┘  allow-list for  └─▶ web (8000)
 (Shalamar network or VPN only)     staff address
```

All data is in one SQLite file, `/data/triage.db`, on the `data` volume. Messages to and from
families pass through Meta (WhatsApp).

## 2. Requirements

- **Server:** Ubuntu 24.04 LTS, in Shalamar's building or a cloud region Shalamar approves.
  **The pilot server** (Shalamar's recommendation, Nov 2026): Database Mart's Basic Linux VPS,
  4 cores, 8 GB memory, 140 GB SSD, Ubuntu Server 24.04 LTS, a dedicated IPv4 address, Docker and
  Docker Compose. 140 GB is ample for the pilot (300 registered families, fewer than 20
  conversations at once): the application is about 500 MB and the data under 1 GB. Upgrade if
  System status or monitoring shows it is needed. Still to confirm: which data centre it is in
  (and that Shalamar approves that location for patient data), and whether its disk is
  encrypted.
- **Off-server backup storage:** a separate FTP server provided by Shalamar (section 7). The
  project owner sets up and manages the backups and their schedule.
- **Two DNS names** pointing at the server, for example `triage-bot.shalamar.org.pk` (Meta's
  webhook) and `triage.shalamar.org.pk` (staff portal).
- **Ports 80 and 443** open to the internet (80 only for certificates and the redirect).
- **Staff network ranges** (or VPN) for the staff portal's allow-list.
- **A WhatsApp Business account** in Shalamar's Meta business portfolio, with a phone number.

## 3. First installation

```bash
# Updates, a user for the chatbot, SSH by key only, firewall
sudo apt update && sudo apt full-upgrade -y && sudo apt install -y unattended-upgrades git
sudo adduser --disabled-password triage && sudo usermod -aG sudo triage
#   copy the team's SSH keys to /home/triage/.ssh/authorized_keys;
#   in /etc/ssh/sshd_config: PasswordAuthentication no, PermitRootLogin no
sudo ufw allow 22/tcp && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw enable

# Docker: https://docs.docker.com/engine/install/ubuntu/ , then
sudo usermod -aG docker triage

# The compose files and the proxy settings, as user triage (the app itself comes as an image)
git clone <repository address> /srv/triage && cd /srv/triage

# Settings
cp .env.example .env && chmod 600 .env      # then fill it in (section 4), and add:
#   IMAGE=ghcr.io/<owner>/shalamar-chatbots
#   IMAGE_TAG=<the release to run, e.g. v1.2.0>

# The image registry, with a token that can only read packages (GitHub: Settings > Developer
# settings > Personal access tokens, scope read:packages); typed, never saved in a file
docker login ghcr.io -u <github user>

# Start, and create the first administrator
docker compose -f compose.yaml -f compose.proxy.yaml pull
docker compose -f compose.yaml -f compose.proxy.yaml up -d --no-build
docker compose exec web python tools/staff.py add <username> "<Full name>" system_admin
```

Caddy obtains and renews the HTTPS certificates itself (about a minute on first start).

## 4. Settings (`.env`)

`.env` is read by every container. Keep it readable by the chatbot's user only; never commit it.

| Setting | What to put |
|---|---|
| `BOT_DOMAIN`, `STAFF_DOMAIN` | The two DNS names |
| `STAFF_ALLOWED_IPS` | Shalamar's network ranges / VPN, for the staff portal |
| `ACME_EMAIL` | An IT email, for certificate notices |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_WABA_ID`, `WHATSAPP_NUMBER` | From Meta's WhatsApp app |
| `WHATSAPP_VERIFY_TOKEN` | Any long random text; the same text goes in Meta's webhook settings |
| `WHATSAPP_APP_SECRET` | Meta app secret; **required on the live server** (messages are checked against Meta's signature) |
| `WHATSAPP_CHECKIN_TEMPLATE`, `WHATSAPP_CHECKIN_TEMPLATE_LANG` | The approved template for check-ins after 24 hours |
| `TIME_ZONE` | `Asia/Karachi` |
| `WHATSAPP_VERBOSE` | Leave off (logs would show message text) |

Every other setting has a working default; each is described in `.env.example`.

After changing `.env`: `dc up -d` (see `dc` below). It recreates the containers whose settings
changed; `dc restart` would keep the old settings.

## 5. Connecting WhatsApp

1. Check the server answers: `https://BOT_DOMAIN/` returns 403 (correct: it only accepts Meta).
2. In Meta's app (WhatsApp → Configuration), set the callback URL to `https://BOT_DOMAIN/` and the
   verify token to `WHATSAPP_VERIFY_TOKEN`. Meta checks it at once. Subscribe to `messages`.
3. Send a message from a phone to the number; the chatbot replies.
4. If anything fails: `dc exec whatsapp python tools/whatsapp_doctor.py` checks the token, number
   and webhook and says what is wrong.

## 6. Daily running

`dc` below means `docker compose -f compose.yaml -f compose.proxy.yaml`.

| Task | Command |
|---|---|
| Status of the containers | `dc ps` (web and whatsapp show "healthy") |
| Health of the services | `curl -s https://BOT_DOMAIN/health` → `{"status":"ok",...}` |
| Recent activity | `dc logs --tail 50 whatsapp web` |
| Restart | `dc restart web whatsapp` |
| Stop / start | `dc stop` / `dc up -d` |

The staff portal's status dot (account menu) shows the same checks to staff; administrators see
the detail. The containers start with the server and restart themselves if they stop. If the
`whatsapp` container is down, families get no reply until it is back; Meta re-sends what it
could not deliver.

**Monitoring:** an uptime check on `https://BOT_DOMAIN/health` (200 while working, 503 if the
database cannot be read).

## 7. Backups and restore

- A backup is taken **every day** to `/data/backups/triage-YYYY-MM-DD.db`, and each chatbot's own
  database the same way (`diabetes-YYYY-MM-DD.db`); the last 14 of each are kept.
  Each is **test-restored** as soon as it is made; the result shows under System status.
- **Backups are copied, encrypted, to Shalamar's FTP server every night** (set up once, below).
  By hand: `dc cp web:/data/backups ./backups-$(date +%F)`
- Check a backup by hand: `dc exec web python -m shalamar.restore [path]`

**Setting up the off-server copy (Shalamar's FTP server), once.** The backups hold patient data.
Plain FTP sends files and the password unencrypted, so two protections are used together:
each backup is **encrypted on this server before it leaves** (so the FTP server only ever holds
encrypted files), and the connection uses **FTPS** (FTP over TLS) if Shalamar's FTP server offers
it, or SFTP if it can. Ask Shalamar's IT for: the FTP host, an account for these backups only,
whether it offers FTPS or SFTP, and how long they keep files.

1. Install the tools: `sudo apt install -y lftp gnupg`.
2. Make the encryption passphrase, as user `triage`:
   `openssl rand -base64 32 > ~/.backup-pass && chmod 600 ~/.backup-pass`.
   **Keep a copy of it away from this server** (the project owner's password manager): if the
   server is lost, the backups cannot be opened without it.
3. Put the FTP login in `~/.netrc` (`chmod 600 ~/.netrc`):
   ```
   machine <ftp host> login <ftp user> password <ftp password>
   ```
4. Save this as `~/offsite-backup.sh` and `chmod 700 ~/offsite-backup.sh`:
   ```sh
   #!/bin/sh
   # Copy the database backups, encrypted, to Shalamar's FTP server.
   set -e
   OUT="$HOME/backups-out"
   rm -rf "$OUT" && mkdir -p "$OUT"
   cd /srv/triage && docker compose cp web:/data/backups "$OUT/"
   for f in "$OUT"/backups/*.db; do
     gpg --batch --yes --pinentry-mode loopback --passphrase-file "$HOME/.backup-pass" \
         --symmetric --cipher-algo AES256 -o "$f.gpg" "$f"
     rm "$f"
   done
   # FTPS only. If the FTP server cannot do it, ask Shalamar IT for FTPS or SFTP: do not remove
   # the two "set ftp:ssl-..." commands, or the FTP login would travel unencrypted.
   # --delete: the FTP server keeps the same last 14 days as this server, no more.
   lftp -e "set ftp:ssl-force true; set ftp:ssl-protect-data true; mirror -R --only-missing --delete $OUT/backups triage; bye" <ftp host>
   rm -rf "$OUT"
   ```
5. Run it once by hand (`~/offsite-backup.sh`), then check the files arrived:
   `lftp -e "ls triage; bye" <ftp host>`.
6. `crontab -e` and add (04:00 every night; each day's backup goes that night, and files
   already there are not sent again):
   ```
   0 4 * * * $HOME/offsite-backup.sh >> $HOME/offsite-backup.log 2>&1
   ```

To use a copy: fetch it, decrypt it with
`gpg --batch --pinentry-mode loopback --passphrase-file ~/.backup-pass -d -o triage-YYYY-MM-DD.db triage-YYYY-MM-DD.db.gpg`,
copy it into `/data/backups` and follow the restore steps below. The server keeps its last 14
backups, and the FTP server the same 14 days.

**To restore** (live database lost or damaged):

1. Check the backup with the command above.
2. `dc stop web whatsapp maintenance`
3. Move the live database aside and put the backup in its place:
   ```bash
   dc run --rm --no-deps --entrypoint sh web -c '
     cd /data && mkdir -p broken-$(date +%F) &&
     (mv triage.db* broken-$(date +%F)/ 2>/dev/null || true) &&
     cp backups/triage-YYYY-MM-DD.db triage.db'
   ```
4. `dc up -d`, then check `/health` and System status.

Everything entered after that backup is lost; tell staff and contact the families concerned.

## 8. Updating

A release is a version tag (`v1.2.0`). Tagging it builds the image once, after the checks pass,
and stores it in the private registry (`.github/workflows/image.yml`). On the server:

```bash
dc exec web python tools/maintenance.py --backup    # a backup first
#   set IMAGE_TAG=<the new release> in .env
dc pull && dc up -d --no-build
curl -s https://BOT_DOMAIN/health                   # {"status":"ok",...}
```

The database is backed up and brought to the new version as the services start. To go back:
set `IMAGE_TAG` to the previous release, `dc pull && dc up -d --no-build`. If the newer version
changed the database, the older one refuses to open it; restore the
`/data/backups/before-migration-....db` it made (section 7) first. Pull the compose files too
(`git pull`) when a release says they changed.

## 9. Accounts and keys

| Task | Command |
|---|---|
| First administrator | `dc exec web python tools/staff.py add <username> "<Full name>" system_admin`; all other accounts in the portal (Staff Accounts) |
| Reset a password / disable an account | `dc exec web python tools/staff.py password <username>` / `disable <username>` |
| API key for Shalamar's own system | `dc exec web python tools/api_key.py new "Shalamar IT"` (shown once) |
| List / switch off keys | `dc exec web python tools/api_key.py list` / `off <id>` |
| Remove a family's records | `dc exec web python tools/forget_family.py <number>` (add `--yes` to delete) |

## 10. Connecting Shalamar's systems

**Child's code from Shalamar's system** (so the front desk does not re-enter the child):

```
POST https://STAFF_DOMAIN/api/integration/v1/children/<MR number>/code
X-API-Key: <key>
```

Returns `{"child": ..., "code": "409132", "hours": 24, "qr_url": "https://wa.me/..."}`. Each call
issues a new code. `401` bad key; `404` unknown MR number or no registered number; `409` child
already using the chatbot; `429` over 60 requests a minute.

**Triage records (FHIR R4, read-only):**

```bash
# exchange the key for a 15-minute token
curl -s -X POST https://STAFF_DOMAIN/fhir/token -H "X-API-Key: <key>" \
  -d grant_type=client_credentials -d "scope=system/Encounter.rs system/Patient.rs"
# read
curl -s https://STAFF_DOMAIN/fhir/Encounter/<id> -H "Authorization: Bearer <token>"
curl -s "https://STAFF_DOMAIN/fhir/Encounter?patient=<child id>" -H "Authorization: Bearer <token>"
```

Discovery: `/fhir/metadata`, `/fhir/.well-known/smart-configuration`. An Encounter read returns
the whole Bundle (Patient, RelatedPerson, Encounter, Observations, provisional Conditions,
MedicationRequest, DocumentReference, Provenance). Authentication is OAuth2 client credentials
with a pre-shared key (not SMART `private_key_jwt`). 60 requests a minute per key; every read is
in the Audit Log.

## 11. Security

- HTTPS on both addresses; the services' own ports are not reachable from outside.
- Staff portal reachable only from `STAFF_ALLOWED_IPS`.
- WhatsApp calls are verified against Meta's signature (`WHATSAPP_APP_SECRET`).
- Five wrong staff passwords lock the account for a while; five wrong family codes block the
  number for 15 minutes.
- Passwords, codes, sessions and API keys are stored only as hashes.
- The Audit Log is chained and checked daily; a change or deletion shows.
- Logs show phone numbers by their last four digits only, and never message text.

## 12. Troubleshooting

| Symptom | Check | Action |
|---|---|---|
| Families get no reply | `/health` on BOT_DOMAIN, status dot | `dc restart whatsapp`; `dc logs --tail 50 whatsapp`; `whatsapp_doctor.py` |
| Staff portal will not load | `dc ps` | `dc restart web`; `dc logs --tail 50 web` |
| "Could not be delivered" alerts | The alert names the family | Phone the family |
| Backup late or failed | `dc ps`, `df -h` | `dc logs --tail 50 maintenance`; free disk space |
| No new copy on the FTP server | `tail ~/offsite-backup.log` | Run `~/offsite-backup.sh` by hand; check the FTP host, login and FTPS |
