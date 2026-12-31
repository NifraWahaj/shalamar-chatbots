"""
The shapes of the typed staff API (/api/v2, src/shalamar/api_v2.py): what each endpoint accepts and
returns. They are the contract with the front end: tools/export_openapi.py writes them to
frontend/openapi.json, and the front end's TypeScript types are generated from that file, so
a change here that the front end does not expect fails its type check instead of a page.

Responses are filtered through these models, so a field the store adds later (a full phone
number, a hash) never reaches a page by accident.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from shalamar import programmes as _programmes
from shalamar.plug import Colour


def _known_programme(name: str) -> str:
    if name not in _programmes.known():
        raise ValueError(f"no such programme: {name}")
    return name


# A programme by its id ("paediatrics"): one of the programmes the server has
# (src/shalamar/programmes.py), checked when it comes in rather than listed here.
Programme = Annotated[str, AfterValidator(_known_programme)]


class Model(BaseModel):
    """A response: fields the model does not name are dropped, and every field is always
    sent (so the schema marks a field with a default as present, not optional)."""

    model_config = ConfigDict(
        json_schema_mode_override="serialization", json_schema_serialization_defaults_required=True
    )


class Input(BaseModel):
    """A request: unknown fields are refused rather than silently ignored."""

    model_config = ConfigDict(extra="forbid")


# ---- errors ---------------------------------------------------------------------------------


class ApiError(Model):
    """Every refusal: a sentence the page can show as it is."""

    error: str


class PossibleDuplicate(Model):
    name: str
    dob: str | None
    entered: str
    family: str
    numbers: list[str]


class DuplicateError(ApiError):
    """A child who may already be registered. Send the request again with
    `confirm_duplicate: true` to register them anyway."""

    duplicate: list[PossibleDuplicate]
    needs_confirm: Literal[True] = True


class Ok(Model):
    ok: Literal[True] = True


# ---- who is signed in -----------------------------------------------------------------------


class LoginIn(Input):
    username: str = Field(max_length=100)
    password: str = Field(max_length=1000)


class JobTitleInfo(Model):
    """Who a staff member is (src/shalamar/roles.py); empty when no job title is set. Gives no access."""

    job_title: str
    job_title_name: str
    job_title_short: str
    department: str
    rank: int


class StaffMember(JobTitleInfo):
    id: str
    username: str
    name: str
    roles: list[str] = Field(description="Role ids; what they can do is everything these give.")
    role_titles: list[str]
    active: bool
    last_login: str | None
    created_at: str | None
    locked: bool
    programmes: list[Programme] = Field(
        description="The programmes ticked for them; with every_programme they work in the others too."
    )
    every_programme: bool = Field(description="One of their roles gives them every programme.")


class Capabilities(Model):
    """What this account may do: one field for each permission in src/shalamar/permissions.py (a test
    keeps the two the same), decided on the server from config/access.yaml, so the pages never
    re-implement the role rules."""

    view_cases: bool
    act_on_cases: bool
    move_case: bool
    use_registry: bool
    correct_number: bool
    see_alerts: bool
    see_admin_alerts: bool
    take_cases: bool
    review_cases: bool
    record_findings: bool
    prescribe_medicine: bool
    read_audit: bool
    manage_staff: bool
    pause_chatbot: bool
    withdraw_family: bool
    all_programmes: bool
    manage_access: bool
    see_system_details: bool
    remove_family: bool
    send_announcements: bool
    view_training: bool


class Me(StaffMember):
    capabilities: Capabilities


# ---- system status and the chatbot paused for everyone ----------------------------------------


State = Literal["ok", "warn", "fail"]


class HealthItem(Model):
    name: str
    state: State
    detail: str


class Health(Model):
    checked_at: str
    ok: bool
    items: list[HealthItem]


class PauseReason(Model):
    id: str
    label: str
    needs_note: bool = Field(description="The administrator must say why in their own words (Other).")


class Paused(Model):
    at: str
    by: str
    reason: str
    reason_label: str
    note: str = ""
    wrote: int = Field(description="Families who wrote while it was paused (told when it resumes).")
    finishing: bool = Field(description="Families in the middle of a check may finish it (before an update).")


class ChatbotPause(Model):
    programme: str
    name: str
    paused: Paused | None = Field(description="Its own pause, whether or not every chatbot is paused.")


class PauseState(Model):
    paused: Paused | None = Field(description="Every chatbot paused at once.")
    chatbots: list[ChatbotPause]
    reasons: list[PauseReason]


class ChatbotState(Model):
    programme: str = Field(description='"" for one whose description could not be read.')
    name: str
    state: Literal["working", "paused", "problem"]
    detail: str = Field(description="What is wrong, in plain words; empty unless there is a problem.")
    since: str | None


class SystemStatus(Model):
    state: State = Field(
        description="The whole picture, pause included. For an account without the details, "
        "only a failure counts: a warning is for administrators to look into."
    )
    checks_state: State = Field(description="The checks alone, without the chatbots.")
    chatbots: list[ChatbotState] = Field(description="Every chatbot on the number, in its order.")
    checked_at: str
    health: Health | None = Field(description="Each check and what it found: administrators only.")
    pause: PauseState


class PauseIn(Input):
    programme: str = Field("", max_length=50, description="One chatbot, or every one when left out.")
    reason: str = Field(max_length=100)
    note: str = Field("", max_length=1000)


class Resumed(Ok):
    told: int


# ---- alerts ---------------------------------------------------------------------------------


class Alert(Model):
    id: int
    at: str
    kind: str
    level: str
    title: str
    detail: str
    subject: str | None = Field(description="Who it is about, as its chatbot names them (its own id).")
    family: str = Field(description="The family's number by its last four digits only.")
    phone: str = Field(
        default="",
        description="The number in full, for registry staff, when no chatbot is known for it: nothing else shows it.",
    )
    seen_at: str | None
    seen_by: str
    programme: str = Field(description="Empty, or an id no longer on the number, only in a system alert.")
    case: str | None = Field(default=None, description="The case to open, as its chatbot names it.")


class AlertList(Model):
    unseen: int
    alerts: list[Alert]


class AlertsSeenIn(Input):
    id: int | None = Field(default=None, description="One alert, or every unseen alert when left out.")


# ---- staff accounts -------------------------------------------------------------------------


class RoleOption(Model):
    id: str
    title: str
    description: str


class JobTitleOption(Model):
    id: str
    title: str
    short: str
    department: str
    rank: int
    roles: list[str] = Field(description="The roles a new account with this job title starts with.")


class StaffCatalogue(Model):
    """What Staff Accounts offers: the roles, and the job titles with the roles each starts with."""

    roles: list[RoleOption]
    job_titles: list[JobTitleOption]


class PermissionInfo(Model):
    id: str
    group: str = Field(description="The heading it is listed under.")
    name: str
    description: str


class StaffIn(Input):
    username: str = Field(max_length=100)
    name: str = Field(max_length=200)
    roles: list[str] = Field(max_length=10)
    password: str = Field(max_length=1000)
    job_title: str = Field(default="", max_length=50)
    programmes: list[Programme] = Field(
        default_factory=list, max_length=20, description="At least one: no programme is given by default."
    )


class StaffChange(Input):
    """Only the fields given change."""

    roles: list[str] | None = Field(default=None, max_length=10)
    active: bool | None = None
    password: str | None = Field(default=None, max_length=1000)
    job_title: str | None = Field(default=None, max_length=50)
    programmes: list[Programme] | None = Field(default=None, max_length=20)


class Outcome(Model):
    """A result, as its chatbot declares it (src/shalamar/plug.py)."""

    id: str
    label: str
    colour: Colour = Field(description="Red is an emergency, and only that.")


class ProgrammeOutcome(Outcome):
    """A result, with what the Help page says of it."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=False)
    told: str = Field(default="", description="What the family is told, for the Help page.")


