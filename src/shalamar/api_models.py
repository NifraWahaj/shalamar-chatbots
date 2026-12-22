"""
The shapes of the typed staff API (/api/v2, src/shalamar/api_v2.py): what each endpoint accepts and
returns. They are the contract with the front end: tools/export_openapi.py writes them to
frontend/openapi.json, and the front end's TypeScript types are generated from that file, so
a change here that the front end does not expect fails its type check instead of a page.

Responses are filtered through these models, so a field the store adds later (a full phone
number, a hash) never reaches a page by accident.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Programme = Literal["paediatrics", "diabetes"]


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
        description="The programmes they work in; administrators see every programme whatever this says."
    )


class Capabilities(Model):
    """What this account may do: one field for each permission in src/shalamar/permissions.py (a test
    keeps the two the same), decided on the server from config/access.yaml, so the pages never
    re-implement the role rules."""

    view_cases: bool
    act_on_cases: bool
    move_case: bool
    use_registry: bool
    see_alerts: bool
    see_admin_alerts: bool
    take_cases: bool
    review_cases: bool
    prescribe_medicine: bool
    read_audit: bool
    export_audit: bool
    manage_staff: bool
    pause_chatbot: bool
    manage_access: bool
    see_system_details: bool
    export_fhir: bool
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


class PauseState(Model):
    paused: Paused | None
    reasons: list[PauseReason]


class SystemStatus(Model):
    state: State = Field(
        description="The whole picture, pause included. For an account without the details, "
        "only a failure counts: a warning is for administrators to look into."
    )
    checked_at: str
    health: Health | None = Field(description="Each check and what it found: administrators only.")
    pause: PauseState


class PauseIn(Input):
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
    assessment_id: str | None
    child_id: str | None
    family: str = Field(description="The family's number by its last four digits only.")
    seen_at: str | None
    seen_by: str
    programme: Programme = "paediatrics"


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
    description: str


class OverviewPerson(Model):
    name: str
    job_title: str


class OverviewRole(Model):
    id: str
    title: str
    description: str
    can: list[str]
    people: list[OverviewPerson]


class RolesOverview(Model):
    """Roles and permissions, Overview (src/shalamar/roles.py)."""

    roles: list[OverviewRole]


class StaffIn(Input):
    username: str = Field(max_length=100)
    name: str = Field(max_length=200)
    roles: list[str] = Field(max_length=10)
    password: str = Field(max_length=1000)
    job_title: str = Field(default="", max_length=50)
    programmes: list[Programme] = Field(default_factory=lambda: list[Programme](["paediatrics"]), max_length=2)


class StaffChange(Input):
    """Only the fields given change."""

    roles: list[str] | None = Field(default=None, max_length=10)
    active: bool | None = None
    password: str | None = Field(default=None, max_length=1000)
    job_title: str | None = Field(default=None, max_length=50)
    programmes: list[Programme] | None = Field(default=None, max_length=2)


# ---- the patient registry -------------------------------------------------------------------


class FamilyNumber(Model):
    phone: str
    relation: str
    state: str
    state_text: str
    code_expired: bool
    consent: str | None


class RegisteredChild(Model):
    id: str
    name: str
    dob: str | None
    mr: str | None
    months: int | None
    on_record: bool
    code_state: Literal["waiting", "active", "expired"] = Field(
        description="The child's own sign-in code (src/shalamar/child_codes.py): waiting, active or expired "
        "(or never given)."
    )
    code_state_text: str
    more_mrs: list[str] = Field(description="Further MR numbers; the first is `mr`.")
    same_as: str | None = Field(description="Another record staff marked as the same child.")
    same_as_name: str | None


class Family(Model):
    phone: str
    mr: str | None
    state: str
    state_text: str
    numbers: list[FamilyNumber]
    # "en" / "ur", or null for a family who has not been asked yet.
    language: str | None = None
    registered_by: str
    registered_at: str | None
    children: list[RegisteredChild]
    programmes: list[Programme] = Field(description="The programmes this number may use.")
    patients: list[RegisteredPatient] = Field(description="The diabetes patient on this number, if any.")


class RegisteredPatient(Model):
    """A patient of a programme other than paediatrics (diabetes), registered at the desk."""

    id: str
    programme: Programme
    name: str
    mr: str
    code_state: str
    code_state_text: str


class PatientIn(Input):
    """A diabetes patient registered at the desk, on the number they will write from."""

    phone: str = Field(max_length=30)
    name: str = Field(max_length=200)
    mr: str = Field(max_length=50)
    patient_agreed: bool = Field(description="The patient has agreed to be registered for the chatbot.")


class ProgrammesIn(Input):
    phone: str = Field(max_length=30)
    programmes: list[Programme] = Field(max_length=2)


class NumberIn(Input):
    phone: str = Field(max_length=30)
    relation: str = Field(default="", max_length=20)


class ChildIn(Input):
    name: str = Field(max_length=200)
    dob: str = Field(max_length=10, description="YYYY-MM-DD")
    mr: str = Field(default="", max_length=50)


class RegisterIn(Input):
    numbers: list[NumberIn] = Field(min_length=1, max_length=3)
    children: list[ChildIn] = Field(max_length=20)
    mr: str = Field(default="", max_length=50)
    confirm_duplicate: bool = False
    parent_agreed: bool = Field(
        default=False,
        description="The front desk told the parent about the study and they agreed to their details being "
        "stored. Required: nothing is stored without it.",
    )


class IssuedCode(Model):
    phone: str
    relation: str
    code: str
    child: str = Field(default="", description="The child this code is for.")
    child_id: str = Field(default="", description="That child's id.")
    qr_url: str = Field(
        default="", description="What this code's QR code opens: WhatsApp with the code typed in; blank: no QR."
    )


class CodesIssued(Ok):
    """One-time codes, shown once to staff to give to the family; never stored as themselves."""

    phone: str
    code: str
    codes: list[IssuedCode]
    code_hours: int
    warnings: list[str] = []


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
    language: str = Field(max_length=2, description="en or ur.")


class AddChildIn(Input):
    family: str = Field(max_length=30, description="Any number in the family.")
    child: ChildIn
    confirm_duplicate: bool = False


class EditChildIn(AddChildIn):
    pass


class ChildAdded(Ok):
    warnings: list[str] = []
    # The new child's own sign-in code, shown once (src/shalamar/child_codes.py).
    phone: str | None = None
    code: str | None = None
    codes: list[IssuedCode] = []
    code_hours: int | None = None


class ChildIdIn(Input):
    family: str = Field(max_length=30, description="Any number in the family.")


class ChildMrIn(ChildIdIn):
    mr: str = Field(max_length=50)


class ChildLinkIn(ChildIdIn):
    same_as: str = Field(max_length=50, description="The other record's MR number (or its id).")


# ---- hospital announcements (src/shalamar/announcements.py) ---------------------------------

Audience = Literal["all", "family", "child"]


class AudienceIn(Input):
    audience: Audience
    family: str = Field(default="", max_length=30, description="The family's number, for 'family'.")
    child_id: str = Field(default="", max_length=60, description="The child, for 'child'.")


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


class RecipientFamily(Model):
    phone: str
    label: str


class RecipientChild(Model):
    id: str
    name: str
    mr: str | None
    phone: str


class Recipients(Model):
    families: list[RecipientFamily]
    children: list[RecipientChild]


class FamilyRemoved(Ok):
    numbers: int
    children: int
    assessments: int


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
    family: str = Field(description="The family's number by its last four digits only.")
    child: str
    case: str = Field(description="The case to open, if the entry belongs to one.")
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


# ---- result messages (shared with the families' web app) ---------------------------------------


class HomeCare(Model):
    heading: str
    steps: list[str]


class ReturnAdvice(Model):
    heading: str
    signs: list[str]


class FollowUp(Model):
    lines: list[str]


# ---- triage cases ---------------------------------------------------------------------------

Colour = Literal["pink", "yellow", "green"]


class CaseAssignee(Model):
    assignee_id: str
    assignee_name: str
    status: str = Field(description="taken, assigned, escalated or reviewed.")


class CaseCheckin(Model):
    status: str
    outcome: str | None
    due_at: str | None = None
    note: str = ""


class DoctorChat(Model):
    """A doctor talking to the family directly, until `until`."""

    by: str
    until: str


class CaseSummary(Model):
    """One conversation in the list: initials and a case number, never a name or MR number (the
    case page has those). Paediatric and diabetes cases alike (src/shalamar/programmes.py)."""

    id: str
    programme: Programme
    case_number: str = Field(description="P-0001 for paediatrics, D-0001 for diabetes.")
    outcome_label: str | None = Field(
        description="A diabetes outcome in words (its tier); null for paediatrics, whose `colour` says it."
    )
    needs_review: bool = Field(description="The diabetes chatbot could not decide and asks for a clinician.")
    family: str = Field(description="Groups a family's conversations; not a phone number.")
    who: str = Field(description="The family's number by its last four digits only.")
    relation: str
    child: str = Field(description="Initials only: the child's, or the diabetes patient's.")
    child_id: str
    child_months: int | None
    on_record: bool
    mr: str | None = Field(description="Never sent in the list (null); the case page has it.")
    state: str
    colour: Colour | None = Field(description="What the family was told. Never changed afterwards.")
    rules_version: str | None = Field(
        default=None, description="The rulebook the outcome was decided under; null if before versions were kept."
    )
    differs_today: Colour | None = Field(
        default=None,
        description="What today's rules would give the same answers, only where it differs from `colour`.",
    )
    not_covered: bool
    escalated: bool
    whatsapp: bool
    started_at: str
    last_at: str
    completed_at: str | None
    stopped_at: str | None
    since_stop: int = Field(description="Family messages since staff stopped the chatbot.")
    cannot_go_at: str | None = Field(description="When the family said they cannot get to the emergency.")
    answers: int
    assignment: CaseAssignee | None
    checkin: CaseCheckin | None
    doctor: DoctorChat | None


class Option(Model):
    id: str | None = None
    label: str
    description: str | None = None


class ChatNote(Model):
    """What was taken from a parent's message: an answer, or a reply to the doctor."""

    kind: str
    label: str
    value: str
    quote: str = ""


