import re
from uuid import UUID, uuid4
from typing import Literal, Annotated
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    HttpUrl,
    TypeAdapter,
    model_validator,
    field_validator,
)

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)
]
Terms = Annotated[list[Text], Field(max_length=100)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, str_max_length=30000
    )

    @field_validator("*", mode="before")
    @classmethod
    def clean(cls, v):
        if isinstance(v, str) and re.search(
            r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", v
        ):
            raise ValueError("Remove control characters")
        return v

    @classmethod
    def row(cls, data):
        """Read a database row, ignoring columns this version doesn't know."""
        return cls.model_validate({k: data[k] for k in cls.model_fields if k in data})


def url(v):
    if v:
        parsed = TypeAdapter(HttpUrl).validate_python(v)
        if parsed.username or parsed.password:
            raise ValueError("Use public links")
        return str(parsed)
    return ""


# ---- Profiles and projects


class Personal(Strict):
    full_name: Text
    email: Text
    phone: str = ""
    location: str = ""
    linkedin: str = ""
    github: str = ""
    x: str = ""
    portfolio: str = ""
    _check = field_validator("linkedin", "github", "x", "portfolio")(url)


class Education(Strict):
    school: Text
    degree: Text
    location: str = ""
    date: str = ""


class Cert(Strict):
    name: Text
    date: str = ""


class Record(Strict):
    id: str = Field(default_factory=lambda: str(uuid4()))

    @field_validator("id")
    @classmethod
    def valid(cls, v):
        return str(UUID(v))


class Job(Record):
    """A job this person held. Work projects sit under one of these on the resume."""

    company_name: Annotated[Short, Field(min_length=1)]
    role_title: Annotated[Short, Field(min_length=1)]
    location: Short = ""
    start_date: Annotated[str, Field(max_length=60)] = ""
    end_date: Annotated[str, Field(max_length=60)] = ""


class Employment(Strict):
    """What is this person's own about a shared project: the job a work project goes under and
    their part in it, or their link to a personal one."""

    job_id: str = ""
    part: str = Field(default="", max_length=600)
    repo_url: str = ""
    no_link: bool = False  # They said they don't have one, so the app stops asking.
    # Entries made before jobs existed keep their details here.
    company_name: Short = ""
    role_title: Short = ""
    start_date: str = Field(default="", max_length=60)
    end_date: str = Field(default="", max_length=60)
    _check = field_validator("repo_url")(url)


class Template(Record):
    employment: dict[str, Employment] = Field(default_factory=dict)
    jobs: list[Job] = Field(default_factory=list, max_length=20)
    profile_name: Text = "default"
    personal_info: Personal
    base_summary: str = Field(max_length=1000)
    base_skills: dict[Text, Terms]
    education: list[Education]
    certifications: list[Cert]
    other_sections: dict[Text, Terms] | None = None
    updated_at: str | None = None


class Project(Record):
    project_name: Text
    description: Text
    impact: Text | None = None
    tech_stack: Terms
    project_type: Literal["professional", "personal"]
    repo_url: str | None = None
    company_name: str | None = None
    role_title: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    created_at: str | None = None
    owner_id: str | None = None

    @model_validator(mode="after")
    def links(self):
        if self.repo_url and self.project_type != "personal":
            raise ValueError("Only personal projects can have links")
        self.repo_url = url(self.repo_url) or None
        return self


# ---- What each agent returns


class Need(Strict):
    """One thing the employer will screen for."""

    phrase: Text
    also: list[str]
    kind: Literal["skill", "practice", "people", "domain", "qualification"]
    weight: Literal["must", "important", "nice"]


class JobAd(Strict):
    job_title: str
    role: str
    seniority: str
    location: str
    needs: list[Need]


class Proof(Strict):
    need: str
    strength: Literal["direct", "related"]
    quote: str


class ProjectProofs(Strict):
    project: str
    proofs: list[Proof]


class Matches(Strict):
    projects: list[ProjectProofs]


class Choice(Strict):
    id: str
    reason: str


class Selected(Strict):
    chosen: list[Choice]