class ProgrammeInfo(Model):
    """A programme on the shared number, as its chatbot describes itself (src/shalamar/plug.py)."""

    id: str
    name: str = Field(description="What staff read.")
    case_prefix: str = Field(description="Its case numbers: P-0001.")
    outcomes: list[ProgrammeOutcome] = Field(description="Every result its cases can come to, most urgent first.")


# ---- the patient registry -------------------------------------------------------------------


class RegisterField(Model):
    id: str
    label: str
    kind: Literal["text", "date", "mr", "choice"]
    required: bool
    options: list[str]


class SheetPoint(Model):
    heading: str
    text: str


class Sheet(Model):
    """What staff read to a family before registering them, in one language."""

    language: str
    name: str = Field(description="The language's name in itself.")
    right_to_left: bool
    points: list[SheetPoint]


class AskFirst(Model):
    """What staff read to a family before it agrees, in one language."""

    language: str
    right_to_left: bool
    text: str


class ChatbotLanguage(Model):
    id: str
    name: str


class RegisterForm(Model):
    """What staff fill in to register someone for a chatbot, as it declares it. No fields: one code
    for the number."""

    programme: Programme
    name: str
    one: str = Field(description="What staff call a person registered for it.")
    many: str
    several: bool = Field(description="More than one on a number.")
    ask_first: list[AskFirst] = Field(description="What staff read to the family first, by language; or empty.")
    study: bool = Field(description="It asks families about its study, apart from using it.")
    sheet: list[Sheet] = Field(description="The longer sheet read out before it, by language; or empty.")
    slip_line: list[str] = Field(
        description="The slip's line for this chatbot: English, then each other language (blank where not agreed)."
    )
    fields: list[RegisterField]


