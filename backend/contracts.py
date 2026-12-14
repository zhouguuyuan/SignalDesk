"""Cross-module data contracts; external text is always treated as data."""

from datetime import datetime, timezone
from typing import Any, Literal
from typing_extensions import TypedDict
from pydantic import BaseModel, Field, ConfigDict, model_validator


class ArticleInput(BaseModel):
    url: str
    title: str
    content: str = ""
    author: str | None = None
    published_at: datetime | None = None
    language: str = "unknown"
    metrics: dict[str, float] = Field(default_factory=dict)
    external_id: str | None = None
    entities: list[str] = Field(default_factory=list)


class CollectionResult(BaseModel):
    articles: list[ArticleInput]
    cursor: dict[str, Any] = Field(default_factory=dict)


class EvidenceSource(BaseModel):
    id: str
    url: str
    title: str
    excerpt: str
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    kind: str = "web"


class Fact(BaseModel):
    id: str
    text: str
    source_ids: list[str] = Field(default_factory=list)
    quotes: dict[str, str] = Field(default_factory=dict)
    status: Literal["confirmed", "claim", "conflict", "unknown"] = "claim"


class Benchmark(BaseModel):
    model: str
    metric: str
    value: float
    source_id: str
    model_version: str
    benchmark_version: str
    conditions: dict[str, Any]
    retrieved_at: datetime


class ResearchReport(BaseModel):
    event_id: str
    summary: str
    event_type: str = "breaking_news"
    confirmed_facts: list[Fact] = Field(default_factory=list)
    unconfirmed_claims: list[Fact] = Field(default_factory=list)
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    technical_analysis: dict[str, Any] = Field(default_factory=dict)
    benchmark_comparisons: list[Benchmark] = Field(default_factory=list)
    market_impact: list[str] = Field(default_factory=list)
    audience_impact: list[str] = Field(default_factory=list)
    content_angles: list[str] = Field(default_factory=list)
    sources: list[EvidenceSource] = Field(default_factory=list)
    assets: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def references(self):
        ids = {s.id for s in self.sources}
        if len(ids) != len(self.sources):
            raise ValueError("Source IDs must be unique")
        facts = [*self.confirmed_facts, *self.unconfirmed_claims]
        if len({fact.id for fact in facts}) != len(facts):
            raise ValueError('Fact IDs must be unique and must not overlap between confirmed and unconfirmed lists')
        for fact in self.confirmed_facts:
            if fact.status != "confirmed" or not fact.source_ids or not set(fact.source_ids) <= ids:
                raise ValueError("Confirmed facts must cite existing sources")
            for sid in fact.source_ids:
                quote = fact.quotes.get(sid, "")
                excerpt = next(s.excerpt for s in self.sources if s.id == sid)
                if not quote or quote not in excerpt:
                    raise ValueError("Confirmed facts require a traceable quotation from the source text")
        for b in self.benchmark_comparisons:
            if b.source_id not in ids:
                raise ValueError("Evaluation data is missing a source")
        return self


class VisualSpec(TypedDict, total=False):
    """visual.type is not a scene layout; use text or none when no external assets exist."""
    # Renderer-compatible dictionary; constrain the type without dropping other data needed by the layout.
    __pydantic_config__ = ConfigDict(extra="allow")
    type: Literal["none", "text", "chart", "benchmark", "official_screenshot", "asset", None]


class Scene(BaseModel):
    id: str
    duration_seconds: float = Field(gt=0, le=300)
    layout: Literal[
        "breaking_news",
        "overview",
        "comparison",
        "core_number",
        "technical",
        "timeline",
        "pricing",
        "demo",
        "impact",
        "summary",
    ]
    headline: str
    narration: str
    bullets: list[str] = Field(default_factory=list)
    visual: VisualSpec = Field(default_factory=dict)
    source_ids: list[str] = Field(default_factory=list)
    fact_ids: list[str] = Field(default_factory=list)


class ContentVariant(BaseModel):
    duration_seconds: int
    scenes: list[Scene]

    @model_validator(mode="after")
    def durations(self):
        if not self.scenes or abs(sum(s.duration_seconds for s in self.scenes) - self.duration_seconds) > 1:
            raise ValueError("Scene durations must sum to the target duration")
        if len({s.id for s in self.scenes}) != len(self.scenes):
            raise ValueError("Scene IDs must be unique")
        return self


class ContentPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str
    report_id: str
    title: str
    hook: str
    variants: dict[str, ContentVariant]

    @model_validator(mode="after")
    def variants_present(self):
        if set(self.variants) != {"60s", "90s", "5min"}:
            raise ValueError("All three variants are required: 60s, 90s, and 5min")
        for key, secs in [("60s", 60), ("90s", 90), ("5min", 300)]:
            if self.variants[key].duration_seconds != secs:
                raise ValueError("Variant duration does not match")
        return self


class NotConfigured(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass
