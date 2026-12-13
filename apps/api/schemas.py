"""Typed request bodies for /api/v1."""
from __future__ import annotations

from datetime import date, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BirthInput(Strict):
    birth_date: date
    birth_time: time
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    latitude: float = Field(ge=-66, le=66)
    longitude: float = Field(ge=-180, le=180)
    fold: Literal[0, 1] | None = None
    ayanamsha: Literal["lahiri", "raman", "kp", "kp_new", "true_chitra", "yukteshwar", "jn_bhasin"] = "lahiri"
    node_type: Literal["mean", "true"] = "mean"
    birth_time_uncertainty_minutes: float = Field(default=0, ge=0, le=720)
    birth_time_accuracy: Literal["exact", "approximate", "unknown"] = "exact"


class PanchangRequest(Strict):
    date: date
    time: time
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    latitude: float = Field(ge=-66, le=66)
    longitude: float = Field(ge=-180, le=180)
    fold: Literal[0, 1] | None = None
    ayanamsha: Literal["lahiri", "raman", "kp", "kp_new", "true_chitra", "yukteshwar", "jn_bhasin"] = "lahiri"


class ReadingIn(Strict):
    answers: dict[str, str] = Field(default_factory=dict, max_length=20)
    language: Literal["en", "hi", "hinglish"] = "hinglish"


class MindPlainIn(Strict):
    means: dict[str, float] = Field(max_length=5)
    language: Literal["en", "hi", "hinglish"] = "hinglish"


class BacktestEventIn(Strict):
    on: date
    domain: Literal["career", "marriage", "children", "education", "money", "property", "health", "travel", "loss", "siblings", "parents"]
    text: str = Field(default="", max_length=120)


class BacktestIn(Strict):
    birth: BirthInput
    events: list[BacktestEventIn] = Field(min_length=1, max_length=100)
    language: Literal["en", "hi", "hinglish"] = "en"


class MuhurtaFindIn(Strict):
    start: date
    days: int = Field(default=7, ge=1, le=31)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    latitude: float = Field(ge=-66, le=66)
    longitude: float = Field(ge=-180, le=180)
    birth_nakshatra: str | None = Field(default=None, max_length=40)
    birth_rashi: str | None = Field(default=None, max_length=20)
    from_time: time | None = None


class KPRequest(Strict):
    birth: BirthInput
    kp_ayanamsha: Literal["kp", "kp_new"] = "kp"


class HoraryRequest(Strict):
    number: int = Field(ge=1, le=249)
    date: date
    time: time
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    latitude: float = Field(ge=-66, le=66)
    longitude: float = Field(ge=-180, le=180)
    fold: Literal[0, 1] | None = None
    kp_ayanamsha: Literal["kp", "kp_new"] = "kp"


class WesternRequest(Strict):
    birth: BirthInput
    house_system: Literal["placidus", "koch", "regiomontanus", "campanus", "porphyry", "equal", "whole_sign",
                          "alcabitius", "topocentric", "morinus", "sripati"] = "placidus"


class SynastryRequest(Strict):
    a: BirthInput
    b: BirthInput


class ProgressionRequest(Strict):
    birth: BirthInput
    target_date: date


class TransitRequest(Strict):
    birth: BirthInput
    transit_date: date
    transit_time: time = time(12, 0)
    transit_timezone: str = Field(default="UTC", min_length=1, max_length=64)
    horizon_years: int = Field(default=10, ge=1, le=60)


class AiPolicyIn(Strict):
    allow_automated: bool
    allowed_purposes: list[str] = Field(default_factory=list, max_length=20)
    monthly_budget: float = Field(ge=0, le=1_000_000)
    currency: str = Field(default="USD", min_length=3, max_length=8)


class AiRequestIn(Strict):
    purpose: str = "claim_extraction"
    source_id: str
    chunk_id: int
    provider: str = Field(default="manual", max_length=40)


class AiKeyIn(Strict):
    key: str = Field(min_length=1, max_length=400)
    remember: bool = False