class RegisteredPerson(Model):
    id: str
    values: dict[str, str] = Field(description="Their details, by field id.")
    code_state: Literal["waiting", "active", "expired"]
    code_state_text: str


class SamePerson(Model):
    """Someone on the number in another of this staff member's chatbots."""

    from_: str = Field(alias="from", description="That chatbot's name.")
    values: dict[str, str] = Field(description="Their details that this chatbot asks for too.")


class NumberProgramme(RegisterForm):
    on: bool = Field(description="The number may use this chatbot.")
    consent: str | None
    failed: bool = Field(description="The chatbot could not say who is registered just now.")
    people: list[RegisteredPerson]
    same_person: list[SamePerson]


class RegisteredNumber(Model):
    phone: str
    registered: bool
    state: str
    relation: str
    language: str | None
    languages: list[ChatbotLanguage] = Field(description="Those the chatbot can write in.")
    registered_by: str
    registered_at: str | None
    elsewhere: bool = Field(description="It also uses a chatbot this staff member does not work in.")
    programmes: list[NumberProgramme]


class FindIn(Input):
    words: str = Field(default="", max_length=100, description="Part of a number, a name or an MR number.")


class FoundNumber(Model):
    phone: str
    relation: str
    registered_at: str | None
    names: list[str] = Field(description="Its people in this staff member's chatbots.")
    needs: Literal["off", "expired", "waiting"] | None = Field(description="What needs doing, if anything.")


class FoundNumbers(Model):
    numbers: list[FoundNumber]
    more: bool = Field(description="There are more than are given: search more closely.")
    total: int = Field(description="All numbers registered in this staff member's chatbots.")


class PersonIn(Input):
    phone: str = Field(max_length=30)
    programme: Programme
    values: dict[Annotated[str, Field(max_length=40)], Annotated[str, Field(max_length=1000)]] = Field(max_length=30)
    confirm_duplicate: bool = False


class RegisterPersonIn(PersonIn):
    relation: Literal["", "Mother", "Father", "Guardian"] = ""
    agreed: bool = Field(
        default=False, description="The family agreed to this chatbot; needed the first time for each."
    )
    study: bool = Field(default=False, description="The family also agreed to its study (optional).")
    to_existing: bool = Field(default=False, description="Add to a number already registered.")


class PersonCodeIn(Input):
    phone: str = Field(max_length=30)
    programme: Programme


class PersonCode(Ok):
    """A person's one-time code, shown once to staff to give to the family; never stored as itself."""

    programme: Programme
    id: str
    phone: str
    code: str
    qr_url: str = Field(description="What the QR code opens: WhatsApp with the code typed in; blank: no QR.")
    code_hours: int
    warnings: list[str]


class PhoneIn(Input):
    phone: str = Field(max_length=30)


class AccessIn(PhoneIn):
    on: bool


class NewNumberIn(PhoneIn):
    """Correcting a wrong digit in a family's number: the number on the record, and the right one."""

    new_phone: str = Field(max_length=30, description="The corrected mobile number.")


class NumberChanged(Ok):
    phone: str = ""
    was: str = ""
    # The code that was sent went to the wrong phone: each child needs a fresh one.
    reissue_codes: bool = False


