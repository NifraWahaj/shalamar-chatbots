"""Triage levels, from the "Tier Definitions" sheet of the approved rules (Revision 2).

The engine works on an ordered urgency level so that "the highest tier wins"
stays a simple comparison. Tier 2-URGENT is new in Revision 2: it sits between
routine review and emergency.

  level  approved name     meaning
  1      Tier 1            Home management (self-care + safety-netting)
  2      Tier 2            Routine clinical review, about 1 week
  3      Tier 2-URGENT     Urgent clinical review, same day to 48 h (or up to
                           1 week where the clinician set that explicitly)
  4      Tier 3            Emergency: "Call Rescue 1122 or go to the nearest
                           emergency now"

Only the labels below are shown in the audit and developer views. Patients
never see a tier name.
"""

HOME = 1
ROUTINE = 2
URGENT = 3
EMERGENCY = 4

LABELS = {
    0: "no matching rule",
    HOME: "Tier 1 (Home Management)",
    ROUTINE: "Tier 2 (Routine clinical review)",
    URGENT: "Tier 2-URGENT (Urgent clinical review)",
    EMERGENCY: "Tier 3 (Emergency)",
}

SHORT = {0: "-", HOME: "Tier 1", ROUTINE: "Tier 2", URGENT: "Tier 2-URGENT", EMERGENCY: "Tier 3"}


def label(level) -> str:
    return LABELS.get(level or 0, str(level))
