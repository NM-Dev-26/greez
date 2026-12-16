"""Step 2: SMARD 15-minute solar-weighted negative-price loss & BESS arbitrage engine."""

from __future__ import annotations

import json
import logging
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from src.models import AggregatedSite, LossAnalysis, MonthlyImpact

logger = logging.getLogger(__name__)

BERLIN_TZ = ZoneInfo("Europe/Berlin")

SMARD_BASE = "https://www.smard.de/app/chart_data"
PRICE_FILTER_ID = 4169
PRICE_REGION = "DE-LU"
PV_FILTER_ID = 4068
PV_REGION = "DE"

ANNUAL_SOLAR_YIELD_KWH_PER_KWP = 950.0
FORFEITED_REF_MARKET_VALUE_EUR_MWH = 75.0
BESS_ROUND_TRIP_EFFICIENCY = 0.88

SMARD_HEADERS = {
    "User-Agent": "gewerbespeicher-leads/0.1 (Bundesnetzagentur SMARD CC-BY-4.0 client)",
    "Accept": "application/json",
}


def _smard_get_json(
    client: httpx.Client,
    url: str,
    cache_path: Optional[Path] = None,
    use_cache: bool = True,
    max_retries: int = 5,
) -> Any:
    """Fetch JSON from SMARD with polite 0.3s spacing, optional local cache, and retries."""
    if use_cache and cache_path and cache_path.exists():
        try:
            return json.loads(cache_path.read_text(encoding="utf-8"))
        except ValueError:
            pass

    backoff = 1.0
    for attempt in range(1, max_retries + 1):
        try:
            time.sleep(0.3)
            resp = client.get(url, timeout=30.0)
            if resp.status_code in (429, 500, 502, 503, 504):
                logger.warning(
                    "SMARD HTTP %s for %s (attempt %d/%d); sleeping %.1fs",
                    resp.status_code,
                    url,
                    attempt,
                    max_retries,
                    backoff,
                )
                time.sleep(backoff)
                backoff = min(backoff * 2.0, 15.0)
                continue
            resp.raise_for_status()
            data = resp.json()
            if cache_path:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(data), encoding="utf-8")
            return data
        except (httpx.HTTPError, ValueError) as exc:
            if attempt == max_retries:
                raise RuntimeError(f"SMARD fetch failed for {url}: {exc}") from exc
            logger.warning(
                "SMARD error (%s) on %s (attempt %d/%d); sleeping %.1fs",
                exc,
                url,
                attempt,
                max_retries,
                backoff,
            )
            time.sleep(backoff)
            backoff = min(backoff * 2.0, 15.0)
    raise RuntimeError("Unreachable SMARD retry loop exit")


def _fetch_smard_series(
    client: httpx.Client,
    filter_id: int,
    region: str,
    weeks_back: int = 55,
    cache_dir: Optional[Path] = None,
    use_cache: bool = True,
) -> pd.Series:
    """Download trailing ~12 months of 15-minute SMARD series indexed in Europe/Berlin."""
    index_url = f"{SMARD_BASE}/{filter_id}/{region}/index_quarterhour.json"
    index_data = _smard_get_json(client, index_url, cache_path=None, use_cache=False)
    timestamps: list[int] = sorted(index_data.get("timestamps") or [])
    if not timestamps:
        raise RuntimeError(f"SMARD index returned no timestamps for {filter_id}/{region}")

    selected_ts = timestamps[-weeks_back:]
    logger.info(
        "Fetching %d weekly 15-min SMARD chunks for filter %d (%s)",
        len(selected_ts),
        filter_id,
        region,
    )

    records: list[tuple[int, float]] = []
    for ts in selected_ts:
        chunk_url = f"{SMARD_BASE}/{filter_id}/{region}/{filter_id}_{region}_quarterhour_{ts}.json"
        cpath = (cache_dir / f"{filter_id}_{region}_{ts}.json") if cache_dir else None
        chunk = _smard_get_json(client, chunk_url, cache_path=cpath, use_cache=use_cache)
        for point in chunk.get("series") or []:
            if len(point) >= 2 and point[1] is not None:
                records.append((int(point[0]), float(point[1])))

    if not records:
        raise RuntimeError(f"No valid SMARD observations for {filter_id}/{region}")

    df = pd.DataFrame(records, columns=["ts_ms", "value"]).drop_duplicates(subset=["ts_ms"])
    df["dt"] = pd.to_datetime(df["ts_ms"], unit="ms", utc=True).dt.tz_convert(BERLIN_TZ)
    series = df.set_index("dt")["value"].sort_index()
    return series


