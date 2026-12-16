"""Pydantic data models for the gewerbespeicher-leads pipeline."""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class RawPlantUnit(BaseModel):
    """Single active rooftop PV unit fetched from the MaStR public JSON API."""

    mastr_unit_id: str
    operator_mastr_id: Optional[str] = None
    operator_name: str
    normalized_operator_name: str
    plz: str
    ort: str
    strasse: Optional[str] = None
    hausnummer: Optional[str] = None
    bundesland: Optional[str] = None
    bruttoleistung_kwp: float
    nettonennleistung_kw: Optional[float] = None
    commissioning_date: Optional[date] = None
    eeg_id: Optional[str] = None
    art_der_solaranlage: Optional[str] = None
    nutzungsbereich: Optional[str] = None
    einspeisung_type: Optional[str] = None
    module_count: Optional[int] = None


class AggregatedSite(BaseModel):
    """Commercial rooftop PV site aggregated by (operator, plz, ort) after BESS anti-join."""

    site_key: str
    operator_mastr_id: Optional[str] = None
    company_name: str
    normalized_company_name: str
    plz: str
    ort: str
    address: Optional[str] = None
    bundesland: Optional[str] = None
    mastr_unit_ids: list[str] = Field(default_factory=list)
    unit_count: int = 1
    total_kwp: float
    total_net_kw: Optional[float] = None
    commissioning_date: Optional[date] = None
    nutzungsbereich: Optional[str] = None
    einspeisung_type: Optional[str] = None
    units: list[RawPlantUnit] = Field(default_factory=list)


class MonthlyImpact(BaseModel):
    """Monthly breakdown of negative-price exposure and BESS arbitrage."""

    month: str  # YYYY-MM
    exposed_mwh: float
    neg_spot_bleed_eur: float
    bess_arbitrage_eur: float
    total_impact_eur: float


class LossAnalysis(BaseModel):
    """Trailing 12-month SMARD 15-min solar-weighted negative-price & BESS arbitrage model."""

    eeg_rule_label: str
    neg_solar_hours: float
    exposed_neg_mwh: float
    neg_spot_bleed_eur: float
    bess_kw: float
    bess_kwh: float
    bess_arbitrage_eur: float
    total_annual_impact_eur: float
    avg_neg_price_eur_mwh: float
    avg_evening_peak_eur_mwh: float
    analysis_start_date: str
    analysis_end_date: str
    monthly_breakdown: list[MonthlyImpact] = Field(default_factory=list)


class EnrichedContact(BaseModel):
    """Verified corporate contact data scraped strictly from the legal Impressum."""

    website_url: Optional[str] = None
    impressum_url: Optional[str] = None
    geschaeftsfuehrer: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class ScoredLead(BaseModel):
    """Complete scored B2B lead combining MaStR site, SMARD loss model, and Impressum contact."""

    rank: int = 0
    site: AggregatedSite
    loss: LossAnalysis
    contact: EnrichedContact = Field(default_factory=EnrichedContact)
