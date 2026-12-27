"""
The paediatric chatbot's store (paediatric_store/base.py): its own tables, in the platform's database
file on the platform's connection, put together from one part per area. The platform's data is read
and written only through the platform's own methods (store/), which this store passes through.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Self

from shalamar import migrate
from shalamar.store import DB_PATH, PlatformStore
from shalamar_paediatrics.store.assessments import Assessments
from shalamar_paediatrics.store.base import Assessment, Child, Part, Place, Stage, Store, in_check
from shalamar_paediatrics.store.checkins import Checkins
from shalamar_paediatrics.store.child_codes import ChildCodes
from shalamar_paediatrics.store.children import Children
from shalamar_paediatrics.store.conversation_state import ConversationState

__all__ = ["CHAIN", "Assessment", "Child", "PaediatricStore", "Place", "SQLiteStore", "Stage", "Store", "in_check"]

# Its own tables' migrations (migrations/), recorded in their own table, run after the platform's.
CHAIN = migrate.register(
    migrate.Chain("paediatrics", Path(__file__).parent / "migrations", "alembic_version_paediatrics")
)


class PaediatricStore(
    Children,
    ConversationState,
    Assessments,
    Checkins,
    ChildCodes,
    Part,
    Store,
):
    """The paediatric chatbot's tables, on the platform store's connection (`platform`); the platform's
    own methods (a number's family, its language, the Audit Log, alerts) are reached through it."""

    def __init__(self, platform: PlatformStore) -> None:
        self.platform = platform
        migrate.upgrade(platform.path, CHAIN)  # its tables, created or brought up to date
        platform.on_forget(self.forget_family)
        platform.on_renumber(self.renumber_family)

    @property
    def db(self) -> sqlite3.Connection:
        return self.platform.db

    @property
    def path(self) -> Path:
        return self.platform.path

    def __getattr__(self, name: str) -> Any:
        # Only reached for what this store does not have itself: the platform's methods.
        if name == "platform":
            raise AttributeError(name)
        return getattr(self.platform, name)

    def audit(
        self, action: str, *, child_id: str = "", subject: str = "", words: str = "", home: str = "", **fields: Any
    ) -> None:
        """The platform's Audit Log, the entry about a child (`child_id`, or the platform's
        `subject`); words about a child are kept in the child's family's history."""
        child_id = child_id or subject
        if words and child_id and not home:
            child = self.get_child(child_id)
            home = child.household_id if child else ""
        self.platform.audit(action, subject=child_id, words=words, home=home, **fields)

    def case_reach(self, assessment_id: str) -> tuple[str, str | None, str | None] | None:
        """The household of a check's child, and the channel and number to reach it on, taken from the
        conversation itself."""
        child = self.child_of(assessment_id)
        if child is None:
            return None
        last = self.platform.last_contact(assessment_id)
        return child.household_id, (last[0] if last else None), (last[1] if last else None)

    def close(self) -> None:
        self.platform.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class SQLiteStore(PaediatricStore):
    """The paediatric chatbot's store over the platform's, on one database file (by default the one
    the settings name): what its conversation, tools and tests open."""

    def __init__(self, path: Path = DB_PATH) -> None:
        super().__init__(PlatformStore(path))
