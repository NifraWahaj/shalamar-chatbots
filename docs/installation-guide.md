# Installation guide

For Shalamar's IT team: setting up, running, backing up and updating Shalamar Triage
(the shared WhatsApp number, the staff portal and the chatbots on it). What Shalamar itself needs to
do, and when, is in section 13. Commands are run on the server, as the chatbot's user, from the project folder
(`/srv/triage` below).

## 1. What runs

Four Docker containers on one Linux server, from one image, sharing one data volume:

| Container | Purpose | Port (inside) |
|---|---|---|
| `whatsapp` | Receives families' WhatsApp messages from Meta and replies | 8001 |
| `web` | The staff portal | 8000 |
| `maintenance` | Daily: backup (test-restored), audit log check, log trimming | none |
| `proxy` | Caddy: HTTPS for the one public address; the only container reachable from outside | 80, 443 |

```
 Meta ───HTTPS─▶ SITE_DOMAIN/webhook ─┐                  ┌─▶ whatsapp (8001)
                                      ├─▶ Caddy (443) ───┤
 Staff ──HTTPS─▶ SITE_DOMAIN ─────────┘                  └─▶ web (8000)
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
- **One DNS name** pointing at the server: `chatbot.shalamarhospital.org.pk`. The staff portal is on it,
  and Meta's webhook at `/webhook`. Staff can open the portal from any network, with their account.
- **Ports 80 and 443** open to the internet (80 only for certificates and the redirect).
- **A WhatsApp Business account** in Shalamar's Meta business portfolio, with a phone number.

## 3. First installation

```bash
# Updates, a user for the chatbot, SSH by key only, firewall
sudo apt update && sudo apt full-upgrade -y && sudo apt install -y unattended-upgrades curl
sudo adduser triage && sudo usermod -aG sudo triage      # its password is for sudo, not for signing in
#   copy the team's SSH keys to /home/triage/.ssh/authorized_keys, and check that `triage` can sign in
#   with a key and use sudo BEFORE the next two lines. A file of its own, read first: Ubuntu's
#   sshd_config.d/50-cloud-init.conf can otherwise keep password sign-in on.
printf 'PasswordAuthentication no\nPermitRootLogin no\n' | sudo tee /etc/ssh/sshd_config.d/00-triage.conf
sudo sshd -t && sudo systemctl restart ssh
sudo ufw allow 22/tcp && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw enable

# Docker: https://docs.docker.com/engine/install/ubuntu/ , then
sudo usermod -aG docker triage

# The compose files, proxy settings and scripts of the release (the app itself comes as an image).
# On the server: sudo mkdir -p /srv/triage && sudo chown triage:triage /srv/triage
# On a computer with the repository:
git archive <release> compose.yaml compose.proxy.yaml deploy .env.example | ssh triage@<server> 'tar -x -C /srv/triage'
cd /srv/triage

# Settings
cp .env.example .env && chmod 600 .env      # then fill it in (section 4), and add:
#   IMAGE=ghcr.io/<owner>/shalamar-chatbots
#   IMAGE_TAG=<the release to run, e.g. v1.2.0>
#   COMPOSE_FILE=compose.yaml:compose.proxy.yaml      (plain `docker compose` then uses both)
#   COMPOSE_PROJECT_NAME=triage                       (names the data volume: never change it)

# The image registry, with a token that can only read packages (GitHub: Settings > Developer
# settings > Personal access tokens, scope read:packages). Docker keeps it, unencrypted, in
# ~/.docker/config.json until `docker logout ghcr.io`: sign out after each download
docker login ghcr.io -u <github user>

