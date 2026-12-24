# Installation guide

This guide is for Shalamar's IT team. It describes how to install, operate, back up and update Shalamar
Triage, which consists of the shared WhatsApp number, the staff portal and the chatbots. Section 13 lists
Shalamar's own responsibilities and when they apply. Run all commands on the server, as the user account
of the chatbot, from the project folder (`/srv/triage` in this guide).

## 1. System overview

The system runs as four Docker containers on one Linux server. The containers use one image and share one
data volume.

| Container | Purpose | Port (inside) |
|---|---|---|
| `whatsapp` | Receives families' WhatsApp messages from Meta and replies | 8001 |
| `web` | The staff portal | 8000 |
| `maintenance` | Every day: makes a backup and tests that it can be restored, checks the Audit Log, trims the logs | none |
| `proxy` | Caddy: provides HTTPS for the public address. The only container reachable from outside the server | 80, 443 |

```
 Meta ───HTTPS─▶ SITE_DOMAIN/webhook ─┐                  ┌─▶ whatsapp (8001)
                                      ├─▶ Caddy (443) ───┤
 Staff ──HTTPS─▶ SITE_DOMAIN ─────────┘                  └─▶ web (8000)
```

All data is stored in one SQLite file, `/data/triage.db`, on the `data` volume. Messages to and from
families pass through Meta (WhatsApp).

## 2. Requirements

- **Server:** Ubuntu 24.04 LTS, in Shalamar's building or in a cloud region that Shalamar approves.
  **The pilot server** follows Shalamar's recommendation of November 2026: the Basic Linux VPS of Database
  Mart, with 4 cores, 8 GB of memory, a 140 GB SSD, Ubuntu Server 24.04 LTS, a dedicated IPv4 address,
  Docker and Docker Compose. This storage is sufficient for the pilot (300 registered families and fewer
  than 20 simultaneous conversations): the application requires about 500 MB and the data less than 1 GB.
  Upgrade the server if System status or monitoring shows that it is necessary. Two points remain to be
  confirmed: the location of the data centre, with Shalamar's approval of that location for patient data,
  and whether the disk is encrypted.
- **Off-server backup storage:** a separate FTP server provided by Shalamar (section 7). The project owner
  sets up and manages the backups and their schedule.
- **One DNS name** that points to the server: `chatbot.shalamarhospital.org.pk`. The staff portal uses this
  address, and Meta's webhook uses `/webhook` on it. Staff can open the portal from any network with their
  account.
- **Ports 80 and 443** open to the internet. Port 80 is used only for certificates and for the redirect to
  HTTPS.
- **A WhatsApp Business account** in Shalamar's Meta business portfolio, with a phone number.

## 3. Installation

The following commands secure the server, install Docker, copy the release files and start the services.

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

Caddy obtains and renews the HTTPS certificates automatically. The first certificate takes about one minute.

## 4. Settings (`.env`)

Every container reads `.env`. Only the user account of the chatbot may have permission to read this file.
Never commit it to the repository.

| Setting | Value |
|---|---|
| `SITE_DOMAIN` | The DNS name, without `https://` |
| `ACME_EMAIL` | An email address of the IT team, for certificate notices |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_WABA_ID`, `WHATSAPP_NUMBER` | From Meta's WhatsApp app |
| `WHATSAPP_VERIFY_TOKEN` | Any long random text. Enter the same text in Meta's webhook settings |
| `WHATSAPP_APP_SECRET` | The app secret from Meta. **Required on the live server**, where messages are checked against Meta's signature |
| `WHATSAPP_CHECKIN_TEMPLATE`, `WHATSAPP_CHECKIN_TEMPLATE_LANG` | The approved template for check-ins after 24 hours |
| `TIME_ZONE` | `Asia/Karachi` |
| `WHATSAPP_VERBOSE` | Leave this off. If it is on, the logs show the text of messages |
| `CHATBOTS` | `shalamar_paediatrics.bot` for the Paediatrics chatbot. The image sets this value. Add another chatbot by its module, in the order of the menu. The value must not be empty, because the WhatsApp service does not start without it. Before an update, check an older `.env` in which `CHATBOTS=` was left blank |

Every other setting has a working default value. `.env.example` describes each one.

After a change to `.env`, run `dc up -d` (section 6 explains `dc`). This command recreates the containers
whose settings changed. `dc restart` keeps the old settings.

## 5. WhatsApp connection

1. Open `https://SITE_DOMAIN/webhook`. The expected response is 403, because the address accepts only
   requests from Meta.