class PlannedWord(Strict):
    need: str
    project: str
    say: str
    use: Literal["core", "background"]


class PlannedProject(Strict):
    project: str
    angle: str
    bullets: int


class Plan(Strict):
    keywords: list[PlannedWord]
    projects: list[PlannedProject]


class Line(Strict):
    text: Text
    proof: list[str]


class WrittenProject(Strict):
    project: str
    bullets: list[Line]


class Group(Strict):
    name: Text
    items: Terms


class Written(Strict):
    summary: Line
    projects: list[WrittenProject]
    skills: list[Group]


class Rewrite(Strict):
    id: str
    text: Text
    proof: list[str]


class Rewrites(Strict):
    lines: list[Rewrite]


class Claim(Strict):
    says: str
    quote: str


class Verdict(Strict):
    id: str
    claims: list[Claim]
    verdict: Literal["ok", "wrong", "unsupported"]
    problem: str
    fix: str


class Review(Strict):
    lines: list[Verdict]


class Note(Strict):
    id: str
    reads: Literal["ok", "forced", "stacked", "generic", "weak"]
    better: str


class Style(Strict):
    lines: list[Note]


class Patch(Strict):
    path: str
    value: Text


class Suggestions(Strict):
    patches: list[Patch]
    message: str


class Imported(Strict):
    description: Text
    impact: str
    tech_stack: list[str]
    quote: str


# ---- What the browser sends


Mode = Literal["guided", "instant"]


class Switch(Strict):
    """Who decides: the person at every step, or the agents."""

    mode: Mode


class JobText(Strict):
    raw_jd_text: str = Field(min_length=10, max_length=30000)
    optional_skills_input: str = Field(default="", max_length=2000)
    optional_projects_input: str = Field(default="", max_length=3000)
    mode: Mode = "guided"


class Start(JobText):
    profile_id: str


class NeedChoice(Strict):
    id: str = Field(max_length=40)
    phrase: Text
    weight: Literal["must", "important", "nice"]
    on: bool = True


class Answer(Strict):
    question: str = Field(max_length=400)
    answer: str = Field(max_length=1000)


class Approval(Strict):
    job_title: Short
    needs: list[NeedChoice] = Field(max_length=100)
    confirmed: list[str] = Field(max_length=100)
    answers: list[Answer] = Field(default_factory=list, max_length=12)
    mode: Mode | None = None


class Selection(Strict):
    action: Literal["replace", "repick", "reset", "save", "draft"]
    keep: list[str] = Field(max_length=5)
    excluded: list[str]
    steering: str = Field(max_length=1500)
    manual: list[Project] = Field(default_factory=list, max_length=20)
    results: dict[str, Annotated[str, Field(max_length=600)]] = Field(
        default_factory=dict
    )
    mode: Mode | None = None


class Entry(Strict):
    id: str
    title: Text
    bullets: list[Text] = Field(min_length=1, max_length=10)


class Draft(Strict):
    summary: str = Field(max_length=2000)
    skills: list[Group] = Field(max_length=12)
    entries: list[Entry] = Field(max_length=5)


class Edit(Strict):
    draft: Draft
    action: Literal[
        "save", "skill", "fit", "check", "refresh", "pdf", "docx", "ask"
    ] = "save"
    request: str = Field(default="", max_length=1000)


class Retry(Strict):
    """'light': go on with lighter models when no strong one answers."""

    light: bool = False


class Role(Strict):
    """Which of my jobs a work project goes under, and my part in it."""

    project_id: str
    job_id: str = ""
    job: Job | None = None
    part: str = Field(default="", max_length=600)


class OwnLink(Strict):
    """My own link to a shared project. 'none': I don't have one. 'sure': save it despite a doubt."""

    project_ids: list[str] = Field(min_length=1, max_length=500)
    repo_url: str = Field(default="", max_length=500)
    none: bool = False
    sure: bool = False


class Repos(Strict):
    names: list[Annotated[str, Field(pattern=r"^[\w.-]+/[\w.-]+$")]] = Field(
        min_length=1, max_length=10
    )