def load_trailing_12m_smard(
    cache_dir: Path = Path(".cache/smard"),
    use_cache: bool = True,
) -> pd.DataFrame:
    """Load and align trailing 12 months of 15-min DE-LU spot prices and DE PV generation."""
    with httpx.Client(headers=SMARD_HEADERS, follow_redirects=True) as client:
        price_series = _fetch_smard_series(
            client, PRICE_FILTER_ID, PRICE_REGION, weeks_back=55, cache_dir=cache_dir, use_cache=use_cache
        )
        pv_series = _fetch_smard_series(
            client, PV_FILTER_ID, PV_REGION, weeks_back=55, cache_dir=cache_dir, use_cache=use_cache
        )

    aligned = pd.DataFrame(
        {
            "price_eur_mwh": price_series,
            "pv_de_mwh": pv_series,
        }
    ).dropna()

    if aligned.empty:
        raise RuntimeError("Aligned SMARD price & PV dataframe is empty")

    # Trim strictly to trailing 365 days from latest aligned timestamp
    end_dt = aligned.index.max()
    start_dt = end_dt - timedelta(days=365)
    aligned = aligned.loc[aligned.index > start_dt].copy()

    # Ensure non-negative PV generation and normalize to 950 kWh/kWp/year (= 0.95 MWh/kWp/year)
    aligned["pv_de_mwh"] = aligned["pv_de_mwh"].clip(lower=0.0)
    total_de_pv = float(aligned["pv_de_mwh"].sum())
    if total_de_pv <= 0:
        raise RuntimeError("Total realized DE PV generation in SMARD window is zero")

    # MWh produced per 1 kWp of installed solar in each 15-min interval
    aligned["mwh_per_kwp"] = (aligned["pv_de_mwh"] / total_de_pv) * (ANNUAL_SOLAR_YIELD_KWH_PER_KWP / 1000.0)

    # Compute consecutive negative price run length (in 15-min intervals)
    is_neg = aligned["price_eur_mwh"] < 0.0
    aligned["is_neg"] = is_neg
    run_id = (is_neg != is_neg.shift(1, fill_value=False)).cumsum()
    run_lengths = is_neg.groupby(run_id).transform("sum")
    aligned["neg_run_intervals"] = run_lengths.where(is_neg, 0).astype(int)

    # Calendar date and month in Europe/Berlin
    aligned["date_local"] = aligned.index.date
    aligned["month_local"] = aligned.index.strftime("%Y-%m")
    aligned["hour_local"] = aligned.index.hour

    # Evening peak average price (17:00-21:00 -> hours 17, 18, 19, 20) per day
    evening_mask = aligned["hour_local"].isin([17, 18, 19, 20])
    daily_evening = aligned.loc[evening_mask].groupby("date_local")["price_eur_mwh"].mean()
    aligned["evening_peak_eur_mwh"] = aligned["date_local"].map(daily_evening).fillna(0.0)

    logger.info(
        "SMARD trailing 12m window: %s to %s (%d 15-min intervals, %d negative-price intervals)",
        aligned.index.min().strftime("%Y-%m-%d"),
        aligned.index.max().strftime("%Y-%m-%d"),
        len(aligned),
        int(is_neg.sum()),
    )
    return aligned


def get_eeg_neg_threshold(commissioning_date: Optional[date]) -> tuple[int, str]:
    """Return (min_consecutive_15m_intervals, rule_label) under § 51 EEG / Solarspitzengesetz.

    - Post-Feb 25, 2025 (Solarspitzengesetz): immediate 15-min rule (1 interval)
    - 2024-01-01 to 2025-02-24: 1h consecutive rule (4 intervals)
    - 2023-01-01 to 2023-12-31: 3h consecutive rule (12 intervals)
    - Pre-2023 (or unknown): 4h consecutive rule (16 intervals)
    """
    if commissioning_date is None:
        return 16, "§ 51 EEG (4h-Regel)"
    if commissioning_date >= date(2025, 2, 25):
        return 1, "Solarspitzengesetz (15-Min-Regel)"
    if commissioning_date >= date(2024, 1, 1):
        return 4, "§ 51 EEG (1h-Regel)"
    if commissioning_date >= date(2023, 1, 1):
        return 12, "§ 51 EEG (3h-Regel)"
    return 16, "§ 51 EEG (4h-Regel)"