class BookSearchIn(Strict):
    """A Book Hunter search. At least one of query/title/author/isbn/subjects/publisher."""
    query: str | None = Field(default=None, max_length=300)
    title: str | None = Field(default=None, max_length=300)
    author: str | None = Field(default=None, max_length=200)
    isbn: str | None = Field(default=None, max_length=20)
    subjects: list[str] = Field(default_factory=list, max_length=8)
    publisher: str | None = Field(default=None, max_length=200)
    language: Literal["en", "hi", "sa", "ur", "bn", "ta", "te", "mr", "gu", "kn", "ml", "pa", "fr", "de", "es",
                      "it"] | None = None
    year_from: int | None = Field(default=None, ge=1000, le=2100)
    year_to: int | None = Field(default=None, ge=1000, le=2100)
    formats: list[Literal["pdf", "epub", "txt"]] = Field(default_factory=list, max_length=3)
    providers: list[Literal["internet_archive", "open_library", "google_books", "doab"]] = Field(
        default_factory=lambda: ["internet_archive", "open_library", "google_books", "doab"], min_length=1, max_length=4)
    results_per_provider: int | None = Field(default=None, ge=1, le=40)
    deep_search: bool = False
    downloadable_only: bool = False

    @model_validator(mode="after")
    def _check(self) -> "BookSearchIn":
        from services.book_hunter.providers import isbn_ok
        for name in ("query", "title", "author", "publisher", "isbn"):
            v = getattr(self, name)
            if v is not None:
                v = " ".join(v.split())
                setattr(self, name, v or None)
        self.subjects = [s for s in (" ".join(x.split())[:100] for x in self.subjects) if s]
        if not any((self.query, self.title, self.author, self.isbn, self.subjects, self.publisher)):
            raise ValueError("Type a book, author, ISBN or subject")
        if self.query is not None and len(self.query) < 2:
            raise ValueError("The search text is too short")
        if self.isbn and not isbn_ok(self.isbn):
            raise ValueError("ISBN must be a valid ISBN-10 or ISBN-13 (check digit included)")
        if self.year_from is not None and self.year_to is not None and self.year_from > self.year_to:
            raise ValueError("year_from must not be after year_to")
        self.providers = list(dict.fromkeys(self.providers))
        self.formats = list(dict.fromkeys(self.formats))
        return self


class MatchingIn(Strict):
    bride: BirthInput
    groom: BirthInput
    language: Literal["en", "hi", "hinglish"] = "en"


class VastuRoomIn(Strict):
    room: str = Field(min_length=1, max_length=40)
    cell: str = Field(pattern=r"^[0-2],[0-2]$")


class VastuIn(Strict):
    layout: Literal["residential", "workspace", "commercial"] = "residential"
    bearing: float = Field(default=0, ge=0, lt=360)
    rooms: list[VastuRoomIn] = Field(default_factory=list, max_length=30)
    site: dict[str, str] | None = None
    language: Literal["en", "hi", "hinglish"] = "en"


class BigFiveIn(Strict):
    answers: dict[str, int]
    label: str = Field(default="", max_length=100)


class HabitIn(Strict):
    cue: str = Field(min_length=1, max_length=200)
    action: str = Field(min_length=1, max_length=200)
    area: str = Field(default="", max_length=60)


class HabitPatch(Strict):
    active: bool | None = None


class HabitLogIn(Strict):
    day: date
    done: bool
    reflection: str = Field(default="", max_length=1000)


class ReportEventIn(Strict):
    on: date | None = None
    text: str = Field(min_length=1, max_length=200)


class ReportGoalIn(Strict):
    text: str = Field(min_length=1, max_length=200)
    target_date: date | None = None


