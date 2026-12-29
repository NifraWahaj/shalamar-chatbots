# Paediatrics chatbot

The Paediatrics chatbot on [Shalamar Triage](../../README.md), for children aged 2 months to 5 years.
It follows the **Pakistan IMNCI Chart Booklet (2019)**. It asks the booklet's questions one at a
time, in English or Urdu (with voice notes, pictures and short clips), and ends with one of three
results:

| Result | What the family is told |
|---|---|
| **Emergency** (red) | Go to Shalamar emergency now, or call 1122 |
| **Clinic visit today** (yellow) | The child should be seen at Shalamar OPD today |
| **Home care** (green) | Care at home, and when to come back |

**It triages; it does not diagnose.** Families are never told a condition name, a medicine or a
dose, except a medicine a Shalamar doctor prescribed, repeated exactly as the doctor wrote it.

## What is here

| Folder | What it holds |
|---|---|
| `src/shalamar_paediatrics/` | Its code: the conversation, the rule engine, check-ins, medicine reminders, its own staff pages' data |
| `knowledge/imci_rules.yaml` | The booklet as rules |
| `knowledge/maaboli_phrases.yaml` | The Maaboli dataset - Bimal: phrases families use for a child's symptoms. It tells that a message is about the child's health, and most of its danger phrases are an Emergency. It still needs to be reviewed by a clinician |
| `CHANGELOG.md` | What changed in this chatbot, newest first |
| `languages/lines.yaml` | Every message families receive, in English and its agreed Urdu |
| `languages/<code>/audio/` | Its voice notes |
| `media/` | Its pictures and clips |
| `tests/` | Its tests |

## Clinical content

The rules, every message families receive, the Urdu, and the pictures, clips and voice notes are
clinical content.

The rules are checked against the booklet's own cases (`tests/test_clinical_cases.py`), a snapshot of
every result for about 1,700 generated children (`tests/test_snapshot.py`), and safety checks that no
danger sign is ever missed (`tests/test_safety.py`). The snapshot shows any change to a result, and
`tests/test_family_messages.py` any change to a message.