def analyze_site_losses(site: AggregatedSite, smard_df: pd.DataFrame) -> LossAnalysis:
    """Compute exact 15-min solar-weighted negative-price losses & BESS arbitrage for a site."""
    # Sum qualifying negative-price exposure across each physical unit (respecting unit commissioning date)
    unit_exposed_mwh_series = pd.Series(0.0, index=smard_df.index, dtype="float64")
    primary_rule_label = get_eeg_neg_threshold(site.commissioning_date)[1]

    units_to_score = site.units if site.units else []
    if units_to_score:
        for unit in units_to_score:
            min_intervals, _ = get_eeg_neg_threshold(unit.commissioning_date)
            qual_mask = smard_df["neg_run_intervals"] >= min_intervals
            unit_exposed_mwh_series += (
                smard_df["mwh_per_kwp"].where(qual_mask, 0.0) * unit.bruttoleistung_kwp
            )
    else:
        min_intervals, primary_rule_label = get_eeg_neg_threshold(site.commissioning_date)
        qual_mask = smard_df["neg_run_intervals"] >= min_intervals
        unit_exposed_mwh_series = smard_df["mwh_per_kwp"].where(qual_mask, 0.0) * site.total_kwp

    # Active solar negative intervals (where site actually produces during qualifying negative hours)
    active_neg_mask = unit_exposed_mwh_series > 0.0
    neg_solar_hours = round(float(active_neg_mask.sum()) / 4.0, 2)
    exposed_neg_mwh = float(unit_exposed_mwh_series.sum())

    # Direct negative spot bleed + forfeited reference market value (~75 EUR/MWh)
    bleed_per_interval = unit_exposed_mwh_series * (
        smard_df["price_eur_mwh"].abs() + FORFEITED_REF_MARKET_VALUE_EUR_MWH
    )
    neg_spot_bleed_eur = float(bleed_per_interval.sum())

    # Recommended 1C/2h commercial battery: 0.5 * total_kwp kW / 1.0 * total_kwp kWh
    bess_kw = round(0.5 * site.total_kwp, 1)
    bess_kwh = round(1.0 * site.total_kwp, 1)
    bess_power_cap_mwh_15m = (bess_kw * 0.25) / 1000.0
    bess_energy_cap_mwh_day = bess_kwh / 1000.0

    # Cap each 15-min charge by inverter kW, then cap daily stored energy by 1 cycle/day (bess_kwh)
    chargeable_15m = unit_exposed_mwh_series.clip(upper=bess_power_cap_mwh_15m)

    daily_frame = pd.DataFrame(
        {
            "date_local": smard_df["date_local"],
            "month_local": smard_df["month_local"],
            "exposed_mwh": unit_exposed_mwh_series,
            "chargeable_mwh": chargeable_15m,
            "bleed_eur": bleed_per_interval,
            "evening_peak_eur_mwh": smard_df["evening_peak_eur_mwh"],
        }
    )

    daily_agg = daily_frame.groupby("date_local", as_index=False).agg(
        month_local=("month_local", "first"),
        exposed_mwh=("exposed_mwh", "sum"),
        chargeable_mwh=("chargeable_mwh", "sum"),
        bleed_eur=("bleed_eur", "sum"),
        evening_peak_eur_mwh=("evening_peak_eur_mwh", "first"),
    )

    daily_agg["stored_mwh"] = daily_agg["chargeable_mwh"].clip(upper=bess_energy_cap_mwh_day)
    daily_agg["discharge_price"] = daily_agg["evening_peak_eur_mwh"].clip(lower=0.0)
    daily_agg["arbitrage_eur"] = (
        daily_agg["stored_mwh"] * BESS_ROUND_TRIP_EFFICIENCY * daily_agg["discharge_price"]
    )

    bess_arbitrage_eur = float(daily_agg["arbitrage_eur"].sum())
    total_annual_impact_eur = neg_spot_bleed_eur + bess_arbitrage_eur

    # Monthly breakdown for executive PDF
    monthly_agg = daily_agg.groupby("month_local", as_index=False).agg(
        exposed_mwh=("exposed_mwh", "sum"),
        bleed_eur=("bleed_eur", "sum"),
        arbitrage_eur=("arbitrage_eur", "sum"),
    )
    monthly_breakdown = [
        MonthlyImpact(
            month=str(row["month_local"]),
            exposed_mwh=round(float(row["exposed_mwh"]), 2),
            neg_spot_bleed_eur=round(float(row["bleed_eur"]), 2),
            bess_arbitrage_eur=round(float(row["arbitrage_eur"]), 2),
            total_impact_eur=round(float(row["bleed_eur"] + row["arbitrage_eur"]), 2),
        )
        for _, row in monthly_agg.sort_values("month_local").iterrows()
    ]

    # Weighted average negative price during exposed intervals
    if exposed_neg_mwh > 0:
        avg_neg_price = float(
            (unit_exposed_mwh_series * smard_df["price_eur_mwh"]).sum() / exposed_neg_mwh
        )
    else:
        avg_neg_price = 0.0

    # Average evening peak price on days with negative solar exposure
    exposed_days = daily_agg.loc[daily_agg["stored_mwh"] > 0]
    if not exposed_days.empty:
        avg_evening_peak = float(exposed_days["evening_peak_eur_mwh"].mean())
    else:
        avg_evening_peak = float(daily_agg["evening_peak_eur_mwh"].mean())

    return LossAnalysis(
        eeg_rule_label=primary_rule_label,
        neg_solar_hours=neg_solar_hours,
        exposed_neg_mwh=round(exposed_neg_mwh, 2),
        neg_spot_bleed_eur=round(neg_spot_bleed_eur, 2),
        bess_kw=bess_kw,
        bess_kwh=bess_kwh,
        bess_arbitrage_eur=round(bess_arbitrage_eur, 2),
        total_annual_impact_eur=round(total_annual_impact_eur, 2),
        avg_neg_price_eur_mwh=round(avg_neg_price, 2),
        avg_evening_peak_eur_mwh=round(avg_evening_peak, 2),
        analysis_start_date=smard_df.index.min().strftime("%Y-%m-%d"),
        analysis_end_date=smard_df.index.max().strftime("%Y-%m-%d"),
        monthly_breakdown=monthly_breakdown,
    )
