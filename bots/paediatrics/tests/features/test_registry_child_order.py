"""
The Patient Registry lists a family's children youngest first.

    uv run pytest tests/features/test_registry_child_order.py

The youngest are the most at risk, so staff see them first. A child with no date of birth comes
last. Only the staff list is ordered this way; the chatbot's own child list is unchanged.
"""

from shalamar_paediatrics import registration
from shalamar_paediatrics.store import SQLiteStore

PHONE = "923000005555"
STAFF = {"name": "Nurse Test", "username": "nurse"}


def test_children_youngest_first(check, tmp_path):
    store = SQLiteStore(tmp_path / "order.db")
    registration.register(
        store,
        STAFF,
        PHONE,
        "MR-300",
        [
            {"name": "Middle", "dob": "2024-09-15"},
            {"name": "Oldest", "dob": "2022-01-01"},
            {"name": "Baby", "dob": "2026-06-19"},
        ],
    )
    fam = next(f for f in registration.families(store) if f["phone"] == PHONE)
    check("youngest first", [c["name"] for c in fam["children"]], ["Baby", "Middle", "Oldest"])