class ChatData(Model):
    options: list[Option] | None = None
    image: str | None = None
    by: str | None = None
    colour: Colour | None = None
    header: str | None = None
    action: str | None = None


class ChatMessage(Model):
    direction: Literal["in", "out"]
    kind: str = ""
    text: str = ""
    at: str | None = None
    sign: str | None = Field(default=None, description="The question it asked, for the guideline help.")
    notes: list[ChatNote] = []
    data: ChatData | None = None


class PathStep(Model):
    sign: str
    question: str
    answer: str
    present: bool | None
    unsure: bool
    how: str
    quote: str
    at: str | None = None
    changed_from: str | None = None


class Finding(Model):
    name: str
    colour: str
    certain: bool


class Reason(Model):
    title: str
    text: str
    page: str
    clinical: str
    colour: str
    certain: bool | None = None


class Headline(Model):
    text: str
    colour: str
    finished: bool
    settled: bool


class Story(Model):
    headline: Headline
    reasons: list[Reason]
    cautious: list[Reason]
    age: float | None = None


class CheckinAnswer(Model):
    question: str
    answer: str


class Checkin(Model):
    status: str
    due_at: str
    sent_at: str | None
    answered_at: str | None
    outcome: str | None
    note: str
    answers: list[CheckinAnswer]


