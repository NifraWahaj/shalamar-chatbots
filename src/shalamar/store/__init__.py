"""
Persistent storage: households, children, assessments, conversations, staff and the Audit Log.

Store (base.py) is the interface the conversation needs; SQLiteStore is the implementation, put
together from one part per area, each in its own module. The tables themselves are created and
changed only by the migrations (migrations/, src/shalamar/migrate.py).
"""

from shalamar.store.access import Access
from shalamar.store.announcements import Announcements
from shalamar.store.api_keys import ApiKeys
from shalamar.store.assessments import Assessments
from shalamar.store.audit import Audit
from shalamar.store.base import DB_PATH, Assessment, Child, Store, audit_hash, identity, normalise_phone
from shalamar.store.case_numbers import CaseNumbers
from shalamar.store.cases import Cases
from shalamar.store.checkins import Checkins
from shalamar.store.child_codes import ChildCodes
from shalamar.store.codes import Codes
from shalamar.store.conversations import Conversations
from shalamar.store.families import Families
from shalamar.store.family_app import FamilyApp
from shalamar.store.language import Language
from shalamar.store.medicine import Medicine
from shalamar.store.routing import Routing
from shalamar.store.signin import SignIn
from shalamar.store.staff import Staff

__all__ = [
    "DB_PATH",
    "Assessment",
    "Child",
    "SQLiteStore",
    "Store",
    "audit_hash",
    "identity",
    "normalise_phone",
]


class SQLiteStore(
    Families,
    FamilyApp,
    SignIn,
    Access,
    Routing,
    CaseNumbers,
    ChildCodes,
    Codes,
    Announcements,
    ApiKeys,
    Language,
    Assessments,
    Conversations,
    Cases,
    Medicine,
    Checkins,
    Staff,
    Audit,
    Store,
):
    """The store on SQLite: every area's methods, on one connection per thread (base.Connection).

    SQLite is comfortable into the millions of rows; its real limit is concurrent writers, so
    moving to PostgreSQL is another implementation of Store, not a rewrite of what uses it.
    """
