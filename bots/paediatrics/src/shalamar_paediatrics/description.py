"""What the platform says and shows about the paediatric chatbot (src/shalamar/plug.py): its own
words, kept with it rather than in the platform. Its Urdu is in its own languages/ur/lines.yaml."""

from __future__ import annotations

import yaml

from shalamar.plug import Description, Field, Outcome, Registers, Reminders, Source, Study
from shalamar_paediatrics.paths import KNOWLEDGE, LANGUAGES, MEDIA
from shalamar_paediatrics.rules.engine import RULES_PATH

PROGRAMME = "paediatrics"
# The booklet the rules come from, opened at a page from the "?" beside a question.
BOOKLET = Source(
    "imnci-2019", "Pakistan IMNCI chart booklet (2019)", KNOWLEDGE / "guideline" / "pak_imnci_chartbook_2019.pdf"
)


_RULES = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
_CONSENT = _RULES["consent"]
_MEDICINE = _RULES["medicine"]

# Its medicine reminders (src/shalamar/medicine.py), in the rulebook's words.
REMINDERS = Reminders(
    started=_MEDICINE["started"],
    how=_MEDICINE["how"],
    remember_heading=_MEDICINE["precautions_heading"],
    remember=tuple(_MEDICINE["precautions"]),
    dose=_MEDICINE["dose"],
    dose_buttons=_MEDICINE["dose_options"],
    daily=_MEDICINE["daily"],
    daily_buttons=_MEDICINE["daily_options"],
    side=_MEDICINE["side"],
    side_buttons=_MEDICINE["side_options"],
    stop_question=_MEDICINE["stop_ask"],
    stop_buttons=_MEDICINE["stop_options"],
    replies={
        **{k: _MEDICINE[k] for k in ("given", "missed", "all", "some", "stopped")},
        "reacted": _MEDICINE["reaction"],
        "not_reacted": _MEDICINE["no_reaction"],
        "confirm": _MEDICINE["stop_done"],
        "keep": _MEDICINE["stop_kept"],
    },
    already=_MEDICINE["already"],
    stopped_by_doctor=_MEDICINE["stopped_by_doctor"],
    reaction_signs="Rash, swelling of the face or lips, or difficulty breathing",
    reaction_told="told to stop it and come to emergency",
    food=_MEDICINE["food"],
    times={n: tuple(times) for n, times in _MEDICINE["default_times"].items()},
    max_days=_MEDICINE["max_days"],
    late_hours=_MEDICINE["late_hours"],
    daily_after_minutes=_MEDICINE["daily_after_minutes"],
)


# The booklet's colours, which its rules and records keep, and the outcomes the platform shows.
OUTCOME_OF = {"pink": "emergency", "yellow": "seen_today", "green": "home_care"}
SHOWN_IN = {"pink": "red", "yellow": "yellow", "green": "green"}


def _study_columns(sign_names: list[str]) -> tuple[str, ...]:
    """The file's columns, the doctor's (the platform's) among them, then the questions in rulebook order."""
    return (
        "age_months",
        "channel",
        "language",
        "read_aloud",
        "finished",
        "minutes",
        "chatbot_result",
        "rules_version",
        "findings",
        "doctor_result",
        "doctor_findings",
        "hospital_outcome",
        "checkin_status",
        "checkin_outcome",
        *(s for s in sign_names if s != "age_months"),
        "immunisation_through",
        "immunisation_up_to_date",
    )


DESCRIPTION = Description(
    programme=PROGRAMME,
    name="Paediatrics",
    menu_line="Paediatrics (2 months to 5 years)",
    button="Paediatrics",
    pick_words=frozenset({"child", "child's illness", "pediatrics"}),
    register_line="Please register at Shalamar's paediatrics desk first.",
    case_prefix="P",
    consent=_CONSENT["text"],
    consent_agree=_CONSENT["agree"],
    consent_decline=_CONSENT["decline"],
    consent_thanks=_CONSENT["thanks"],
    consent_declined=_CONSENT["declined"],
    outcomes=(
        Outcome(
            "emergency",
            "Emergency",
            "red",
            "The patient needs to be seen now, and the family is told to come straight in or call 1122.",
        ),
        Outcome(
            "seen_today",
            "Seen today",
            "yellow",
            "The patient should be seen at Shalamar today, and the family is told when.",
        ),
        Outcome(
            "home_care",
            "Home care",
            "green",
            "The family can manage at home, and is told the signs that mean come back.",
        ),
    ),
    stopped_line=str(_RULES["availability"]["stopped"]),
    paused_line=str(_RULES["availability"]["paused_all"]),
    resumed_line=str(_RULES["availability"]["resumed"]),
    staff_messages=tuple(dict(m) for m in _RULES.get("staff_messages", [])),
    # Its case list's words (src/shalamar/cases.py): the answers a check has, and why to look now.
    steps_word=("answer", "answers"),
    attention_reasons={
        "cannot_go": "Emergency: family can't get there, phone them",
        "checkin_call": "Check-in: phone the family",
        "checkin_unanswered": "Check-in not answered",
        "checkin_worse": "Check-in: not improving",
    },
    reminders=REMINDERS,
    # Its case data (staff/study_export.py); the file keeps the booklet's colours.
    study=Study(
        columns=_study_columns(list(_RULES["signs"])),
        hospital={"admitted": "Admitted", "sent_home": "Treated and sent home", "referred": "Referred elsewhere"},
        written={outcome: colour for colour, outcome in OUTCOME_OF.items()},
    ),
    checkin_results=(
        Outcome("emergency", "Emergency now", "red"),
        Outcome("seen_today", "Not improving: seen today", "yellow"),
        Outcome("home_care", "Improving", "green"),
    ),
    # Who staff register for it: children, kept in its own records (registration.py).
    registers=Registers(
        one="child",
        many="children",
        several=True,
        fields=(
            Field("name", "Name"),
            Field("dob", "Date of birth", "date"),
            Field("mr", "MR number", "mr", required=False),
        ),
        ask_first=(
            "Shalamar is testing a WhatsApp chatbot for children. With your permission, we will save your "
            "child's name, date of birth and your phone number so the chatbot can be used. Do you agree?",
            "شالامار بچوں کے لیے ایک واٹس ایپ چیٹ بوٹ جانچ رہا ہے۔ آپ کی اجازت سے ہم آپ کے بچے کا نام، تاریخِ "
            "پیدائش اور آپ کا فون نمبر محفوظ کریں گے تاکہ چیٹ بوٹ استعمال ہو سکے۔ کیا آپ متفق ہیں؟",
        ),
        slip_line=("Paediatrics chatbot on WhatsApp", "بچوں کا واٹس ایپ چیٹ بوٹ"),
    ),
    # Its own agreed Urdu, and its pictures, clips and voice notes.
    languages=LANGUAGES,
    media=MEDIA,
    sources=(BOOKLET,),
)
