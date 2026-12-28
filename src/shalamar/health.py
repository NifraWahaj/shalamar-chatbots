"""
Is every part working? Shown to staff at the top of every page.

The WhatsApp token once expired and nobody noticed for three weeks: Meta
simply stopped accepting replies. These checks make that kind of silent
failure visible within a minute or two.

Each check returns (ok, detail). "warn" means working but worth knowing.
Results are cached for two minutes so pages can poll freely.
"""

from __future__ import annotations

import contextlib
import json
import logging
import shutil
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from shalamar import bot_states as states
from shalamar import clock, programmes, settings

log = logging.getLogger(__name__)
BACKUP_INFO = settings.get().triage_db.parent / "backups" / "last.json"
CACHE_SECONDS = 120
_cache: dict = {"at": 0.0, "result": None}
_lock = threading.Lock()


def _get(url: str, timeout: float = 6, headers: dict | None = None) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=headers or {})  # noqa: S310 - see below
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - addresses from the health checks, not from input
            return r.status, r.read(2000).decode(errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(2000).decode(errors="replace")


def _verify_url(base: str) -> str:
    q = urllib.parse.urlencode(
        {
            "hub.mode": "subscribe",
            "hub.challenge": "ping",
            "hub.verify_token": settings.get().whatsapp_verify_token.get_secret_value(),
        }
    )
    return base.rstrip("/") + "/?" + q


def check_bot():
    try:
        code, body = _get(_verify_url(settings.get().bot_url), 4)
        return ("ok", "Running.") if code == 200 and body == "ping" else ("fail", f"Unexpected response ({code}).")
    except Exception:
        return "fail", "Not running. WhatsApp messages are not being answered."


def public_url() -> str:
    return settings.get().public_url


def check_address():
    url = public_url()
    if not url:
        return "warn", "No public address configured."
    try:
        code, body = _get(_verify_url(url), 8)
        if code == 200 and body == "ping":
            return "ok", "Meta can reach the bot."
        return "fail", f"The public address does not reach the bot ({code}). Meta cannot deliver messages."
    except Exception:
        return "fail", "The public address cannot be reached. Meta cannot deliver messages."


def check_whatsapp():
    s = settings.get()
    token, phone = s.whatsapp_token.get_secret_value(), s.whatsapp_phone_number_id
    if not (token and phone):
        return "warn", "Not configured on this machine."
    try:
        code, _body = _get(
            f"https://graph.facebook.com/v27.0/{phone}?fields=id", 8, {"Authorization": f"Bearer {token}"}
        )
        if code == 200:
            return "ok", "Access token accepted."
        if code in (400, 401, 403):
            return "fail", "Meta rejected the access token (expired or revoked). Replies cannot be sent."
        return "fail", f"Meta answered with an error ({code})."
    except Exception:
        return "warn", "Could not reach Meta. Check the internet connection."


def _ago(stamp: str) -> tuple[float, str]:
    hours = (datetime.now(UTC) - datetime.fromisoformat(stamp)).total_seconds() / 3600
    when = f"{hours:.0f} hours ago" if hours >= 1 else "within the last hour"
    return hours, (f"{hours / 24:.0f} days ago" if hours >= 48 else when)


def check_backup():
    try:
        info = json.loads(BACKUP_INFO.read_text(encoding="utf-8"))
    except Exception:
        return "fail", "No backup has been made yet."
    hours, when = _ago(info["at"])
    # Daily backups (tools/maintenance.py): late after 2 days.
    if hours > 2 * 24:
        return "fail", f"Last backup was {when}; one is made every day."
    # Each backup is test-restored after it is made (src/shalamar/restore.py).
    try:
        tried = json.loads((BACKUP_INFO.parent / "restore_check.json").read_text(encoding="utf-8"))
    except Exception:
        return "warn", f"Last backup {when}. No backup has been test-restored yet."
    if not tried.get("ok"):
        return "fail", f"Last backup {when}, but {tried.get('file')} could not be restored: {tried.get('detail')}"
    # The test-restore must be of the newest backup, not an older one.
    if info.get("file") and tried.get("file") and Path(str(tried["file"])).name != info["file"]:
        return "warn", f"Last backup {when} ({info['file']}) has not been test-restored yet."
    return "ok", f"Last backup {when}; test-restored {_ago(tried['at'])[1]}."


def check_offsite():
    """The nightly copy of the backups on another server, as deploy/offsite-backup.sh reports it."""
    try:
        info = json.loads((BACKUP_INFO.parent / "offsite.json").read_text(encoding="utf-8"))
    except Exception:
        return "fail", "No backup has been copied to the backup server yet."
    last = f"Last copy sent {_ago(info['sent_at'])[1]}." if info.get("sent_at") else "No copy has been sent yet."
    if info.get("failed"):
        return "fail", f"The last copy to the backup server failed while {info['failed']}. {last}"
    if _ago(info["sent_at"])[0] > 2 * 24:
        return "fail", f"{last} One is sent every night."
    return "ok", last


BACKUPS_STOPPED = "Backups are not working: contact IT"


def alert_backups(store) -> None:
    """Alert administrators, once a day, while a backup is late or failed, here or on the other server."""
    for name, check in (("Backups", check_backup), ("Off-server backups", check_offsite)):
        if name not in dict(checks()):
            continue
        state, detail = check()
        if state == "fail":
            store.add_alert(
                "backup_failed",
                BACKUPS_STOPPED,
                level="bad",
                detail=f"{name}: {detail}",
                key=f"backup_failed:{name}:{clock.today().isoformat()}",
                for_role="admin",
                programme="",
            )


def watch_backups(store, every: float = 3600) -> None:
    """Hour after hour, for the staff pages' server. The first look is an hour after it starts, when
    a new server has made its first backup."""
    while True:
        time.sleep(every)
        try:
            alert_backups(store)
        except Exception:
            log.exception("the backups could not be checked")


DB_PATH = settings.get().triage_db


def check_delivery():
    """Messages Meta did not accept in the last 24 hours (whatsapp.py records
    each one). A family on this list did not get what the chatbot sent."""
    import sqlite3

    since = datetime.now(UTC).timestamp() - 24 * 3600
    # closing(): a sqlite3 connection used as a context manager commits, but stays open.
    with contextlib.closing(sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)) as db:
        # The family's number by its id (the Audit Log keeps IDs only); before that, the number.
        rows = db.execute(
            """SELECT au.at, COALESCE(
                 (SELECT hp.phone FROM household_phone hp WHERE hp.household_id = au.family
                   ORDER BY hp.created_at, hp.phone LIMIT 1), au.sender_id, '')
               FROM audit au WHERE au.action = 'send_failed'"""
        ).fetchall()
        # A staff member marked earlier failures as handled: only later ones count.
        handled = db.execute("SELECT MAX(at) FROM audit WHERE action = 'delivery_handled'").fetchone()[0]
    if handled:
        since = max(since, datetime.fromisoformat(handled).timestamp())
    recent = [r for r in rows if datetime.fromisoformat(r[0]).timestamp() > since]
    if not recent:
        return "ok", "Every message in the last 24 hours was delivered to WhatsApp."
    families = sorted({"..." + r[1][-4:] if r[1] else "a number no longer on record" for r in recent})
    return "fail", (
        f"{len(recent)} message{'s' if len(recent) != 1 else ''} could not be sent in the last 24 hours, "
        f"to {', '.join(families)}. Check WhatsApp access above, then phone "
        f"{'these families' if len(families) > 1 else 'this family'}."
    )