class CaseMove(Model):
    """A time this check was moved to a different child (src/shalamar/movecase.py)."""

    at: str
    by: str = Field(description="The username of the staff member who moved it.")
    was: str = Field(description="The child it was on.")
    now: str = Field(description="The child it was moved to.")


class Sibling(Model):
    """Another child in the same family, that a check may be moved to."""

    id: str
    name: str
    dob: str


class MoveIn(Model):
    child_id: str = Field(description="The child in the same family to move this check to.")


class MoveView(Model):
    moves: list[CaseMove]
    siblings: list[Sibling]


class CasePatient(Model):
    """Who a case is about, on its case page only (opening it is recorded in the Audit Log)."""

    name: str
    mr: str | None
    who: str = Field(default="", description="The number by its last four digits only.")


class DiabetesDecision(Model):
    tier: int | None
    tier_label: str
    rule_id: str | None
    reason_code: str | None
    via: str | None
    needs_review: bool
    at: str | None


class DiabetesMessage(Model):
    direction: Literal["in", "out"]
    kind: str
    text: str
    options: list[str] = []
    at: str | None


class DiabetesCase(Model):
    """One diabetes check for its case page: the patient, the conversation, and the tier with the
    rule that decided it (the diabetes chatbot's own rules, Revision 2)."""

    id: str
    case_number: str
    patient: CasePatient
    state: str
    tier: int | None
    tier_label: str
    outcome_label: str | None
    rule_id: str | None
    reason_code: str | None
    needs_review: bool
    started_at: str | None
    last_at: str | None
    decisions: list[DiabetesDecision]
    chat: list[DiabetesMessage]