2. In Meta's app, open WhatsApp → Configuration. Set the callback URL to `https://SITE_DOMAIN/webhook` and
   the verify token to the value of `WHATSAPP_VERIFY_TOKEN`. Meta checks both immediately. Then subscribe to
   `messages`.
3. Send a message from a phone to the number. The chatbot replies.
4. If a step fails, run `dc exec whatsapp python tools/whatsapp_doctor.py`. This tool checks the token, the
   number and the webhook, and reports the fault.

## 6. Daily operation

In this guide, `dc` stands for `docker compose`, with `COMPOSE_FILE` set in `.env` (section 3).

| Task | Command |
|---|---|
| Status of the containers | `dc ps` (web and whatsapp show "healthy") |
| Health of the services | `curl -s https://SITE_DOMAIN/webhook/health` (WhatsApp) and `curl -s https://SITE_DOMAIN/health` (staff portal) → `{"status":"ok",...}` |
| Recent activity | `dc logs --tail 50 whatsapp web` |
| Restart | `dc restart web whatsapp` |
| Stop / start | `dc stop` / `dc up -d` |

The status indicator in the account menu of the staff portal shows the result of the same checks.
Administrators also see the details. The containers start with the server and restart automatically if they
stop. While the `whatsapp` container is not running, families receive no reply. Meta sends the undelivered
messages again when the container is available.

**Monitoring.** Set up an uptime check on `https://SITE_DOMAIN/webhook/health`. The address returns 200 while
the service works. It returns 503 if the database is missing or cannot be read, if less than 200 MB of disk
space is free, or if no chatbot could be started.

This check does not detect that one of several chatbots did not start, that a backup is late or that a token
has expired. `deploy/server-check.sh` detects these faults. Run it from cron every 15 minutes, and set a
heartbeat address in `~/.triage-ops` (`HEARTBEAT_CHECK_URL`). The heartbeat service raises an alarm when the
signal stops.

## 7. Backup and restoration

- The system makes a backup **every day** at `/data/backups/triage-YYYY-MM-DD.db`. A chatbot with a database
  of its own is backed up in the same way (`<its name>-YYYY-MM-DD.db`). The most recent 14 backups of each
  database are kept.
- Each backup is **restored as a test** immediately after it is made. System status shows the result.
- **Every night, the backups are encrypted and copied to Shalamar's FTP server.** This requires the one-time
  setup below. To copy the backups manually, run `dc cp web:/data/backups ./backups-$(date +%F)`.
- To check a backup manually, run `dc exec web python -m shalamar.restore [path]`.

### Setup of the off-server copy

The backups contain patient data, and plain FTP sends files and passwords without encryption. Two protections
are therefore used together. Each backup is **encrypted on this server before it is sent**, so that the FTP
server holds only encrypted files. The connection uses **FTPS** (FTP over TLS) if Shalamar's FTP server offers
it, or SFTP if that is available.

Request the following from Shalamar's IT team: the FTP host, an account used only for these backups, whether
the server offers FTPS or SFTP, and how long files are kept.

1. Install the tools: `sudo apt install -y lftp gnupg`.
2. Create the encryption passphrase as the user `triage`:
   `openssl rand -base64 32 > ~/.backup-pass && chmod 600 ~/.backup-pass`.
   **Warning:** Keep a copy of the passphrase outside this server, in the project owner's password manager.
   If the server is lost, the backups cannot be opened without the passphrase.
3. Save the FTP login in `~/.netrc` and run `chmod 600 ~/.netrc`:
   ```
   machine <ftp host> login <ftp user> password <ftp password>
   ```
4. Save the address in `~/.triage-ops` and run `chmod 600 ~/.triage-ops`. Use `OFFSITE_URL=ftp://<ftp host>`
   for FTPS, or `OFFSITE_URL=sftp://<host>` for SFTP. The script refuses plain FTP.

   **Shalamar's FTP server uses a self-signed certificate**, so the script must be set to accept that
   certificate and no other. Save the certificate and display its fingerprint:
   ```bash
   openssl s_client -connect <ftp host>:21 -starttls ftp </dev/null 2>/dev/null | openssl x509 > ~/.offsite-cert.pem
   openssl x509 -in ~/.offsite-cert.pem -noout -fingerprint -sha256 -enddate
   echo 'OFFSITE_CERT=$HOME/.offsite-cert.pem' >> ~/.triage-ops
   ```
   **Ask Shalamar's IT team to read the fingerprint from their server, and compare the two.** Only this
   comparison proves that the certificate belongs to their server. When the certificate is renewed or
   expires, the copies stop and administrators receive an alert. Repeat this step in that case.