# Start, and create the first administrator
docker compose pull && docker logout ghcr.io
docker compose up -d --no-build
docker compose exec web python tools/staff.py add <username> "<Full name>" system_admin --programmes paediatrics
```

Caddy obtains and renews the HTTPS certificates itself (about a minute on first start).

## 4. Settings (`.env`)

`.env` is read by every container. Keep it readable by the chatbot's user only; never commit it.

| Setting | What to put |
|---|---|
| `SITE_DOMAIN` | The DNS name, without `https://` |
| `ACME_EMAIL` | An IT email, for certificate notices |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_WABA_ID`, `WHATSAPP_NUMBER` | From Meta's WhatsApp app |
| `WHATSAPP_VERIFY_TOKEN` | Any long random text; the same text goes in Meta's webhook settings |
| `WHATSAPP_APP_SECRET` | Meta app secret; **required on the live server** (messages are checked against Meta's signature) |
| `WHATSAPP_CHECKIN_TEMPLATE`, `WHATSAPP_CHECKIN_TEMPLATE_LANG` | The approved template for check-ins after 24 hours |
| `TIME_ZONE` | `Asia/Karachi` |
| `WHATSAPP_VERBOSE` | Leave off (logs would show message text) |
| `CHATBOTS` | `shalamar_paediatrics.bot` (the Paediatrics chatbot; the image sets it). Another chatbot is added here by its module, in menu order. Never empty: the WhatsApp service refuses to start without it, so check an older `.env` (where `CHATBOTS=` was left blank) before updating |

Every other setting has a working default; each is described in `.env.example`.

After changing `.env`: `dc up -d` (see `dc` below). It recreates the containers whose settings
changed; `dc restart` would keep the old settings.

## 5. Connecting WhatsApp

1. Check the server answers: `https://SITE_DOMAIN/webhook` returns 403 (correct: it only accepts Meta).
2. In Meta's app (WhatsApp → Configuration), set the callback URL to `https://SITE_DOMAIN/webhook` and the
   verify token to `WHATSAPP_VERIFY_TOKEN`. Meta checks it at once. Subscribe to `messages`.
3. Send a message from a phone to the number; the chatbot replies.
4. If anything fails: `dc exec whatsapp python tools/whatsapp_doctor.py` checks the token, number
   and webhook and says what is wrong.

## 6. Daily running

`dc` below means `docker compose`, with `COMPOSE_FILE` set in `.env` (section 3).

| Task | Command |
|---|---|
| Status of the containers | `dc ps` (web and whatsapp show "healthy") |
| Health of the services | `curl -s https://SITE_DOMAIN/webhook/health` (WhatsApp) and `curl -s https://SITE_DOMAIN/health` (staff portal) → `{"status":"ok",...}` |
| Recent activity | `dc logs --tail 50 whatsapp web` |
| Restart | `dc restart web whatsapp` |
| Stop / start | `dc stop` / `dc up -d` |

The staff portal's status dot (account menu) shows the same checks to staff; administrators see
the detail. The containers start with the server and restart themselves if they stop. If the
`whatsapp` container is down, families get no reply until it is back; Meta re-sends what it
could not deliver.

**Monitoring:** an uptime check on `https://SITE_DOMAIN/webhook/health` (200 while working, 503 if the
database is missing or cannot be read, less than 200 MB of disk is free, or no chatbot could be
started). It does not see one chatbot of several that did not start, a late backup or an expired
token: `deploy/server-check.sh` does. Run it from cron every 15 minutes, with a
heartbeat address in `~/.triage-ops` (`HEARTBEAT_CHECK_URL`) that raises the alarm when it goes quiet.

## 7. Backups and restore

