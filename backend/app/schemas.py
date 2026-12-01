from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CompanyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    sector: str | None = Field(default=None, max_length=100)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class CompanyOut(ORM):
    id: int
    name: str
    sector: str | None
    currency: str
    created_at: datetime
    document_count: int = 0
    pending_review: int = 0


class DocumentOut(ORM):
    id: int
    company_id: int
    company_name: str | None = None
    filename: str
    content_type: str
    size_bytes: int
    status: str
    error: str | None
    page_count: int
    created_at: datetime
    updated_at: datetime
    kpi_count: int = 0
    pending_count: int = 0
    flagged_count: int = 0


class PageOut(ORM):
    number: int
    label: str
    text: str


class RunOut(ORM):
    id: int
    extractor: str
    model: str | None
    status: str
    error: str | None
    input_tokens: int | None
    output_tokens: int | None
    started_at: datetime
    finished_at: datetime | None


class KPIOut(ORM):
    id: int
    document_id: int
    company_id: int
    metric: str
    period_type: str
    period_end: date
    period_label: str
    unit: str
    currency: str | None
    value: float
    extracted_value: float
    source_page: int
    source_quote: str
    citation_verified: bool
    flags: list[str]
    review_status: str
    reviewer_note: str | None
    reviewed_at: datetime | None
    extracted_source_page: int | None = None
    extracted_source_quote: str | None = None
    citation_edited_at: datetime | None = None
    # Character offsets of the cited text in its page, when it was found (for highlighting).
    quote_span: list[int] | None = None


class CitationUpdate(BaseModel):
    source_page: int = Field(ge=1)
    source_quote: str = Field(min_length=2, max_length=4000)


class CitationCandidateOut(BaseModel):
    page: int
    label: str
    text: str
    start: int
    end: int
    has_value: bool
    score: float


class RecheckOut(BaseModel):
    checked: int
    verified: int
    changed: int


class KPIReview(BaseModel):
    action: Literal["approve", "reject", "edit", "reset"]
    value: float | None = None
    note: str | None = Field(default=None, max_length=2000)


class BulkApproveOut(BaseModel):
    approved: int


class MetricOut(BaseModel):
    metric: str
    label: str
    unit: str
    definition: str


class DashboardCell(BaseModel):
    value: float
    period_end: date
    period_label: str
    kpi_id: int
    document_id: int


class DashboardRow(BaseModel):
    company_id: int
    company_name: str
    sector: str | None
    latest: dict[str, DashboardCell]


class DashboardStats(BaseModel):
    companies: int
    documents: int
    documents_needing_review: int
    kpis_extracted: int
    kpis_reviewed: int
    citation_verified_rate: float | None
    approved_without_edit_rate: float | None


class DashboardOut(BaseModel):
    stats: DashboardStats
    rows: list[DashboardRow]


class SeriesPoint(BaseModel):
    company_id: int
    company_name: str
    period_end: date
    period_label: str
    value: float
    review_status: str
