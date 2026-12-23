"""
The paediatric chatbot's shapes in the staff API (bots/paediatrics/src/shalamar_paediatrics/api.py): its case page,
the IMNCI chart and help, clinician triage, medicine, and the children in the Patient Registry. Part of
the same contract with the front end as src/shalamar/api_models.py.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from shalamar.api_models import CasePatient, Colour, Input, Model, Ok, Programme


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
        description="The child's own sign-in code (bots/paediatrics/src/shalamar_paediatrics/child_codes.py): waiting, active or expired "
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


class AddChildIn(Input):
    family: str = Field(max_length=30, description="Any number in the family.")
    child: ChildIn
    confirm_duplicate: bool = False


class EditChildIn(AddChildIn):
    pass


class ChildAdded(Ok):
    warnings: list[str] = []
    # The new child's own sign-in code, shown once (bots/paediatrics/src/shalamar_paediatrics/child_codes.py).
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


class HomeCare(Model):
    heading: str
    steps: list[str]


class ReturnAdvice(Model):
    heading: str
    signs: list[str]


class FollowUp(Model):
    lines: list[str]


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
    """A time this check was moved to a different child (bots/paediatrics/src/shalamar_paediatrics/movecase.py)."""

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
    on_record: bool = Field(description="The child was registered by staff (else added in the chat).")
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


class DoctorFindings(Model):
    colour: Literal["pink", "yellow", "green"] | None = Field(description="The doctor's own triage.")
    findings: str
    outcome: Literal["admitted", "sent_home", "referred"] | None = Field(
        default=None, description="What happened at the hospital: admitted, treated and sent home, or referred."
    )
    by: str
    at: str


class StudyView(Model):
    """Clinical assessment: the presenting complaint, the chatbot's result and the clinician's (bots/paediatrics/src/shalamar_paediatrics/study.py)."""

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
