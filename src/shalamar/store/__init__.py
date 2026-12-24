"""
The platform's storage: households and their numbers, the people registered on them for a chatbot that
keeps none, sign-up (registration, codes, consent, language), routing, every message, the replies not sent yet, staff, alerts, case numbers and assignments, announcements, medicine
reminders, doctors' findings, API keys and the Audit Log.

PlatformStore is put together from one part per area, each in its own module, on one connection per
thread (base.Connection). Each chatbot keeps its own tables in the same file with its own store, on
the same connection, so one message's changes save together; it reads the platform's data only
through the platform's methods, and joins in when a family is removed or its number corrected
(`on_forget`, `on_renumber`). The tables are created and changed only by the migrations
(migrations/, src/shalamar/migrate.py).

SQLite is comfortable into the millions of rows; its real limit is concurrent writers, so moving to
PostgreSQL is another implementation of these parts, not a rewrite of what uses them.
"""

from shalamar.store.access import Access
from shalamar.store.announcements import Announcements
from shalamar.store.api_keys import ApiKeys
from shalamar.store.audit import Audit
from shalamar.store.base import DB_PATH, Connection, audit_hash, identity, normalise_phone
from shalamar.store.case_numbers import CaseNumbers
from shalamar.store.cases import Cases
from shalamar.store.codes import Codes
from shalamar.store.households import Households
from shalamar.store.language import Language
from shalamar.store.medicine import Medicine
from shalamar.store.messages import Messages
from shalamar.store.people import People
from shalamar.store.replies import Replies
from shalamar.store.routing import Routing
from shalamar.store.signin import SignIn
from shalamar.store.staff import Staff
from shalamar.store.study import Study

__all__ = [
    "DB_PATH",
    "PlatformStore",
    "audit_hash",
    "identity",
    "normalise_phone",
]


class PlatformStore(
    Households,
    SignIn,
    Access,
    Routing,
    CaseNumbers,
    Codes,
    People,
    Announcements,
    ApiKeys,
    Language,
    Messages,
    Replies,
    Medicine,
    Study,
    Cases,
    Staff,
    Audit,
    Connection,
):
    """The platform's tables on SQLite: every area's methods, on one connection per thread."""

    def __init__(self, path=DB_PATH) -> None:
        super().__init__(path)
        self._forget_hooks = []
        self._renumber_hooks = []