class LanguageIn(PhoneIn):
    language: str = Field(max_length=2, description="One of languages/languages.yaml, by its code.")


# ---- hospital announcements (src/shalamar/announcements.py) ---------------------------------

Audience = Literal["all", "programme", "family", "child"]


class AudienceIn(Input):
    audience: Audience
    family: str = Field(default="", max_length=30, description="The family's number, for 'family'.")
    child_id: str = Field(default="", max_length=60, description="The patient, for 'child'.")
    programme: str = Field(default="", max_length=50, description="The chatbot, for 'programme'.")


class AnnouncementIn(AudienceIn):
    kind: str = Field(default="", max_length=40, description="A heading staff choose, or none.")
    text: str = Field(max_length=600)


class DeliveryCount(Model):
    status: str
    text: str
    count: int


class AnnouncementReach(Ok):
    audience_label: str
    total: int
    sent: int = Field(description="Families it goes to now; the breakdown says why the others do not.")
    breakdown: list[DeliveryCount]


class AnnouncementSent(AnnouncementReach):
    id: int


class AnnouncementRow(Model):
    id: int
    kind: str
    kind_text: str
    text: str
    audience_label: str
    sent_by: str
    sent_at: str
    sent: int
    not_sent: int


class RecipientProgramme(Model):
    id: str
    name: str


class Recipients(Model):
    all_families: bool = Field(description="Whether they may send to every family at once.")
    programmes: list[RecipientProgramme]


class FamilyRemoved(Ok):
    """How many numbers were removed. Each chatbot's own counts ("2 children") are in the Audit Log
    entry: the platform names none of them."""

    numbers: int


# ---- the audit log --------------------------------------------------------------------------

AuditTab = Literal["staff", "other", ""]


class AuditEntry(Model):
    id: int
    at: str
    action: str
    label: str = Field(description="The event in plain words.")
    category: str = Field(description="staff, signin, accounts, families, assess, problems, or other.")
    severity: Literal["", "warn", "bad"]
    who: str
    by: Literal["staff", "family", "system"]
    family: str = Field(
        description="The family's number by its last four digits only; empty where patient details are hidden."
    )
    reference: str = Field(description="The family by a reference that does not say who they are.")
    child: str = Field(description="The patient's name; empty where patient details are hidden.")
    case: str = Field(description="The case's number, if the entry belongs to one.")
    detail: str


class AuditCounts(Model):
    staff: int
    other: int
    all: int


class AuditPage(Model):
    entries: list[AuditEntry]
    counts: AuditCounts = Field(description="Entries per tab, with the other filters applied.")
    people: list[str] = Field(description="Staff who appear in the period, for the Who filter.")
    categories: dict[str, str]


class AuditSeal(Model):
    """The audit trail's chain checked from the first entry: intact, or where it breaks."""

    ok: bool
    checked: int
    broken_at: int | None = None
    at: str | None = None


# ---- triage cases ---------------------------------------------------------------------------


class CaseAssignee(Model):
    assignee_id: str
    assignee_name: str
    status: str = Field(description="taken, assigned, escalated or reviewed.")


class DoctorChat(Model):
    """A doctor talking to the family directly, until `until`."""

    by: str
    until: str


class CaseSummary(Model):
    """One case in the list: initials and a case number, never a name or MR number (the case page
    has those). Every programme's cases alike (src/shalamar/cases.py): the platform's own fields,
    the chatbot's few words, and `extra` for its own case page."""

    id: str
    programme: Programme
    case_number: str = Field(description="The programme's prefix and number: P-0001.")
    family: str = Field(description="Groups a family's conversations; not a phone number.")
    who: str = Field(description="The family's number by its last four digits only.")
    relation: str = Field(description='Who the number is to the patient, as registered ("Mother").')
    patient: str = Field(description="Initials only.")
    subject: str = Field(
        description="Its chatbot's id for who the case is about, never shown: a family's cases about one person go together."
    )
    subject_note: str | None = Field(description='Their age beside them, as the platform writes it ("7 mo", "3 yr").')
    progress: str | None = Field(description='How many steps, in the words its chatbot declared ("8 answers").')
    attention: str | None = Field(description="Why a person should look now: one of the reasons its chatbot declared.")
    state: str = Field(description="active, complete or abandoned (left unfinished).")
    outcome: Outcome | None = Field(description="What the family was told. Never changed afterwards.")
    differs_today: Outcome | None = Field(
        default=None,
        description="What the chatbot's rules today would give the same answers, only where it differs from `outcome`.",
    )
    not_covered: bool = Field(description="The chatbot could give no outcome for what the family has.")
    started_at: str
    last_at: str
    completed_at: str | None
    stopped_at: str | None
    since_stop: int = Field(description="Family messages since staff stopped the chatbot.")
    withdrawn_at: str | None = Field(description="When staff withdrew the family from this study.")
    assignment: CaseAssignee | None
    doctor: DoctorChat | None