- A backup is taken **every day** to `/data/backups/triage-YYYY-MM-DD.db`, and each chatbot's own
  database the same way (`<its name>-YYYY-MM-DD.db`); the last 14 of each are kept.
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
4. Put the address in `~/.triage-ops` (`chmod 600 ~/.triage-ops`): `OFFSITE_URL=ftp://<ftp host>`
   for FTPS, or `OFFSITE_URL=sftp://<host>`. Plain FTP is refused by the script.
   **Shalamar's FTP server uses a certificate it made itself**, so the script is told to accept that
   one and no other. Save it, and read its fingerprint:
   ```bash
   openssl s_client -connect <ftp host>:21 -starttls ftp </dev/null 2>/dev/null | openssl x509 > ~/.offsite-cert.pem
   openssl x509 -in ~/.offsite-cert.pem -noout -fingerprint -sha256 -enddate
   echo 'OFFSITE_CERT=$HOME/.offsite-cert.pem' >> ~/.triage-ops
   ```
   **Ask Shalamar's IT to read the fingerprint out from their server and compare**: this step is what
   proves that it is their server. When they renew the certificate (or it reaches its end date), the
   copies stop and administrators are alerted; repeat this step.
5. Run it once by hand: `/srv/triage/deploy/offsite-backup.sh`. It makes and test-restores a new
   backup, encrypts it, sends it, fetches it back to compare, and only then deletes copies past the
   newest 14. It must end with "done".
6. `crontab -e` and add (every night at 04:00, server time):
   ```
   0 4 * * * /srv/triage/deploy/offsite-backup.sh >> $HOME/offsite-backup.log 2>&1
   ```

**If the copies stop:** the script tells the app how each run went. System status shows "Off-server
backups", and administrators get an alert on the staff pages, once a day, within an hour of a failed
run or when none has worked for two days. The same alert covers the daily backup on this server. It
is shown on the staff pages only: if the whole server is down, the outside monitor (section 6) is
what notices.

To use a copy: fetch it, decrypt it with
`gpg --batch --pinentry-mode loopback --passphrase-file ~/.backup-pass -d -o triage-YYYY-MM-DD.db triage-YYYY-MM-DD.db.gpg`,
copy it into `/data/backups` and follow the restore steps below. The server keeps its last 14
backups, and the FTP server the newest 14. The safety copies taken before a family is removed,
a number is changed or the database is upgraded (`before-*.db`) stay on this server only, and are
deleted after 14 days.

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
and stores it in the private registry (`.github/workflows/image.yml`).

**Choose a quiet hour**, late at night, and allow an hour. On the server:

```bash
dc exec web python tools/update.py prepare          # stop new checks, let families finish theirs
dc stop web whatsapp maintenance                    # Meta holds new messages and sends them again
dc run --rm --no-deps web python tools/maintenance.py --backup
dc run --rm --no-deps web sh -c 'cp /data/backups/triage-<today>.db /data/backups/before-update-<release>.db'
#   set IMAGE_TAG=<the new release> in .env, and copy its files over (git archive, section 3)
docker login ghcr.io -u <github user> && dc pull && docker logout ghcr.io
dc up -d --no-build
deploy/server-check.sh                              # OK, and not only /health
dc exec web python tools/update.py finish           # new checks again
```

`prepare` waits until no family is in the middle of a check, for up to 30 minutes (`--wait 60` for
longer), and says how many are left. While it waits:

- A family in the middle of a check can finish it. Emergencies are answered as usual.
- Anyone else who writes is told that the chatbot is not available, with Shalamar's number and what to
  do in an emergency. An emergency they write is not detected.
- The staff pages show the chatbots as paused.
- A family that has not answered for 30 minutes is not waited for.

`finish` tells everyone who was turned away that the chatbot is available again. **Until it is run, no
family can start a check**, so run it as soon as `server-check.sh` says OK.

**A family still in the middle of a check** carries on after the update. If the update changed the
questions or the rules, its next message is answered with a request to start again, and its earlier
answers are not used. A result it was already given stands.

