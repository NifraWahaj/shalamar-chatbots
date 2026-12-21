"""Central configuration for the triage prototype.

Everything here is a policy switch or metadata, not clinical logic. Clinical
criteria live in rules/definitions.py. Patient wording lives in
responses/templates.py and questions/definitions.py.
"""

PROTOCOL_NAME = "Clinical Triage Rules - Approved for Diabetes WhatsApp Triage Chatbot"
PROTOCOL_VERSION = "Revision 2 (25 October 2026)"
PROTOCOL_SOURCE_FILE = "docs/clinical_logic_approved_rev2.xlsx"
RULES_APPROVED_BY = "Dr Hafeeza Naz (clinical review); prepared by Kashaf Gohar"
RULES_CLINICIAN_APPROVED = True
# the RULES are clinician-approved; the SOFTWARE has not yet been clinically
# validated, so it is still not approved for real patient use
APPROVED_FOR_PATIENT_USE = False

# --- G4 uncertainty policy knobs (see safety/uncertainty.py) -----------------

# how many times a question may be re-asked after an unclear or "not sure"
# answer before the uncertainty policy takes over
MAX_CLARIFICATIONS = 1

# Free text is switched off in the patient-facing channels for now: the
# "Other / type your answer" option is not shown and the web UI has no message
# box, so every answer comes from a tappable option. This is presentation only.
# The option, the mapper path and the NLU layer are all still in place, so
# setting this back to True restores typing with no other change.
SHOW_FREE_TEXT_OPTION = False

# --- answer interpretation -----------------------------------------------------

# when a patient submits a multi-select list, options they saw but did not tick
# are recorded as FALSE for that question only. unrelated variables stay UNKNOWN.
UNSELECTED_OPTIONS_MEAN_FALSE = True

# contradictions: the latest explicit patient statement wins and the audit log
# keeps the previous value (see state/manager.py). the approved rules do not require a
# clarification step on contradiction, so none is added.

# ketones: Revision 2 defines a high reading as blood ketones >= 3.0 mmol/L or
# urine ketones >= 2+ (rule B2). The ketone question offers exactly those bands.

# --- contact details -----------------------------------------------------------

# Revision 2 (rules A3, B2, G1): "Call Rescue 1122 or go to the nearest emergency
# now." The wording lives in responses/templates.py.

# --- transparency ----------------------------------------------------------------

# The web demo shows a "Why this decision?" button on the decision, with the
# rules (and approved rule ids) that led to it. It is sent as structured data
# next to the chat messages, never inside them; the WhatsApp channel does not
# send it. Set to False to hide it from the patient view.
SHOW_DECISION_RATIONALE = True

# --- Urdu voice notes (accessibility) --------------------------------------------

# Each question and patient instruction can be followed by an Urdu voice note
# (Piper TTS, pre-rendered offline; see speech/ and docs/URDU_VOICE.md). This
# is presentation only: the text messages, questions and decisions are exactly
# the same with it on or off. The web demo plays a note only when tapped.
URDU_VOICE_NOTES = True

# --- glucometer tutorial video (optional help) -------------------------------------

# A short Urdu video on how to check blood sugar with a glucometer
# (media/glucometer_tutorial/, see help_video.py). Offered next to these
# questions only; asking for it never answers or changes a question.
GLUCOMETER_VIDEO = True
# Offered only with the reading question, which is asked only after the patient
# answered "Yes" to "Do you have a glucometer?" (glucose_value is relevant only
# when has_glucometer is TRUE). So the video never appears before that "Yes",
# and never after "No" / "I'm not sure". Presentation only: no question,
# answer option or rule changes.
GLUCOMETER_VIDEO_QUESTIONS = ("glucose_value",)

# =================================================================================
# DiaCare patient features: profile, blood sugar log, medicine reminders.
# These are record-keeping features. They never feed the triage engine and
# contain no clinical criteria. See src/triage_bot/patient/.
# =================================================================================

# SQLite file for profiles, readings and medicines (separate from TRIAGE_DB).
# Overridden by the DIACARE_DB environment variable.
DIACARE_DB_DEFAULT = "diacare.db"

# Prototype only: a clearly labelled, fictional "existing Shalamar patient"
# record that demonstrates the registered-patient experience. It is never
# sent WhatsApp messages. Set to False to hide the demo entirely.
DEMO_PATIENT_ENABLED = True

# --- blood sugar log: technical (not clinical) limits ------------------------------
# Values outside the ENTRY limits are rejected as impossible meter entries.
# Values inside them but outside the typical home-meter display range are
# allowed after the patient confirms they typed them correctly. Neither range
# says anything about whether a value is good or bad.
GLUCOSE_ENTRY_LIMITS_MG_DL = (10.0, 1000.0)
GLUCOSE_CONFIRM_OUTSIDE_MG_DL = (20.0, 600.0)  # = readings.glucose.METER_RANGE_MG_DL
GLUCOSE_MMOL_DECIMALS = 1
GLUCOSE_NOTES_MAX = 300

# Clinical target band drawn on the blood sugar chart. None = no band and no
# "low / normal / high" wording anywhere. Only set this to a range the
# clinical team has explicitly approved, e.g. {"low_mg_dl": .., "high_mg_dl": ..,
# "label": "..", "approved_by": ".."}.
GLUCOSE_TARGET_BAND = None

# --- medicine reminders ------------------------------------------------------------
REMINDER_TIMEZONE = "Asia/Karachi"     # Pakistan Standard Time (UTC+5, no DST)
REMINDER_TICK_SECONDS = 20             # how often the backend scheduler checks
# A reminder is sent at its time; if the server was down at that moment it is
# still sent within this window after a restart, and never later (no missed-dose
# reminders).
REMINDER_SEND_WINDOW_MINUTES = 15
REMINDER_MAX_ATTEMPTS = 3              # WhatsApp send attempts before giving up
REMINDER_RETRY_SECONDS = 60
REMINDER_CUSTOM_MAX_TIMES = 6          # most reminders a custom schedule may have per day