class CasePatient(Model):
    """Who a case is about, on its case page only (opening it is recorded in the Audit Log)."""

    name: str
    mr: str | None
    who: str = Field(default="", description="The number by its last four digits only.")


class StaffMessage(Model):
    id: str
    label: str
    text: str


class CaseSection(Model):
    heading: str
    lines: list[str]


class ChatOption(Model):
    id: str | None = None
    label: str
    description: str | None = None


class ChatNote(Model):
    """What a chatbot took from a family's message: an answer, or a reply to the doctor."""

    kind: str
    label: str
    value: str
    quote: str = ""


class ChatData(Model):
    """What went with a message sent: its buttons, its picture or clip, who wrote it, a result's words."""

    options: list[ChatOption] | None = None
    image: str | None = Field(default=None, description="A picture's or clip's name under /media/.")
    by: str | None = None
    colour: Colour | None = None
    header: str | None = None
    action: str | None = None
    why: str | None = Field(default=None, description="Why a message never reached the family.")


class ChatMessage(Model):
    """One message as the family sent or saw it (src/shalamar/chatlog.py)."""

    direction: Literal["in", "out"]
    kind: str = Field(
        default="",
        description="staff and doctor: a person at Shalamar wrote it; not_sent: words that never reached the family.",
    )
    text: str = ""
    at: str | None = None
    question: str | None = Field(default=None, description="The question it asked, by its chatbot's id.")
    notes: list[ChatNote] = []
    data: ChatData | None = None


class HelpRule(Model):
    name: str
    outcome: Outcome | None
    source: str = Field(description="Where it is written, in words.")
    page: int | None
    link: str | None = Field(description="The document, opened at that page.")


class DocumentPage(Model):
    page: int
    link: str


class HelpDocument(Model):
    name: str
    pages: list[DocumentPage]


class QuestionHelp(Model):
    """Where a question comes from (src/shalamar/sources.py): the rules that use it, and the pages
    they are on."""

    question: str
    records: str = ""
    who: str = ""
    rules: list[HelpRule]
    documents: list[HelpDocument]


class CaseReason(Model):
    """One reason for a case's outcome, and where the rule is written."""

    title: str
    text: str
    colour: Colour | None
    source: str
    page: int | None
    link: str | None


class PathStep(Model):
    sign: str = Field(description="The question, by its chatbot's id.")
    question: str
    answer: str
    present: bool | None
    unsure: bool
    how: str
    quote: str
    at: str | None = None
    changed_from: str | None = None


class PathFinding(Model):
    name: str
    outcome: str = Field(description="The id of the outcome it leads to.")
    certain: bool


class FlowNode(Model):
    id: str
    kind: str = Field(description="area, question, class (a classification), tier (an outcome), or start.")
    label: str
    x: int
    y: int
    colour: Colour | None = None
    gate: bool = False
    page: str = ""
    clinical: str = ""
    sign: str = ""


class FlowEdge(Model):
    id: str
    source: str
    target: str
    label: str = ""
    kind: str = ""


class Flowchart(Model):
    """Everything a chatbot can ask and conclude, laid out (src/shalamar/chart.py)."""

    nodes: list[FlowNode]
    edges: list[FlowEdge]


class CaseRoute(Model):
    """The way one case went through its chatbot's chart."""

    steps: list[PathStep]
    findings: list[PathFinding]


class CheckinAnswer(Model):
    question: str
    answer: str


class Checkin(Model):
    """One time a chatbot checks back on a family after a case."""

    status: Literal["scheduled", "sent", "answered", "staff_call", "unanswered", "cancelled"]
    due_at: str
    sent_at: str | None
    answered_at: str | None
    outcome: Outcome | None = Field(description="What it came to, as its chatbot declares it.")
    note: str
    answers: list[CheckinAnswer]


