"""Stand-in for the Shalamar Hospital patient database.

PROTOTYPE ONLY. The real integration (looking a patient up in the hospital
system after they sign in through the hospital's own app or a verified phone
number) does not exist yet. Until it does, this module holds ONE clearly
fictional demo record, so the "existing Shalamar patient" experience can be
shown. It is not a real person: the name is a placeholder, the CNIC is the
sequential pattern 12345-6789012-3 and the phone number is never messaged
(reminders for the demo record are in-app only, see reminders.py).

To integrate the real database, replace lookup() with a call to the hospital
system and keep the return shape.
"""

from typing import Optional

DEMO_MRN = "DEMO-0001"

DEMO_RECORD = {
    "hospital_mrn": DEMO_MRN,
    "full_name": "Ayesha Khan",
    "gender": "Female",
    "age": 52,
    "cnic": "12345-6789012-3",
    "phone": "+923000000000",
}


def lookup(mrn: str) -> Optional[dict]:
    """The hospital record for a medical record number, or None."""
    return dict(DEMO_RECORD) if mrn == DEMO_MRN else None