5. Run the script once manually: `/srv/triage/deploy/offsite-backup.sh`. The script makes a new backup, tests
   that it can be restored, encrypts it, sends it, and retrieves it to compare the two copies. Only then does
   it delete all copies except the most recent 14. The output must end with "done".
6. Run `crontab -e` and add the following line, which runs the script every night at 04:00 server time:
   ```
   0 4 * * * /srv/triage/deploy/offsite-backup.sh >> $HOME/offsite-backup.log 2>&1
   ```

### Failure of the copies

The script reports the result of each run to the application, and System status shows it under "Off-server
backups". Administrators receive an alert in the staff portal, once a day, within one hour of a failed run or
when no run has succeeded for two days. The same alert covers the daily backup on this server.

**Note:** The alert appears only in the staff portal. If the whole server is unavailable, only the external
monitoring (section 6) detects it.

### Use of an off-server copy

Retrieve the copy from the FTP server and decrypt it with
`gpg --batch --pinentry-mode loopback --passphrase-file ~/.backup-pass -d -o triage-YYYY-MM-DD.db triage-YYYY-MM-DD.db.gpg`.
Copy the decrypted file into `/data/backups` and follow the procedure for restoration below.

This server and the FTP server each keep the most recent 14 backups. The safety copies that are made before a
family is removed, a number is changed or the database is upgraded (`before-*.db`) stay on this server only
and are deleted after 14 days.

### Restoration

Use this procedure if the live database is lost or damaged.

1. Check the backup with the command above.
2. Run `dc stop web whatsapp maintenance`.
3. Move the live database to a separate folder and copy the backup into its place:
   ```bash
   dc run --rm --no-deps --entrypoint sh web -c '
     cd /data && mkdir -p broken-$(date +%F) &&
     (mv triage.db* broken-$(date +%F)/ 2>/dev/null || true) &&
     cp backups/triage-YYYY-MM-DD.db triage.db'
   ```
4. Run `dc up -d`, then check `/health` and System status.

**Warning:** All data entered after that backup is lost. Inform staff and contact the families concerned.

## 8. Updating

A release is a version tag, for example `v1.2.0`. When a version is tagged and the checks pass, the image is
built once and stored in the private registry (`.github/workflows/image.yml`).

Carry out the update late at night, when few families write, and allow one hour. Run on the server:

```bash
dc exec web python tools/update.py prepare          # stops new checks, families finish theirs
dc stop web whatsapp maintenance                    # Meta holds new messages and sends them again
dc run --rm --no-deps web python tools/maintenance.py --backup
dc run --rm --no-deps web sh -c 'cp /data/backups/triage-<today>.db /data/backups/before-update-<release>.db'
#   set IMAGE_TAG=<the new release> in .env, and copy its files over (git archive, section 3)
docker login ghcr.io -u <github user> && dc pull && docker logout ghcr.io
dc up -d --no-build
deploy/server-check.sh                              # must report OK; /health alone is not enough
dc exec web python tools/update.py finish           # allows new checks again
```

### Families during the update

`prepare` waits until no family is in the middle of a check, for up to 30 minutes, and reports how many
families remain. Use `--wait 60` for a longer period. While it waits:

- A family in the middle of a check can finish it. Emergencies are answered as usual.
- Any other family that writes is told that the chatbot is not available, with Shalamar's number and what to
  do in an emergency. An emergency written by such a family is not detected.
- The staff portal shows the chatbots as paused.
- A family that has not answered for 30 minutes is not waited for.

`finish` informs every family that was refused during the update that the chatbot is available again.

**Warning:** No family can start a check until `finish` has been run. Run it as soon as `server-check.sh`
reports OK.

A family that was still in the middle of a check continues it after the update. If the update changed the
questions or the rules, the next message of that family is answered with a request to start again, and the
earlier answers are not used. A result that was already given remains valid.

### Return to the previous version

The services bring the database to the new version when they start. To return to the previous release:

1. Set `IMAGE_TAG` to the previous release.
2. If the newer release changed the database, restore `before-update-<release>.db` (section 7).
3. Run `dc up -d --no-build`.
4. Run `deploy/server-check.sh`.