class CaseDetail(Model):
    """One case, as its chatbot gives it (src/shalamar/cases.py): what it decided
    and why, and the conversation. Opening it is recorded in the Audit Log."""

    id: str = Field(description="Its case number, which links use.")
    programme: Programme
    programme_name: str
    case_number: str
    state: Literal["open", "finished", "stopped"]
    outcome: Outcome | None
    told: str = Field(default="", description="The outcome in fuller words than its label, if its chatbot has any.")
    patient: CasePatient
    about: list[str] = Field(default=[], description="What else its chatbot says beside the patient.")
    started_at: str
    last_at: str
    sections: list[CaseSection]
    rules_version: str = Field(description="The rules it was answered with, as its chatbot names them.")
    reasons: list[CaseReason] = Field(description="Why it came to its outcome.")
    cautious: list[CaseReason] = Field(default=[], description="What it only treated as possible, to be safe.")
    conversation: list[ChatMessage]
    route: CaseRoute | None = Field(description="Null for a chatbot that declares no path.")
    questions: dict[str, QuestionHelp] = Field(description="Where each question it was asked comes from.")
    checkins: list[Checkin]
    can_check_in: bool = Field(description="A check-in is waiting, and staff can have it sent now.")
    staff_messages: list[StaffMessage]
    can_stop: bool
    reminders: bool = Field(description="A doctor may add medicine reminders to it.")
    study: bool = Field(description="A doctor may enter their own triage and findings on it, for its study.")
    stopped: bool


class MedicineCourse(Model):
    id: str
    text: str = Field(description="The medicine as the family was told it.")
    status: str
    start_date: str
    end_date: str
    days: int
    times: list[str]
    reminder: Literal["dose", "daily", "both"]
    prescribed_by: str
    entered_by: str
    stopped_by: str
    stopped_at: str | None
    given: int
    missed: int
    daily_all: int
    daily_some: int
    daily_stopped: int
    reaction: int


class HospitalOutcome(Model):
    id: str
    label: str


class DoctorFindings(Model):
    outcome: Outcome | None = Field(description="The doctor's own triage.")
    findings: str
    hospital: HospitalOutcome | None = Field(description="What happened at the hospital.")
    by: str
    at: str


class StudyView(Model):
    """Clinical assessment: the family's opening words, the chatbot's result and the doctor's own, for
    the chatbot's study (src/shalamar/study.py)."""

    opening: str | None = Field(description="The family's opening words, if its chatbot gives them.")
    chatbot: Outcome | None = Field(description="The chatbot's result, once finished.")
    doctor: DoctorFindings | None
    outcomes: list[Outcome] = Field(description="What the doctor may choose from: the chatbot's own results.")
    hospital: list[HospitalOutcome] = Field(description="What may have happened at the hospital; none: not asked.")


class AssessForm(Model):
    """What a blind assessor chooses from for one chatbot (src/shalamar/assess.py)."""

    programme: str
    name: str
    outcomes: list[Outcome] = Field(description="The chatbot's results, as words: never which one it gave.")
    hospital: list[HospitalOutcome]


class AssessRecorded(Model):
    """A recorded assessment: by whom and when; and, to the assessor who recorded it only, what."""

    by: str
    at: str
    mine: bool = Field(description="Recorded by this account: it may edit it.")
    outcome: str | None = Field(description="Only when mine.")
    findings: str = Field(description="Only when mine.")
    hospital: str | None = Field(description="Only when mine.")


class AssessChild(Model):
    """A child found on the Clinician Assessment page: who, and when the case started. Never the chatbot's result."""

    case_number: str
    programme: str
    programme_name: str
    patient: str
    age: str | None
    who: str = Field(description="The family number's last four digits.")
    relation: str
    started_at: str
    recorded: AssessRecorded | None = Field(description="A doctor's triage is recorded: by whom and when.")


class AssessFound(Model):
    found: list[AssessChild]
    today: bool = Field(description="No search: today's patients.")


class AssessDone(Model):
    ok: bool
    case_number: str


class DoctorFindingsIn(Input):
    outcome: str | None = Field(default=None, max_length=40)
    findings: str = Field(default="", max_length=4000)
    hospital: str | None = Field(default=None, max_length=40)