class MeriReportIn(Strict):
    """Everything is optional: the report uses whatever is given."""
    name: str | None = Field(default=None, max_length=200)
    birth_date: date | None = None
    birth_time: time | None = None
    birth_time_accuracy: Literal["exact", "approximate", "unknown"] | None = None
    latitude: float | None = Field(default=None, ge=-66, le=66)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    timezone: str | None = Field(default=None, max_length=64)
    numerology_system: Literal["pythagorean", "chaldean"] = "pythagorean"
    big_five: dict[str, int] | None = None
    home: VastuIn | None = None
    past_events: list[ReportEventIn] = Field(default_factory=list, max_length=20)
    goals: list[ReportGoalIn] = Field(default_factory=list, max_length=10)
    partner: BirthInput | None = None
    my_role: Literal["bride", "groom"] = "bride"
    language: Literal["en", "hi", "hinglish"] = "hinglish"
    palm_answers: dict[str, str] = Field(default_factory=dict, max_length=20)
    face_answers: dict[str, str] = Field(default_factory=dict, max_length=20)

    @model_validator(mode="after")
    def _check(self) -> "MeriReportIn":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Give both latitude and longitude, or neither")
        if self.birth_date and not 1800 <= self.birth_date.year <= 2200:
            raise ValueError("Birth year must be between 1800 and 2200")
        return self


class BookListImportIn(Strict):
    """A whole book list. Each item: category, title, status, note, buy_from, sources (title beginnings)."""
    items: list[dict] = Field(max_length=2000)
    replace: bool = False


class BookListItemIn(Strict):
    category: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=300)
    status: str = "to_buy"
    note: str = Field(default="", max_length=1000)
    buy_from: str = Field(default="", max_length=200)


class BookListItemPatch(Strict):
    status: str | None = None
    note: str | None = Field(default=None, max_length=1000)
    buy_from: str | None = Field(default=None, max_length=200)
    source_ids: list[str] | None = Field(default=None, max_length=50)


class AskIn(Strict):
    question: str = Field(min_length=3, max_length=1000)
    language: str = "hinglish"
    provider: str | None = None
    source_ids: list[str] | None = Field(default=None, max_length=50)
    expand: bool = True


class SourceMetadataIn(Strict):
    subject: str | None = None
    author: str | None = None
    translator: str | None = None
    edition: str | None = None
    year: str | None = None
    language: str | None = None
    tradition: str | None = None
    notes: str | None = None


class BatchIn(Strict):
    source_id: str
    provider: str | None = None


class AcceptAllIn(Strict):
    kinds: list[str] = Field(default_factory=lambda: ["claim", "rule"])


class ActiveProviderIn(Strict):
    provider: str


class ProviderConfigIn(Strict):
    model: str | None = Field(default=None, max_length=200)
    privacy: str | None = Field(default=None, max_length=40)


class SwitchesIn(Strict):
    enable_media: bool | None = None
    enable_url_ingestion: bool | None = None
    book_hunter_enabled: bool | None = None
    book_hunter_allow_noncommercial: bool | None = None
    book_hunter_allow_no_derivatives: bool | None = None
    max_upload_mb: int | None = None
    backup: bool | None = None
    outcome_reminders: bool | None = None


class LicenceIn(Strict):
    choice: str


class AiChartRequestIn(Strict):
    birth: BirthInput
    language: str = "hinglish"
    provider: str = Field(default="manual", max_length=40)


class AiAnswerIn(Strict):
    text: str = Field(min_length=1, max_length=100_000)


class NumerologyIn(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    birth_date: date | None = None
    system: str = "pythagorean"
    lo_shu_add_moolank_bhagyank: bool = True
    language: Literal["en", "hi", "hinglish"] = "en"


class SavingsRangeIn(Strict):
    inputs: dict
    ranges: dict[str, dict]
    runs: int = Field(default=2000, ge=100, le=20000)
    seed: int = Field(default=1, ge=0, le=2**31 - 1)


class VarshaphalRequest(Strict):
    birth: BirthInput
    year: int = Field(ge=1800, le=2199)
    latitude: float | None = Field(default=None, ge=-66, le=66)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)


class TransitCalendarRequest(Strict):
    birth: BirthInput
    year: int = Field(ge=1800, le=2199)
    month: int | None = Field(default=None, ge=1, le=12)
    include_moon: bool = False