class CaseDetail(Model):
    """One conversation: its path through the chart, the conversation, and what came after."""

    id: str
    state: str
    finished: bool
    outcome: str = Field(description="What the family was told (finished), or the outcome so far.")
    rules_version: str | None = Field(default=None, description="The rulebook the outcome was decided under.")
    immunisation: bool | str | None
    steps: list[PathStep]
    findings: list[Finding]
    story: Story
    chat: list[ChatMessage]
    checkins: list[Checkin]
    moves: list[CaseMove] = Field(default_factory=list, description="Shown on the case, so a move is never silent.")
    patient: CasePatient = Field(description="The child's full name and MR number: on the case page only.")
    siblings: list[Sibling] = Field(default_factory=list, description="The other children this check could belong to.")


class FlowNode(Model):
    id: str
    kind: str = Field(description="area, question, class (a classification), tier (an outcome), or start.")
    label: str
    x: int
    y: int
    colour: str = ""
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
    """The whole IMNCI chart the rules make, laid out."""

    nodes: list[FlowNode]
    edges: list[FlowEdge]


class HelpRule(Model):
    name: str
    area: str = ""
    colour: str | None
    source: str
    page: int | None


class GuidelineHelp(Model):
    """Where a question comes from: the rules that use it, and the booklet's pages."""

    question: str
    records: str = ""
    who: str = ""
    rules: list[HelpRule]
    pages: list[int]


class StaffMessage(Model):
    id: str
    label: str
    text: str


class StopIn(Input):
    message: str | None = Field(default=None, max_length=50, description="An agreed message to send, or none.")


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
    escalated_from: str = ""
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


class DoctorFindings(Model):
    colour: Literal["pink", "yellow", "green"] | None = Field(description="The doctor's own triage.")
    findings: str
    outcome: Literal["admitted", "sent_home", "referred"] | None = Field(
        default=None, description="What happened at the hospital: admitted, treated and sent home, or referred."
    )
    by: str
    at: str


class StudyView(Model):
    """Clinical assessment: the presenting complaint, the chatbot's result and the clinician's (src/shalamar/study.py)."""

    parent_words: str = Field(description="The parent's answer to the opening question; never part of the result.")
    chatbot: Literal["pink", "yellow", "green"] | None = Field(description="The chatbot's result, once finished.")
    doctor: DoctorFindings | None
    can_enter: bool


class DoctorFindingsIn(Input):
    colour: Literal["pink", "yellow", "green"] | None = None
    findings: str = Field(default="", max_length=4000)
    outcome: Literal["admitted", "sent_home", "referred"] | None = None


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


class MedicineView(Model):
    courses: list[MedicineCourse]
    can_prescribe: bool
    default_times: dict[str, list[str]]
    today: str
    max_days: int
    prescriber: str


class CourseIn(Input):
    medicine: str = Field(max_length=200)
    strength: str = Field(default="", max_length=100)
    dose: str = Field(max_length=100)
    per_day: int = Field(ge=1, le=6)
    times: list[str] = Field(max_length=3)
    food: Literal["", "before", "after"] = ""
    days: int = Field(ge=1, le=365, description="Checked against the rules' limit by the server.")
    start_date: str = Field(max_length=10)
    reminder: Literal["dose", "daily", "both"]
    prescribed_by: str = Field(default="", max_length=200)


class MedicineIn(Input):
    course: CourseIn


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