class MedicineView(Model):
    courses: list[MedicineCourse]
    can_prescribe: bool
    default_times: dict[str, list[str]]
    today: str
    max_days: int
    max_per_day: int
    prescriber: str
    reaction_told: str = Field(description="What a family that reports a reaction is told to do, for staff.")


class CourseIn(Input):
    medicine: str = Field(max_length=200)
    strength: str = Field(default="", max_length=100)
    dose: str = Field(max_length=100)
    per_day: int = Field(ge=1, le=24)
    times: list[str] = Field(max_length=24)
    food: Literal["", "before", "after"] = ""
    days: int = Field(ge=1, le=365, description="Checked against the chatbot's limits by the server.")
    start_date: str = Field(max_length=10)
    reminder: Literal["dose", "daily", "both"]
    prescribed_by: str = Field(default="", max_length=200)


class MedicineIn(Input):
    course: CourseIn


class BotPart(Model):
    """A chatbot's own part of the staff pages (src/shalamar/plug.py, Part), for an account that may see it."""

    programme: Programme
    programme_name: str
    id: str
    title: str
    where: Literal["case", "menu"]
    can_act: bool = Field(description="This account may also do something on it.")


class FamilyChatbot(Model):
    programme: str
    name: str
    stopped: bool


class StopIn(Input):
    message: str | None = Field(default=None, max_length=50, description="An agreed message to send, or none.")
    every: bool = Field(False, description="Every chatbot of the family's that this staff member may stop.")


class ResumeIn(Input):
    every: bool = Field(False, description="Every chatbot of the family's that this staff member may resume.")


class SendIn(Input):
    message: str = Field(max_length=50, description="One of the agreed staff messages.")


class DoctorMessageIn(Input):
    text: str = Field(max_length=2000)


class Sent(Ok):
    sent: str | None = None


class DoctorSent(Ok):
    until: str


class Assignment(Model):
    assignee_id: str
    assignee_name: str
    status: str
    assigned_at: str
    assigned_by: str = ""
    note: str = ""
    reviewed_at: str | None = None
    reviewed_by: str = ""


class AssignmentCan(Model):
    take: bool
    review: bool


class AssignmentView(Model):
    """Who is looking after a case, and what this person may do about it (src/shalamar/assign.py)."""

    assignment: Assignment | None
    can: AssignmentCan


class ReviewIn(Input):
    note: str = Field(default="", max_length=500)


# ---- roles and permissions (administrators) --------------------------------------------------


class Spec(Model):
    """Read and sent back whole by the page: unknown fields are refused, as for any input."""

    model_config = ConfigDict(
        json_schema_mode_override="serialization", json_schema_serialization_defaults_required=True, extra="forbid"
    )


class RoleSpec(Spec):
    title: str = Field(max_length=100)
    description: str = Field(max_length=500)
    grants: list[str] = Field(default_factory=list, max_length=100)


class JobTitleSpec(Spec):
    id: str = Field(max_length=50)
    title: str = Field(max_length=150)
    short: str = Field(max_length=40)
    department: str = Field(max_length=50)
    rank: int
    roles: list[str] = Field(default_factory=list, max_length=10)


class AccessPolicy(Spec):
    """Who can do what, in the shape of config/access.yaml."""

    roles: dict[str, RoleSpec]
    departments: dict[str, str]
    job_titles: list[JobTitleSpec]


class AccessView(Model):
    policy: AccessPolicy
    permissions: list[PermissionInfo]
    version: int = Field(description="0 while the agreed set (config/access.yaml) is in use.")
    changed_by: str
    changed_at: str | None
    source: Literal["agreed", "saved"]
    held: dict[str, int] = Field(description="Active accounts holding each role, by role id.")


class AccessChange(Model):
    who: str
    role: str
    status: Literal["added", "removed", "changed"]
    gains: list[str]
    loses: list[str]
    accounts: int = Field(description="Active accounts it applies to now.")


class AccessPreview(Model):
    valid: bool
    problems: list[str] = Field(description="What stops it being saved.")
    changes: list[AccessChange]


class AccessPolicyIn(Input):
    policy: AccessPolicy
    note: str = Field(default="", max_length=1000)


class AccessResetIn(Input):
    note: str = Field(default="", max_length=1000)


class AccessVersion(Model):
    version: int
    changed_by: str
    changed_at: str
    note: str