**Warning:** Restoring the database deletes everything entered since the update.

The older version refuses a newer database. If only the tables of one chatbot changed, however, the services
start, `/health` reports ok, and that chatbot is switched off. `deploy/server-check.sh` detects this.

The services also make copies named `before-migration-*.db`. If one update made two such copies, only the copy
without the name of a chatbot dates from before the whole update.

## 9. Accounts and keys

| Task | Command |
|---|---|
| First administrator | `dc exec web python tools/staff.py add <username> "<Full name>" system_admin --programmes paediatrics`. Create all other accounts in the portal, under Staff Accounts |
| Reset a password / disable an account | `dc exec web python tools/staff.py password <username>` / `disable <username>` |
| API key for Shalamar's own system | `dc exec web python tools/api_key.py new "Shalamar IT"` (the key is shown once) |
| List / switch off keys | `dc exec web python tools/api_key.py list` / `off <id>` |
| Remove a family's records | `dc exec web python tools/forget_family.py <number>` (add `--yes` to delete). Every chatbot in `CHATBOTS` removes its own records, and the output names any chatbot that could not |

## 10. Connection to Shalamar's systems

Shalamar's own system can request the code for a child, so that the front desk does not enter the child again:

```
POST https://SITE_DOMAIN/api/integration/v1/children/<MR number>/code
X-API-Key: <key>
```

The response is `{"child": ..., "code": "409132", "hours": 24, "qr_url": "https://wa.me/..."}`. Each request
issues a new code.

| Response | Meaning |
|---|---|
| `401` | The key is not valid |
| `404` | The MR number is unknown, or no number is registered |
| `409` | The child already uses the chatbot |
| `429` | More than 60 requests in one minute |

## 11. Security

- The services accept HTTPS only, and their own ports are not reachable from outside the server.
- The staff portal can be opened from any network. No information is shown without an account, and search
  engines are asked not to list the portal.
- Calls from WhatsApp are verified against Meta's signature (`WHATSAPP_APP_SECRET`).
- There is no second sign-in step, so the password is the only protection of an account. Use long passwords,
  never share an account, and disable an account on the day a person leaves.
- Five incorrect staff passwords lock the account for 15 minutes. A person who knows a username can therefore
  keep the account locked. Maintain at least two System Administrators, because one can unlock the account of
  the other by setting a new password.
- Five incorrect family codes lock the number for 15 minutes.
- Passwords, codes, sessions and API keys are stored only as hashes.
- The entries of the Audit Log are linked and checked every day, so that a change or deletion is detected.
- The logs show only the last four digits of a phone number and never the text of a message.

## 12. Troubleshooting

| Symptom | Check | Action |
|---|---|---|
| Families receive no reply | `SITE_DOMAIN/webhook/health`, status dot | `dc restart whatsapp`; `dc logs --tail 50 whatsapp`; `whatsapp_doctor.py` |
| The staff portal does not load | `dc ps` | `dc restart web`; `dc logs --tail 50 web` |
| "Could not be delivered" alerts | The alert names the family | Phone the family |
| A backup is late or has failed | `dc ps`, `df -h` | `dc logs --tail 50 maintenance`; free disk space |
| "Backups are not working" alert, or no new copy on the FTP server | `tail ~/offsite-backup.log` | Run `deploy/offsite-backup.sh` manually; check the FTP host, login and FTPS |

## 13. Shalamar's responsibilities

| Time | Action | Responsible |
|---|---|---|
| Before the first family | Read "Replies to emergencies" in the [user manual](user-manual.md#replies-to-emergencies), section 9, and confirm that the described behaviour is acceptable | Doctor responsible for each chatbot |
| Before the first family | Assign a person to watch the portal on each shift, and inform staff of the hours that are not covered | Management |
| Before the first family | Confirm that ethics approval is in place: families are asked to take part in a research study | Management |
| Before the first family | Provide the WhatsApp number and access to the Meta business account, message templates included | Management, IT |
| Once, at set-up | Read the fingerprint of the backup server's certificate to the project team for comparison (section 7) | IT |
| Every working day | Open the portal and check for system and backup alerts | System Administrator |
| Before renewing the backup server's certificate, or changing its address or login | Inform the project team. Otherwise the nightly copies stop | IT |
| Before changing the web address, the WhatsApp number or the Meta account | Inform the project team. Otherwise the chatbots stop working | IT |
| Before registering more than about 300 families | Ask the project team to check the server's size | Management |
