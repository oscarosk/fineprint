"""Shared data formats for every Fine Print specialist.

Every specialist returns an Envelope: the result, the sources behind it, a confidence
score, and an explicit hand-off to a person when the agent is not sure.
"""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

SCHEMA_VERSION = "fineprint/0.1"


class Source(BaseModel):
    """Where a value came from. Exactly one of the locator styles is filled."""

    kind: Literal["document", "index", "method", "user_input"]
    ref: str = Field(description="File name, index series id, method name, or input field")
    page: Optional[int] = None
    line: Optional[int] = None
    quote: Optional[str] = Field(default=None, description="Verbatim text found in the source")
    url: Optional[str] = None
    detail: Optional[str] = None


class TermType(str, Enum):
    QUOTE_VALIDITY = "quote_validity"
    PRICE_BASIS = "price_basis"            # firm / price at shipment / revisable before delivery / index-linked
    ESCALATION_INDEX = "escalation_index"  # named index series in an index-linked clause
    DELAY_ESCALATION = "delay_escalation"  # e.g. +1% per month for buyer-caused delay
    TARIFF_PASS_THROUGH = "tariff_pass_through"
    TAXES_EXCLUDED = "taxes_excluded"
    FREIGHT_TERM = "freight_term"          # FOB / FCA / delivered
    WARRANTY = "warranty"
    HOLD_LIMIT = "hold_limit"              # held order treated as termination after N months
    STORAGE_RISK = "storage_risk"
    LIQUIDATED_DAMAGES = "liquidated_damages"
    LIABILITY_CAP = "liability_cap"
    PAYMENT_TERMS = "payment_terms"
    GUARANTEED_LOSSES = "guaranteed_losses"  # transformer no-load / load / auxiliary kW
    BID_PRICE = "bid_price"
    QUOTE_DATE = "quote_date"
    EXCLUSION = "exclusion"                # commercial items not included (freight, startup, taxes...)
    LEAD_TIME = "lead_time"                # delivery lead time, e.g. 50-55 weeks from order acknowledgement
    SHIP_DATE = "ship_date"                # a stated ready-to-ship or delivery date
    ORIGIN = "origin"                      # where the goods ship from / are made (bears on tariff exposure)


class Term(BaseModel):
    type: TermType
    value: dict[str, Any] = Field(description="Normalised, machine-readable value")
    summary: str = Field(description="One plain-language line")
    source: Source
    confidence: float = Field(ge=0.0, le=1.0)
    extracted_by: Literal["rules", "llm", "rules+llm"] = "rules"
    standard_terms: bool = Field(False, description="Found in attached standard terms, not in the specific proposal pages")
    default_clause: bool = Field(False, description="The clause itself says it applies only 'unless otherwise stated in the offer'")


class Finding(BaseModel):
    """A risk or action a buyer should know about."""

    code: str
    severity: Literal["info", "warning", "critical"]
    message: str
    money_usd: Optional[float] = None
    days: Optional[int] = None
    due: Optional[date] = None
    sources: list[Source] = Field(default_factory=list)


class Envelope(BaseModel):
    """What every specialist returns."""

    schema_version: str = SCHEMA_VERSION
    specialist: str
    result: dict[str, Any]
    findings: list[Finding] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    run: dict[str, Any] = Field(default_factory=dict, description="model, cost_usd, seconds")