# Less room than this on the database's disk, and messages soon cannot be kept.
MIN_FREE_BYTES = 200 * 1024 * 1024


def _working(store, running: Callable[[], bool]) -> bool:
    """Its database is there and can be read, there is room to write, and it has a chatbot to answer
    with. The file is looked for by its path:
    a connection already open still reads one that was deleted."""
    path = Path(store.path)
    if not path.is_file() or shutil.disk_usage(path.parent).free < MIN_FREE_BYTES or not running():
        return False
    store.db.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
    return True


def install(app, service: str, running: Callable[[], bool] = lambda: True) -> None:
    """GET (or HEAD) /health on a service, for an uptime monitor: 200 when it is working (`_working`;
    `running`: whether it has what it answers with), 503 when it is not. It says nothing more, since the address is on the
    internet; System status (above) is where staff see the detail. Installed before the server's
    other routes, whose last one answers every address."""

    @app.api_route("/health", methods=["GET", "HEAD"], include_in_schema=False)
    def alive(request: Request) -> JSONResponse:
        try:
            ok = _working(request.app.state.store, running)
            code, state = (200, "ok") if ok else (503, "fail")
        except Exception:
            code, state = 503, "fail"
        return JSONResponse({"status": state, "service": service}, code, headers={"Cache-Control": "no-store"})


def clear_cache() -> None:
    with _lock:
        _cache.update(at=0.0, result=None)


def check_log_privacy():
    if settings.get().whatsapp_verbose:
        return (
            "warn",
            "Parents' messages are written to the technical log (testing setting). Turn off before real families use it.",
        )
    return "ok", "Parents' messages are not written to the technical log."


BOT_CHECK = "WhatsApp bot"
CHECKS = [
    (BOT_CHECK, check_bot),
    ("Public address", check_address),
    ("WhatsApp access", check_whatsapp),
    ("Message delivery", check_delivery),
    ("Backups", check_backup),
    ("Log privacy", check_log_privacy),
]


def checks() -> list:
    """The checks for this installation."""
    offsite = [("Off-server backups", check_offsite)] if settings.get().offsite_backups else []
    return [*CHECKS, *offsite]


def bot_states(store, pause: dict, checked: dict) -> list[dict]:
    """Each chatbot on the number: working, paused, or not (src/shalamar/bot_states.py). `pause` and
    `checked`: staff_actions.pause_state and `status`."""
    described = programmes.described()
    paused = [one["programme"] for one in pause["chatbots"] if one["paused"] or pause["paused"]]
    up = all(i["state"] != "fail" for i in checked["items"] if i["name"] == BOT_CHECK)
    return states.shown(Path(store.path).parent / states.FILE, described, paused, service_up=up)


def status(force: bool = False) -> dict:
    with _lock:
        if not force and _cache["result"] and time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache["result"]
        items = []
        for name, fn in checks():
            try:
                state, detail = fn()
            except Exception as exc:  # a broken check must not break the page
                state, detail = "warn", f"Check failed to run: {exc}"
            items.append({"name": name, "state": state, "detail": detail})
        result = {
            "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "ok": all(i["state"] != "fail" for i in items),
            "items": items,
        }
        _cache.update(at=time.time(), result=result)
        return result
