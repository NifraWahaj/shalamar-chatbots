"""
The services' logs: standard `logging`, one line per event, as text or as JSON.

    LOG_FORMAT=json    one JSON object per line (the background services, deploy/run_*.sh):
                       {"time": ..., "level": "INFO", "service": "whatsapp", "logger": ...,
                        "message": ..., any fields given with extra={...}}
                       so a log can be searched, filtered and counted by field
    LOG_FORMAT=text    readable lines, for a terminal (the default)
    LOG_LEVEL          DEBUG, INFO (default), WARNING or ERROR

Each module logs through its own logger (`log = logging.getLogger(__name__)`) and gives the
details as fields (`log.info("message handled", extra={"family": masked(phone)})`) rather
than in the sentence. uvicorn's own messages come through the same handler.

What parents write is never logged unless WHATSAPP_VERBOSE is on, and a phone number only
ever appears as its last four digits (`masked`).
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from shalamar import settings

# The attributes every LogRecord has; anything else on a record came from extra={...}.
_STANDARD = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {"message", "asctime", "taskName"}


def masked(phone: str) -> str:
    """A phone number as the logs show it: its last four digits."""
    digits = "".join(c for c in phone or "" if c.isdigit())
    return f"...{digits[-4:]}" if digits else ""


def _fields(record: logging.LogRecord) -> dict:
    return {k: v for k, v in record.__dict__.items() if k not in _STANDARD and not k.startswith("_")}


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        out = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "message": record.getMessage(),
            **_fields(record),
        }
        if record.exc_info:
            out["error"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__("%(asctime)s %(levelname)-7s %(service)s %(name)s: %(message)s", "%H:%M:%S")
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        record.service = self.service
        line = super().format(record)
        extra = _fields(record)
        extra.pop("service", None)
        return line + ("  " + " ".join(f"{k}={v}" for k, v in extra.items()) if extra else "")


def setup(service: str) -> None:
    """Send every log (ours and uvicorn's) to standard error, in the configured format."""
    s = settings.get()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter(service) if s.log_format == "json" else TextFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(s.log_level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers[:] = []
        lg.propagate = True
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)  # every request is noise
    logging.getLogger("alembic.runtime.plugins").setLevel(logging.WARNING)  # its set-up, at every start