class ScheduledTaskIn(Strict):
    interval_hours: int = Field(ge=1, le=8760)
    enabled: bool


class DashaRunningRequest(Strict):
    birth: BirthInput
    at_date: date
    at_time: time = time(12, 0)
    at_timezone: str = Field(default="UTC", min_length=1, max_length=64)


class ChartRenderIn(Strict):
    houses: list[dict] = Field(min_length=1, max_length=12)
    style: str = "north"
    title: str = Field(default="Chart", max_length=60)


class ChartRequest(BirthInput):
    save: bool = False
    persona_id: str | None = None


class PersonaVersionIn(Strict):
    alias: str = Field(min_length=1, max_length=100)
    context: dict = Field(default_factory=dict)
    birth: BirthInput | None = None


class PersonaIn(PersonaVersionIn):
    consent_store_profile: bool = False
    profile_of: Literal["self", "other"] = "self"
    third_party_authorized: bool = False
    authorization_note: str | None = Field(default=None, max_length=300)


class LifeEventIn(Strict):
    title: str = Field(min_length=1, max_length=300)
    domain: str
    description: str | None = Field(default=None, max_length=2000)
    date_start: str | None = Field(default=None, max_length=10)
    date_end: str | None = Field(default=None, max_length=10)
    date_precision: str = "day"
    evidence_state: str = "self-reported"
    evidence_note: str | None = Field(default=None, max_length=500)


class GoalIn(Strict):
    title: str = Field(min_length=1, max_length=300)
    domain: str
    description: str | None = Field(default=None, max_length=2000)
    target_date: str | None = Field(default=None, max_length=10)
    status: str = "active"


class FactIn(Strict):
    key: str = Field(min_length=1, max_length=100)
    value: str = Field(min_length=1, max_length=1000)
    valid_from: str | None = Field(default=None, max_length=10)
    valid_to: str | None = Field(default=None, max_length=10)
    evidence_state: str = "self-reported"
    evidence_note: str | None = Field(default=None, max_length=500)


class RetractIn(Strict):
    reason: str = Field(min_length=1, max_length=500)


class ConsentIn(Strict):
    purpose: str


class UrlJobIn(Strict):
    url: str = Field(min_length=8, max_length=2000)
    title: str = Field(min_length=1, max_length=300)
    classification: str = "unreviewed"


class EdgeIn(Strict):
    source_id: str
    subject: str = Field(min_length=1, max_length=200)
    predicate: str = Field(min_length=1, max_length=200)
    object: str = Field(min_length=1, max_length=200)
    locator: str = Field(min_length=1, max_length=200)


class EntityIn(Strict):
    type: str
    name: str = Field(min_length=1, max_length=200)
    aliases: list[str] = Field(default_factory=list, max_length=20)


class AliasIn(Strict):
    alias: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=300)


class MergeIn(Strict):
    into_id: str


class EndRef(Strict):
    id: str | None = None
    type: str | None = None
    name: str | None = Field(default=None, max_length=200)


class ClaimIn(Strict):
    subject: EndRef
    predicate: str
    predicate_label: str | None = Field(default=None, max_length=200)
    object: EndRef
    claim_type: str
    school: str | None = Field(default=None, max_length=100)
    statement: str | None = Field(default=None, max_length=1000)
    source_id: str
    locator: str = Field(min_length=1, max_length=200)
    valid_from: str | None = None
    valid_to: str | None = None


class ReviewIn(Strict):
    decision: str
    note: str | None = Field(default=None, max_length=1000)


class ClaimLinkIn(Strict):
    from_claim_id: str
    to_claim_id: str
    relation: str
    note: str | None = Field(default=None, max_length=1000)


class RuleVersionIn(Strict):
    condition: dict
    exceptions: list[dict] = Field(default_factory=list, max_length=20)
    interpretation: str | None = Field(default=None, max_length=2000)
    source_id: str | None = None
    locator: str | None = Field(default=None, max_length=200)


