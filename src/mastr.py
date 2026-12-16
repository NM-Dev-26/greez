"""Step 1: Live MaStR discovery, GDPR corporate filtering, and BESS anti-join."""

from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime, timezone
from typing import Any, Optional

import httpx

from src.models import AggregatedSite, RawPlantUnit

logger = logging.getLogger(__name__)

MASTR_BASE_URL = "https://www.marktstammdatenregister.de/MaStR/Einheit/EinheitJson"
FILTER_COLUMNS_URL = f"{MASTR_BASE_URL}/GetFilterColumnsErweiterteOeffentlicheEinheitStromerzeugung"
DATA_ENDPOINT_URL = f"{MASTR_BASE_URL}/GetErweiterteOeffentlicheEinheitStromerzeugung"

CORPORATE_ENTITY_RE = re.compile(
    r"\b(GmbH\s*&\s*Co\.\s*KG|GmbH|AG|SE|KG|OHG|UG|eG)\b",
    re.IGNORECASE,
)

DATE_MS_RE = re.compile(r"/Date\((-?\d+)\)/")

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
    "X-Requested-With": "XMLHttpRequest",
}


def normalize_company_name(name: str) -> str:
    """Normalize German corporate names for deduplication and anti-join matching."""
    cleaned = name.replace("\uff06", "&").replace("＋", "+").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    lowered = cleaned.lower()
    lowered = re.sub(r"[^a-z0-9äöüß&]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def clean_display_name(name: str) -> str:
    """Normalize fullwidth ampersands and whitespace for clean display."""
    cleaned = name.replace("\uff06", "&").strip()
    return re.sub(r"\s+", " ", cleaned)


def is_corporate_entity(name: Optional[str]) -> bool:
    """Strict GDPR/B2B filter: allow only recognized German corporate legal entities."""
    if not name:
        return False
    normalized = clean_display_name(name)
    return bool(CORPORATE_ENTITY_RE.search(normalized))


def parse_mastr_date(raw_val: Any) -> Optional[date]:
    """Parse MaStR ASP.NET JSON date '/Date(1261958400000)/' or ISO strings."""
    if not raw_val:
        return None
    if isinstance(raw_val, str):
        match = DATE_MS_RE.search(raw_val)
        if match:
            ms = int(match.group(1))
            return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).date()
        try:
            return date.fromisoformat(raw_val[:10])
        except ValueError:
            return None
    return None


def _request_json_with_retry(
    client: httpx.Client,
    url: str,
    params: Optional[dict[str, Any]] = None,
    max_retries: int = 5,
) -> Any:
    """Perform GET request with exponential backoff on transient failures."""
    backoff = 1.0
    for attempt in range(1, max_retries + 1):
        try:
            resp = client.get(url, params=params, timeout=45.0)
            if resp.status_code in (429, 500, 502, 503, 504):
                logger.warning(
                    "MaStR HTTP %s on attempt %d/%d; retrying in %.1fs",
                    resp.status_code,
                    attempt,
                    max_retries,
                    backoff,
                )
                time.sleep(backoff)
                backoff = min(backoff * 2.0, 20.0)
                continue
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            if attempt == max_retries:
                raise RuntimeError(f"MaStR request failed after {max_retries} attempts: {exc}") from exc
            logger.warning(
                "MaStR request error (%s) on attempt %d/%d; retrying in %.1fs",
                exc,
                attempt,
                max_retries,
                backoff,
            )
            time.sleep(backoff)
            backoff = min(backoff * 2.0, 20.0)
    raise RuntimeError("Unreachable MaStR retry loop exit")


def fetch_filter_schema(client: httpx.Client) -> dict[str, dict[str, Any]]:
    """Dynamically inspect MaStR Kendo filter columns and enum IDs."""
    logger.info("Fetching live MaStR filter schema from %s", FILTER_COLUMNS_URL)
    columns = _request_json_with_retry(client, FILTER_COLUMNS_URL)
    schema: dict[str, dict[str, Any]] = {}
    for col in columns:
        filter_name = col.get("FilterName")
        if not filter_name:
            continue
        enum_map: dict[str, str] = {}
        for item in col.get("ListObject") or []:
            item_name = item.get("Name")
            item_val = item.get("Value")
            if item_name is not None and item_val is not None:
                enum_map[str(item_name)] = str(item_val)
        schema[str(filter_name)] = {
            "type": col.get("Type"),
            "enums": enum_map,
        }
    logger.info("Loaded %d MaStR filter column definitions", len(schema))
    return schema


def _resolve_enum(schema: dict[str, dict[str, Any]], filter_name: str, label_substring: str) -> str:
    """Resolve exact enum ID from dynamically fetched MaStR filter schema."""
    col = schema.get(filter_name)
    if not col:
        raise ValueError(f"MaStR filter column '{filter_name}' not found in live schema")
    enums: dict[str, str] = col["enums"]
    # Exact match first
    if label_substring in enums:
        return enums[label_substring]
    # Case-insensitive substring fallback
    target_lower = label_substring.lower()
    for name, val in enums.items():
        if target_lower in name.lower():
            return val
    raise ValueError(
        f"Enum '{label_substring}' not found in MaStR column '{filter_name}'. "
        f"Available: {list(enums.keys())}"
    )