The database is brought to the new version as the services start. **To go back**, set `IMAGE_TAG` to
the previous release and, if the newer one changed the database, restore
`before-update-<release>.db` (section 7) before `dc up -d --no-build`; anything entered since the
update is lost. The older version refuses a newer database, but if only a chatbot's tables changed
the services start, `/health` says ok, and that chatbot is switched off: run `deploy/server-check.sh`.
(The services also make `before-migration-*.db` copies. When there are two from one update, only the
one without a chatbot's name is from before the whole update.)

## 9. Accounts and keys

| Task | Command |
|---|---|
| First administrator | `dc exec web python tools/staff.py add <username> "<Full name>" system_admin --programmes paediatrics`; all other accounts in the portal (Staff Accounts) |
| Reset a password / disable an account | `dc exec web python tools/staff.py password <username>` / `disable <username>` |
| API key for Shalamar's own system | `dc exec web python tools/api_key.py new "Shalamar IT"` (shown once) |
| List / switch off keys | `dc exec web python tools/api_key.py list` / `off <id>` |
| Remove a family's records | `dc exec web python tools/forget_family.py <number>` (add `--yes` to delete). Every chatbot in `CHATBOTS` is told to remove its own records; one that could not is named |

## 10. Connecting Shalamar's systems

**Child's code from Shalamar's system** (so the front desk does not re-enter the child):

```
POST https://SITE_DOMAIN/api/integration/v1/children/<MR number>/code
X-API-Key: <key>
```

Returns `{"child": ..., "code": "409132", "hours": 24, "qr_url": "https://wa.me/..."}`. Each call
issues a new code. `401` bad key; `404` unknown MR number or no registered number; `409` child
already using the chatbot; `429` over 60 requests a minute.

## 11. Security

- HTTPS only; the services' own ports are not reachable from outside.
- The staff portal can be opened from any network. An account is needed to see anything, and search
  engines are asked not to list it.
- WhatsApp calls are verified against Meta's signature (`WHATSAPP_APP_SECRET`).
- There is no second sign-in step, so the password is the only protection. Use long passwords, never share an
  account, and disable it the day someone leaves.
- Five wrong staff passwords lock the account for 15 minutes, so someone who knows a username can keep it
  locked. Keep at least two System Administrators: one can unlock the other by setting a new password.
  Five wrong family codes block the number for 15 minutes.
- Passwords, codes, sessions and API keys are stored only as hashes.
- The Audit Log is chained and checked daily; a change or deletion shows.
- Logs show phone numbers by their last four digits only, and never message text.

## 12. Troubleshooting

| Symptom | Check | Action |
|---|---|---|
| Families get no reply | `SITE_DOMAIN/webhook/health`, status dot | `dc restart whatsapp`; `dc logs --tail 50 whatsapp`; `whatsapp_doctor.py` |
| Staff portal will not load | `dc ps` | `dc restart web`; `dc logs --tail 50 web` |
| "Could not be delivered" alerts | The alert names the family | Phone the family |
| Backup late or failed | `dc ps`, `df -h` | `dc logs --tail 50 maintenance`; free disk space |
| "Backups are not working" alert, or no new copy on the FTP server | `tail ~/offsite-backup.log` | Run `deploy/offsite-backup.sh` by hand; check the FTP host, login and FTPS |

## 13. What Shalamar needs to do

| When | What | Who |
|---|---|---|
| Before the first family | Read "Who gets an answer in an emergency" in the [user manual](user-manual.md), section 9, and confirm it is acceptable | Doctor responsible for each chatbot |
| Before the first family | Decide who watches the portal on each shift, and tell staff which hours are not covered | Management |
| Before the first family | Confirm that ethics approval is in place: families are asked to join a research study | Management |
| Before the first family | Provide the WhatsApp number and access to the Meta business account, message templates included | Management, IT |
| Once, at set-up | Read out the backup server's certificate fingerprint, to be compared (section 7) | IT |
| Every working day | Open the portal and check for system and backup alerts | System Administrator |
| Before renewing the backup server's certificate, or changing its address or login | Tell the project team, or the nightly copies stop | IT |
| Before changing the web address, the WhatsApp number or the Meta account | Tell the project team, or the chatbots stop working | IT |
| Before registering more than about 300 families | Ask the project team to check the server's size | Management |