class RuleIn(RuleVersionIn):
    rule_key: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    school: str = Field(min_length=1, max_length=100)
    kind: str = "general"


class RuleReviewIn(Strict):
    decision: str
    note: str | None = Field(default=None, max_length=1000)


class RuleEvaluateIn(Strict):
    birth: BirthInput
    rule_keys: list[str] | None = Field(default=None, max_length=200)
    include_candidates: bool = False


class UncertaintyIn(Strict):
    birth: BirthInput
    step_minutes: float = Field(default=2.0, ge=0.25, le=60)
    time_unknown: bool = False


class ReportIn(Strict):
    persona_id: str | None = None
    birth: BirthInput | None = None
    depth: str = "standard"
    language: str = "hinglish"
    transit_date: date | None = None
    regenerated_from: str | None = None


class SavingsIn(Strict):
    inputs: dict
    variants: dict[str, dict] = Field(default_factory=dict)
    save: bool = False
    persona_id: str | None = None
    label: str | None = Field(default=None, max_length=200)


class MilestoneIn(Strict):
    inputs: dict
    save: bool = False
    persona_id: str | None = None
    label: str | None = Field(default=None, max_length=200)


class FeedbackIn(Strict):
    type: str
    text: str = Field(min_length=1, max_length=4000)
    target_type: str = "application"
    target_id: str | None = Field(default=None, max_length=100)
    details: dict = Field(default_factory=dict)


class FeedbackStatusIn(Strict):
    status: str
    resolution: str | None = Field(default=None, max_length=2000)


class CandidateIn(Strict):
    kind: str
    title: str = Field(min_length=1, max_length=300)
    rationale: str = Field(min_length=1, max_length=4000)
    proposed_change: dict
    feedback_ids: list[str] = Field(default_factory=list, max_length=50)


class EvaluationIn(Strict):
    method: str = Field(min_length=1, max_length=2000)
    result: str = Field(min_length=1, max_length=4000)
    supports_change: bool
    metric_name: str | None = Field(default=None, max_length=100)
    metric_before: float | None = None
    metric_after: float | None = None
    held_out: bool = False


class DecisionIn(Strict):
    decision: str
    note: str = Field(min_length=1, max_length=2000)
    override_negative_evaluation: bool = False


class AppliedIn(Strict):
    reference: str = Field(min_length=1, max_length=500)


class RollbackIn(Strict):
    to_version: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=1000)


class ExperimentIn(Strict):
    protocol: dict


class EnrolIn(Strict):
    forecast_id: str
    arm: str = Field(min_length=1, max_length=2)
    case_key: str = Field(min_length=1, max_length=200)


class ConcludeIn(Strict):
    finding: str
    summary: str = Field(min_length=1, max_length=4000)


class AbandonIn(Strict):
    reason: str = Field(min_length=1, max_length=2000)


class ForecastFields(Strict):
    question: str = Field(min_length=1, max_length=1000)
    criteria: str = Field(min_length=1, max_length=4000)
    deadline: str
    window_start: str | None = None
    category: str = "experimental"
    probability: float | None = Field(default=None, ge=0, le=1)
    baseline: float | None = Field(default=None, ge=0, le=1)
    basis: str = Field(min_length=1, max_length=4000)


class ForecastIn(ForecastFields):
    persona_id: str


class VoidIn(Strict):
    state: str
    reason: str = Field(min_length=1, max_length=1000)


class OutcomeReviewIn(Strict):
    verdict: str
    basis: str = Field(min_length=1, max_length=2000)
    adjudicator: str = Field(min_length=1, max_length=200)
    evidence_source_id: str | None = None


class OutcomeIn(Strict):
    occurred: bool
    evidence: str = Field(min_length=1, max_length=4000)
    actual_date: date | None = None


class AssistantChatIn(Strict):
    language: Literal["hinglish", "en", "hi"] = "hinglish"
    persona_id: str | None = None


class AssistantMessageIn(Strict):
    text: str = Field(min_length=1, max_length=4000)


class LoginIn(Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordIn(Strict):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)
