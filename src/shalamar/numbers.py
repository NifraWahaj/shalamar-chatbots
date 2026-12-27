"""A registered number, for the Patient Registry and every programme: its language, switching it off
and on, correcting a wrong digit, and removing the family with all their records.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from shalamar import clock, languages
from shalamar.store import normalise_phone


def count(n: int, one: str, many: str = "") -> str:
    """ "1 child", "2 children": for the Audit Log's wording."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def set_language(store, by: dict, phone: str, language: str) -> dict:
    """The language the chatbot writes to this family in.

    A family can change it themselves by writing its name ("urdu", "english": typed.py), but a
    family who cannot read the language they are stuck in cannot be told that, so staff need
    the same switch.
    """
    if store.enrolment(phone) is None:
        return {"error": "This number is not registered."}
    if not languages.known(language):
        return {"error": f"Choose {' or '.join(languages.name(code) for code in languages.codes())}."}
    store.set_family_language(phone, language)
    store.audit("language_switched", sender_id=normalise_phone(phone), detail=f"{language} by {by['username']}")
    return {"ok": True}


def set_access(store, by: dict, phone: str, on: bool) -> dict:
    if not store.set_enabled(phone, on):
        return {"error": "This number is not registered."}
    store.audit(
        "access_enabled" if on else "access_disabled", sender_id=normalise_phone(phone), detail=f"by {by['username']}"
    )
    return {"ok": True}


def change_number(store, by: dict, phone: str, new_phone: str) -> dict:
    """Correct a family's number when a digit was typed wrong at registration.

    A family has one number, so a wrong digit is not an inconvenience:
    the codes go to a stranger and the real family cannot be reached at all. Backed up first,
    like removing a family, because it touches every table that holds the number.
    """
    e = store.enrolment(phone)
    if e is None:
        return {"error": "This number is not registered."}
    digits = normalise_phone((new_phone or "").strip())
    if len(digits) < 10:
        return {"error": "Enter the corrected mobile number in full, for example 0300 1234567."}
    if digits == e["phone"]:
        return {"error": "That is the number already on the record."}
    if store.enrolment(digits):
        return {"error": f"{digits[-4:]}: this number is already registered to another family."}
    old = e["phone"]
    root = Path(getattr(store, "path", "data/triage.db")).parent
    store.backup_to(root / "backups" / f"before-number-{old[-4:]}-{clock.file_stamp()}.db")
    if not store.change_phone(old, digits):
        return {"error": "The number could not be changed."}
    store.audit("family_number_changed", sender_id=digits, detail=f"{{words}} by {by['username']}", words=f"was {old}")
    # Whatever code was sent went to the wrong phone.
    return {"ok": True, "phone": digits, "was": old, "reissue_codes": True}


def remove_family(store, by: dict, phone: str, forget: Callable[[list[str]], list[str]] | None = None) -> dict:
    """Remove a registered family and all their records (`forget_number`)."""
    e = store.enrolment(phone)
    if e is None:
        return {"error": "This number is not registered."}
    gone = forget_number(store, by, e["phone"], forget)
    return {"ok": True, **{k: v for k, v in gone.items() if k not in ("counted", "phones", "left")}}


def forget_number(store, by: dict, digits: str, forget: Callable[[list[str]], list[str]] | None = None) -> dict:
    """Remove a number's family and all their records, after a backup. `forget`: tells each chatbot
    that keeps records of its own outside the platform's store to remove theirs (plug.Calls.forget),
    and returns the names of those that could not; the Audit Log says so (`left`)."""
    root = Path(getattr(store, "path", "data/triage.db")).parent
    store.backup_to(root / "backups" / f"before-remove-{digits[-4:]}-{clock.file_stamp()}.db")
    family = store.family_of("phone", digits)
    gone = store.forget_phone(digits)
    left = forget(list(gone["phones"])) if forget else []
    store.audit(
        "family_forgotten",
        family=family,
        # How many numbers, then each chatbot's own count of what it removed ("2 children").
        detail=", ".join([count(gone["numbers"], "number"), *(count(*c) for c in gone["counted"])])
        + f" by {by['username']}"
        + (f"; not removed by: {', '.join(left)}" if left else ""),
    )
    return {**gone, "left": left}
