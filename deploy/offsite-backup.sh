#!/usr/bin/env bash
# The nightly off-server backup: a new backup is made and test-restored, encrypted on this server,
# sent over an encrypted connection, fetched back and compared, and only then are old copies deleted.
#
#     deploy/offsite-backup.sh              (run by cron: docs/installation-guide.md, section 7)
#
# Settings, in ~/.triage-ops (chmod 600; no passwords in it):
#     OFFSITE_URL=ftp://<host>              FTP with TLS (FTPS); or sftp://<host>
#     OFFSITE_CERT=$HOME/.offsite-cert.pem  the backup server's own certificate, when it made it itself:
#                                           only that certificate is accepted (section 7 says how to get it)
#     OFFSITE_FOLDER=triage                 the folder there, for these backups only
#     HEARTBEAT_BACKUP_URL=                 optional: opened after a good run, so a missed one is noticed
# The login is in ~/.netrc and the encryption passphrase in ~/.backup-pass (both chmod 600).
#
# Plain FTP is refused: it would send the login unencrypted. Nothing unencrypted is written to this
# server's disk outside the data volume. The newest 14 copies of each database are kept; copies are
# deleted only after a good new one has arrived, so an empty or broken server never empties the store.
# Each run reports to the app, whether it worked or not: System status shows it, and administrators are
# alerted on the staff pages when a run failed or none has worked for two days.
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")/.."

# shellcheck disable=SC1091
. "$HOME/.triage-ops"
: "${OFFSITE_URL:?set it in ~/.triage-ops}"
FOLDER="${OFFSITE_FOLDER:-triage}"
PASS="$HOME/.backup-pass"
KEEP=14

say() { echo "$(date '+%F %T')  $*"; }
in_web() { docker compose exec -T web "$@" </dev/null; }

DOING="reading its settings" # what the alert says it was doing
OUT="$(mktemp -d)"
finish() {
  code=$?
  rm -rf "$OUT"
  if [ "$code" -ne 0 ]; then
    say "FAILED while $DOING. No backup was lost: the copies already on the backup server stay."
    in_web python tools/maintenance.py --offsite-failed "$DOING" || say "the staff pages could not be told"
  fi
}
trap finish EXIT

case "$OFFSITE_URL" in ftp://* | sftp://*) ;; *) say "OFFSITE_URL must start with ftp:// or sftp://"; exit 1 ;; esac
[ -s "$PASS" ] || { say "no passphrase in $PASS"; exit 1; }
# A certificate the server made itself is signed by nobody, so it is trusted by being exactly the one
# in this file. It need not carry the server's name: no other server has its key.
CERT=""
if [ -n "${OFFSITE_CERT:-}" ]; then
  [ -s "$OFFSITE_CERT" ] || { say "no certificate in $OFFSITE_CERT"; exit 1; }
  CERT="set ssl:ca-file $OFFSITE_CERT; set ssl:check-hostname false;"
fi

# lftp reads the login in ~/.netrc only when it is given the host's name, not an ftp:// address.
HOST="${OFFSITE_URL#*://}"
HOST="${HOST%/}"

remote() { # lftp commands, run in the backup folder; any that fails stops the script
  lftp -c "set cmd:fail-exit true; set net:max-retries 3; set net:timeout 30;
    set ftp:ssl-force true; set ftp:ssl-protect-data true; set ssl:verify-certificate true; $CERT
    set cmd:default-protocol ${OFFSITE_URL%%://*}; open $HOST; $1"
}

DOING="making the backup"
in_web python tools/maintenance.py --backup
DOING="test-restoring the backup"
in_web python -m shalamar.restore # the test restore: stops here if it fails

day="$(in_web python -c 'import json; print(json.load(open("/data/backups/last.json"))["file"][-13:-3])')"
files="$(in_web sh -c "cd /data/backups && ls -- *-$day.db | grep -v '^before-'")"

DOING="connecting to the backup server"
remote "mkdir -p -f $FOLDER; cd $FOLDER"
DOING="sending the backup"
for f in $files; do
  in_web cat "/data/backups/$f" |
    gpg --batch --yes --pinentry-mode loopback --passphrase-file "$PASS" \
      --symmetric --cipher-algo AES256 -o "$OUT/$f.gpg"
  remote "cd $FOLDER; put $OUT/$f.gpg -o $f.gpg.part; get $f.gpg.part -o $OUT/back"
  cmp "$OUT/$f.gpg" "$OUT/back"
  rm "$OUT/back"
  remote "cd $FOLDER; rm -f $f.gpg; mv $f.gpg.part $f.gpg"
  say "sent $f.gpg ($(wc -c <"$OUT/$f.gpg" | tr -d ' ') bytes)"

  DOING="deleting old copies"
  name="${f%-????-??-??.db}"
  there="$(remote "cd $FOLDER; cls -1")"
  old="$(printf '%s\n' "$there" | grep -E "^$name-[0-9]{4}-[0-9]{2}-[0-9]{2}\.db\.gpg$" | sort -r | tail -n +$((KEEP + 1)))"
  for o in $old; do
    remote "cd $FOLDER; rm $o"
    say "deleted the old copy $o"
  done
  DOING="sending the backup"
done
in_web python tools/maintenance.py --offsite-sent

if [ -n "${HEARTBEAT_BACKUP_URL:-}" ]; then curl -fsS -m 10 -o /dev/null "$HEARTBEAT_BACKUP_URL"; fi
say "done"