def _fetch_paginated(
    client: httpx.Client,
    filter_expr: str,
    cohort_label: str,
    page_size: int = 2500,
) -> list[dict[str, Any]]:
    """Fetch all pages for a MaStR Kendo filter expression."""
    rows: list[dict[str, Any]] = []
    page = 1
    total: Optional[int] = None

    while True:
        params = {
            "page": page,
            "pageSize": page_size,
            "filter": filter_expr,
        }
        payload = _request_json_with_retry(client, DATA_ENDPOINT_URL, params=params)
        batch = payload.get("Data") or []
        if total is None:
            total = int(payload.get("Total") or 0)
            logger.info("[%s] Total matching MaStR units: %d", cohort_label, total)

        rows.extend(batch)
        logger.info(
            "[%s] Fetched page %d (%d rows, %d/%d cumulative)",
            cohort_label,
            page,
            len(batch),
            len(rows),
            total,
        )

        if not batch or len(rows) >= total:
            break
        page += 1
        time.sleep(0.35)

    return rows


def discover_commercial_rooftop_sites(
    plz_prefix: str,
    min_kwp: float = 100.0,
) -> list[AggregatedSite]:
    """Query MaStR for active commercial rooftop PV > min_kwp without registered BESS."""
    plz_prefix = plz_prefix.strip()
    if not plz_prefix.isdigit():
        raise ValueError(f"--plz-prefix must be numeric digits, got: {plz_prefix!r}")

    with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=True) as client:
        schema = fetch_filter_schema(client)

        status_col = "Betriebs-Status"
        energy_col = "Energieträger"
        solar_type_col = "Art der Solaranlage"
        power_col = "Bruttoleistung der Einheit"
        plz_col = "Postleitzahl"

        for required_col in (status_col, energy_col, solar_type_col, power_col, plz_col):
            if required_col not in schema:
                raise RuntimeError(f"Expected MaStR column {required_col!r} missing from live schema")

        in_betrieb_id = _resolve_enum(schema, status_col, "In Betrieb")
        solar_id = _resolve_enum(schema, energy_col, "Solare Strahlungsenergie")
        storage_id = _resolve_enum(schema, energy_col, "Speicher")
        rooftop_id = _resolve_enum(schema, solar_type_col, "Gebäudesolaranlage")

        logger.info(
            "Resolved MaStR enum IDs -> In Betrieb=%s, Solar=%s, Speicher=%s, Gebäude=%s",
            in_betrieb_id,
            solar_id,
            storage_id,
            rooftop_id,
        )

        # Cohort A: Active rooftop PV > min_kwp in PLZ prefix (excludes Freifläche & Balkonkraftwerk)
        min_kwp_str = str(int(min_kwp)) if min_kwp.is_integer() else str(min_kwp)
        cohort_a_filter = (
            f"{status_col}~eq~'{in_betrieb_id}'"
            f"~and~{energy_col}~eq~'{solar_id}'"
            f"~and~{solar_type_col}~eq~'{rooftop_id}'"
            f"~and~{power_col}~gt~'{min_kwp_str}'"
            f"~and~{plz_col}~startswith~'{plz_prefix}'"
        )
        raw_pv_rows = _fetch_paginated(client, cohort_a_filter, cohort_label="Cohort A: Rooftop PV")

        # Cohort B: Active Electricity Storage (Stromspeicher) in same PLZ prefix
        cohort_b_filter = (
            f"{status_col}~eq~'{in_betrieb_id}'"
            f"~and~{energy_col}~eq~'{storage_id}'"
            f"~and~{plz_col}~startswith~'{plz_prefix}'"
        )
        raw_bess_rows = _fetch_paginated(client, cohort_b_filter, cohort_label="Cohort B: Stromspeicher")

    # Build exclusion sets from Cohort B
    bess_operator_ids: set[str] = set()
    bess_company_plz: set[tuple[str, str]] = set()

    for row in raw_bess_rows:
        op_id = (row.get("AnlagenbetreiberMaStRNummer") or "").strip()
        if op_id:
            bess_operator_ids.add(op_id)
        op_name = row.get("AnlagenbetreiberName") or row.get("AnlagenbetreiberMaskedName") or ""
        plz = str(row.get("Plz") or "").strip()
        if op_name and plz:
            bess_company_plz.add((normalize_company_name(op_name), plz))

    logger.info(
        "Cohort B exclusion index: %d unique operator MaStR IDs, %d (company, plz) pairs",
        len(bess_operator_ids),
        len(bess_company_plz),
    )

    # Filter Cohort A: strict GDPR corporate filter + non-Freifläche check + BESS anti-join
    dropped_non_corporate = 0
    dropped_has_bess = 0
    dropped_freiflaeche = 0
    valid_units: list[RawPlantUnit] = []

    for row in raw_pv_rows:
        art_label = str(row.get("ArtDerSolaranlageBezeichnung") or "")
        if "freifläche" in art_label.lower():
            dropped_freiflaeche += 1
            continue

        raw_op_name = row.get("AnlagenbetreiberName") or row.get("AnlagenbetreiberMaskedName") or ""
        if not is_corporate_entity(raw_op_name):
            dropped_non_corporate += 1
            continue

        display_op = clean_display_name(raw_op_name)
        norm_op = normalize_company_name(raw_op_name)
        op_mastr_id = (row.get("AnlagenbetreiberMaStRNummer") or "").strip() or None
        plz = str(row.get("Plz") or "").strip()
        ort = str(row.get("Ort") or row.get("Gemeinde") or "").strip()

        # Anti-join against Cohort B
        if (op_mastr_id and op_mastr_id in bess_operator_ids) or (norm_op, plz) in bess_company_plz:
            dropped_has_bess += 1
            continue

        brutto = row.get("Bruttoleistung")
        if brutto is None:
            continue
        brutto_kwp = float(brutto)
        if brutto_kwp <= min_kwp:
            continue

        comm_date = parse_mastr_date(row.get("InbetriebnahmeDatum")) or parse_mastr_date(
            row.get("EegInbetriebnahmeDatum")
        )
        netto = row.get("Nettonennleistung")
        mod_cnt = row.get("AnzahlSolarModule")

        unit = RawPlantUnit(
            mastr_unit_id=str(row.get("MaStRNummer") or ""),
            operator_mastr_id=op_mastr_id,
            operator_name=display_op,
            normalized_operator_name=norm_op,
            plz=plz,
            ort=ort,
            strasse=(row.get("Strasse") or "").strip() or None,
            hausnummer=(row.get("Hausnummer") or "").strip() or None,
            bundesland=(row.get("Bundesland") or "").strip() or None,
            bruttoleistung_kwp=brutto_kwp,
            nettonennleistung_kw=float(netto) if netto is not None else None,
            commissioning_date=comm_date,
            eeg_id=(row.get("EegAnlageMastrNummer") or "").strip() or None,
            art_der_solaranlage=art_label or None,
            nutzungsbereich=(row.get("NutzungsbereichGebSABezeichnung") or "").strip() or None,
            einspeisung_type=(row.get("VollTeilEinspeisungBezeichnung") or "").strip() or None,
            module_count=int(mod_cnt) if mod_cnt is not None else None,
        )
        valid_units.append(unit)

    logger.info(
        "Cohort A filtering summary: %d raw -> dropped %d non-corporate (GDPR), "
        "%d already-with-BESS, %d Freifläche -> %d qualifying corporate PV units",
        len(raw_pv_rows),
        dropped_non_corporate,
        dropped_has_bess,
        dropped_freiflaeche,
        len(valid_units),
    )

    # Aggregate multiple rooftop units at the same (operator, plz, ort)
    grouped: dict[tuple[str, str, str], list[RawPlantUnit]] = {}
    for unit in valid_units:
        op_key = unit.operator_mastr_id or unit.normalized_operator_name
        group_key = (op_key, unit.plz, unit.ort.lower())
        grouped.setdefault(group_key, []).append(unit)

    sites: list[AggregatedSite] = []
    for (op_key, plz, _ort_lower), units in grouped.items():
        # Sort units by capacity descending so primary metadata comes from largest array
        units.sort(key=lambda u: u.bruttoleistung_kwp, reverse=True)
        primary = units[0]
        total_kwp = round(sum(u.bruttoleistung_kwp for u in units), 2)
        net_vals = [u.nettonennleistung_kw for u in units if u.nettonennleistung_kw is not None]
        total_net_kw = round(sum(net_vals), 2) if net_vals else None

        # Use most recent commissioning date for summary display (loss engine scores per unit)
        dates = [u.commissioning_date for u in units if u.commissioning_date is not None]
        latest_date = max(dates) if dates else None

        # Build street address if available
        address: Optional[str] = None
        for u in units:
            if u.strasse:
                address = f"{u.strasse} {u.hausnummer}".strip() if u.hausnummer else u.strasse
                break

        site = AggregatedSite(
            site_key=f"{op_key}|{plz}|{primary.ort}",
            operator_mastr_id=primary.operator_mastr_id,
            company_name=primary.operator_name,
            normalized_company_name=primary.normalized_operator_name,
            plz=plz,
            ort=primary.ort,
            address=address,
            bundesland=primary.bundesland,
            mastr_unit_ids=sorted({u.mastr_unit_id for u in units if u.mastr_unit_id}),
            unit_count=len(units),
            total_kwp=total_kwp,
            total_net_kw=total_net_kw,
            commissioning_date=latest_date,
            nutzungsbereich=primary.nutzungsbereich,
            einspeisung_type=primary.einspeisung_type,
            units=units,
        )
        sites.append(site)

    sites.sort(key=lambda s: s.total_kwp, reverse=True)
    logger.info("Aggregated into %d unique commercial rooftop PV sites without BESS", len(sites))
    return sites
