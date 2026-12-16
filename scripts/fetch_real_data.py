"""Fetch live, official Pan-EU renewable plant registries (MaStR DE, ODRE FR, WRI EU-27)
and live trailing 12-month SMARD day-ahead wholesale prices across 12 EU bidding zones.

Outputs:
  - web/data/assets.json  (real geolocated wind & solar plants across 20 EU countries)
  - web/data/markets.json (real trailing 12-month wholesale baseload & negative-price metrics from SMARD)
"""

from __future__ import annotations

import csv
import io
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.mastr import (
    DATA_ENDPOINT_URL,
    DEFAULT_HEADERS,
    _request_json_with_retry,
    _resolve_enum,
    clean_display_name,
    fetch_filter_schema,
    is_corporate_entity,
    parse_mastr_date,
)

OUT_DIR = ROOT / "web" / "data"
ODRE_URL = (
    "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
    "registre-national-installation-production-stockage-electricite-agrege/records"
)
WRI_CSV_URL = (
    "https://raw.githubusercontent.com/wri/global-power-plant-database/"
    "master/output_database/global_power_plant_database.csv"
)
SMARD_BASE = "https://www.smard.de/app/chart_data"

# Official SMARD Day-Ahead hourly price filter IDs (12 EU bidding zones)
SMARD_MARKETS = {
    "DE": {"label": "DE-LU", "filter_id": 4169, "region": "DE-LU"},
    "FR": {"label": "FR", "filter_id": 254, "region": "DE"},
    "NL": {"label": "NL", "filter_id": 258, "region": "DE"},
    "IT": {"label": "IT-North", "filter_id": 255, "region": "DE"},
    "BE": {"label": "BE", "filter_id": 4996, "region": "DE"},
    "AT": {"label": "AT", "filter_id": 4170, "region": "AT"},
    "DK1": {"label": "DK1", "filter_id": 252, "region": "DE"},
    "DK2": {"label": "DK2", "filter_id": 253, "region": "DE"},
    "SE4": {"label": "SE4", "filter_id": 257, "region": "DE"},
    "PL": {"label": "PL", "filter_id": 259, "region": "DE"},
    "CZ": {"label": "CZ", "filter_id": 260, "region": "DE"},
    "HU": {"label": "HU", "filter_id": 261, "region": "DE"},
}

WRI_EU_MAP = {
    "ESP": ("ES", "Spain", 20),
    "ITA": ("IT", "Italy", 20),
    "GBR": ("UK", "United Kingdom", 15),
    "PRT": ("PT", "Portugal", 20),
    "CZE": ("CZ", "Czechia", 20),
    "POL": ("PL", "Poland", 15),
    "NLD": ("NL", "Netherlands", 15),
    "GRC": ("GR", "Greece", 20),
    "ROU": ("RO", "Romania", 15),
    "IRL": ("IE", "Ireland", 15),
    "DNK": ("DK", "Denmark", 20),
    "BGR": ("BG", "Bulgaria", 15),
    "BEL": ("BE", "Belgium", 15),
    "EST": ("EE", "Estonia", 12),
    "FIN": ("FI", "Finland", 12),
    "SWE": ("SE", "Sweden", 15),
    "HUN": ("HU", "Hungary", 15),
    "AUT": ("AT", "Austria", 13),
    "SVK": ("SK", "Slovakia", 15),
    "CHE": ("CH", "Switzerland", 20),
    "NOR": ("NO", "Norway", 15),
    "HRV": ("HR", "Croatia", 14),
    "SVN": ("SI", "Slovenia", 15),
    "SRB": ("RS", "Serbia", 12),
    "BIH": ("BA", "Bosnia & Herzegovina", 12),
    "MNE": ("ME", "Montenegro", 12),
    "MKD": ("MK", "North Macedonia", 15),
    "ALB": ("AL", "Albania", 15),
    "LTU": ("LT", "Lithuania", 12),
    "LVA": ("LV", "Latvia", 10),
    "LUX": ("LU", "Luxembourg", 15),
    "CYP": ("CY", "Cyprus", 20),
}


def fetch_germany_mastr(client: httpx.Client) -> list[dict[str, Any]]:
    print("Fetching live Germany MaStR schema...", flush=True)
    schema = fetch_filter_schema(client)

    status_col = "Betriebs-Status"
    energy_col = "Energieträger"
    power_col = "Bruttoleistung der Einheit"

    in_betrieb = _resolve_enum(schema, status_col, "In Betrieb")
    wind_id = _resolve_enum(schema, energy_col, "Wind")
    solar_id = _resolve_enum(schema, energy_col, "Solare Strahlungsenergie")
    storage_id = _resolve_enum(schema, energy_col, "Speicher")

    assets: list[dict[str, Any]] = []
    cohorts = [
        ("Wind", wind_id, 2000, 2004, 2010, 140),
        ("Solar", solar_id, 1000, 2004, 2010, 140),
        ("Storage", storage_id, 1000, 2010, 2026, 120),
    ]

    for tech, energy_id, min_kw, min_yr, max_yr, max_keep in cohorts:
        filter_expr = (
            f"{status_col}~eq~'{in_betrieb}'"
            f"~and~{energy_col}~eq~'{energy_id}'"
            f"~and~{power_col}~gt~'{min_kw}'"
        )
        print(f"Querying MaStR DE {tech} (> {min_kw} kW)...", flush=True)
        payload = _request_json_with_retry(
            client,
            DATA_ENDPOINT_URL,
            params={"page": 1, "pageSize": 2500, "filter": filter_expr},
        )
        rows = payload.get("Data") or []
        print(f"  Received {len(rows)} raw MaStR {tech} rows (total: {payload.get('Total')})", flush=True)

        kept = 0
        seen_ids: set[str] = set()
        for row in rows:
            if kept >= max_keep:
                break
            mastr_id = (row.get("MaStRNummer") or "").strip()
            if not mastr_id or mastr_id in seen_ids:
                continue

            op_raw = row.get("AnlagenbetreiberName") or ""
            if not is_corporate_entity(op_raw):
                continue

            try:
                comm_date = parse_mastr_date(row.get("InbetriebnahmeDatum"))
            except (OSError, ValueError, OverflowError):
                comm_date = None
            if not comm_date or not (min_yr <= comm_date.year <= max_yr):
                continue

            kw = float(row.get("Nettonennleistung") or row.get("Bruttoleistung") or 0)
            mw = round(kw / 1000.0, 2)
            if mw < 0.5:
                continue

            seen_ids.add(mastr_id)
            expiry_year = None if tech == "Storage" else comm_date.year + 20
            plz = (row.get("Plz") or "").strip()
            ort = (row.get("Ort") or "").strip()
            land = (row.get("Bundesland") or "").strip()
            region = " ".join(x for x in [plz, ort] if x) or land or "Germany"
            if land and land not in region:
                region = f"{region}, {land}"

            dso = clean_display_name(str(row.get("NetzbetreiberNamen") or "Regional DSO"))
            voltage = clean_display_name(str(row.get("SpannungsebenenNamen") or "MV/HV"))
            name = clean_display_name(str(row.get("EinheitName") or f"{tech} {ort or plz}"))
            operator = clean_display_name(op_raw)
            lat_raw = row.get("Breitengrad")
            lon_raw = row.get("Laengengrad") or row.get("Längengrad")
            lat = round(float(lat_raw), 4) if lat_raw not in (None, "") else None
            lon = round(float(lon_raw), 4) if lon_raw not in (None, "") else None

            if tech == "Storage":
                status_note = "Active BESS · Grid arbitrage / FCR / aFRR"
            elif expiry_year and expiry_year <= 2026:
                status_note = "Ü20 post-EEG · Repowering / BESS fit"
            else:
                status_note = f"EEG 20-yr ends {expiry_year} · Active grid hookup"

            assets.append(
                {
                    "id": mastr_id,
                    "name": name,
                    "operator": operator,
                    "country": "DE",
                    "region": region,
                    "tech": tech,
                    "mw": mw,
                    "built": comm_date.year,
                    "builtDate": comm_date.isoformat(),
                    "expiry": expiry_year,
                    "dso": dso,
                    "voltage": voltage,
                    "source": "MaStR",
                    "note": status_note,
                    "lat": lat,
                    "lon": lon,
                }
            )
            kept += 1

        time.sleep(0.3)

    return assets


def fetch_france_commune_coords(client: httpx.Client) -> dict[str, tuple[float, float]]:
    print("Fetching official French commune coordinates (geo.api.gouv.fr)...", flush=True)
    coords: dict[str, tuple[float, float]] = {}
    try:
        r = client.get("https://geo.api.gouv.fr/communes", params={"fields": "code,centre"}, timeout=30.0)
        r.raise_for_status()
        for item in r.json():
            code = item.get("code")
            c = (item.get("centre") or {}).get("coordinates")
            if code and isinstance(c, list) and len(c) == 2:
                coords[str(code)] = (round(float(c[1]), 4), round(float(c[0]), 4))
        print(f"  Loaded {len(coords)} French commune centroids", flush=True)
    except Exception as exc:
        print(f"  WARN: FR commune coords failed: {exc}", flush=True)
    return coords


def fetch_france_odre(client: httpx.Client) -> list[dict[str, Any]]:
    print("Fetching live France ODRE registry...", flush=True)
    fr_coords = fetch_france_commune_coords(client)
    assets: list[dict[str, Any]] = []

    queries = [
        ("Wind", "Eolien", 15, "2006-01-01", "2015-12-31"),
        ("Solar", "Solaire", 20, "2006-01-01", "2011-12-31"),
        ("Hydro", "Hydraulique", None, "1950-01-01", "2020-12-31"),
        ("Storage", "Stockage non hydraulique", None, "2010-01-01", "2026-12-31"),
    ]

    for tech, filiere, tariff_years, start_d, end_d in queries:
        where_clause = f"filiere = '{filiere}' and puismaxinstallee >= 1000"
        if tech in ("Wind", "Solar"):
            where_clause += (
                f" and datemiseenservice_date >= '{start_d}'"
                f" and datemiseenservice_date <= '{end_d}'"
            )
        all_rows: list[dict[str, Any]] = []
        offsets = (0, 100) if tech in ("Wind", "Solar") else (0,)
        for offset in offsets:
            resp = client.get(
                ODRE_URL,
                params={
                    "limit": 100,
                    "offset": offset,
                    "order_by": "puismaxinstallee desc",
                    "where": where_clause,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            batch = resp.json().get("results") or []
            all_rows.extend(batch)
            if len(batch) < 100:
                break
            time.sleep(0.2)

        print(f"  Received {len(all_rows)} live ODRE FR {tech} rows", flush=True)
        seen: set[str] = set()
        for r in all_rows:
            name = (r.get("nominstallation") or "").strip()
            commune = (r.get("commune") or "").strip()
            region_name = (r.get("region") or "").strip()
            dept = (r.get("departement") or "").strip()
            insee = (r.get("codeinseecommune") or "").strip()
            comm_raw = (r.get("datemiseenservice_date") or r.get("datemiseenservice") or "").strip()
            built_year = None
            if comm_raw and len(comm_raw) >= 4:
                try:
                    built_year = int(comm_raw[:4])
                except ValueError:
                    built_year = None
            if tech in ("Wind", "Solar") and built_year is None:
                continue

            kw = float(r.get("puismaxinstallee") or 0)
            mw = round(kw / 1000.0, 2)
            if mw < 1.0:
                continue

            site_id = f"ODRE-{tech[:1]}-{insee or 'FR'}-{built_year or 0}-{int(kw)}"
            if site_id in seen:
                continue
            seen.add(site_id)

            expiry_year = (built_year + tariff_years) if (built_year and tariff_years) else None
            dso = (r.get("gestionnaire") or "Enedis / RTE").strip()
            poste = (r.get("postesource") or "").strip()
            if poste:
                dso = f"{dso} ({poste})"
            voltage = (r.get("tensionraccordement") or "HTA / HTB").strip()
            regime = (r.get("regime") or "En service").strip()
            display_name = name if name and name.lower() != "installation anonyme" else f"{tech} {commune or dept}"
            loc = ", ".join(x for x in [commune, region_name or dept] if x) or "France"
            lat, lon = fr_coords.get(insee, (None, None))

            if tech == "Storage":
                note = f"Active French BESS · {regime}"
            elif tech == "Hydro":
                note = f"French hydropower · {regime}"
            elif expiry_year and expiry_year <= 2026:
                note = f"{tariff_years}-yr OA/CRE ended {expiry_year} · Post-subsidy PPA / BESS"
            else:
                note = f"{tariff_years}-yr OA/CRE ends {expiry_year} · {regime}"

            assets.append(
                {
                    "id": site_id,
                    "name": display_name,
                    "operator": dso + " connected",
                    "country": "FR",
                    "region": loc,
                    "tech": tech,
                    "mw": mw,
                    "built": built_year,
                    "builtDate": comm_raw[:10],
                    "expiry": expiry_year,
                    "dso": dso,
                    "voltage": voltage,
                    "source": "ODRE",
                    "note": note,
                    "lat": lat,
                    "lon": lon,
                }
            )

    return assets


def fetch_wri_pan_eu(client: httpx.Client) -> list[dict[str, Any]]:
    print("Fetching Pan-EU plants from WRI Global Power Plant Database...", flush=True)
    resp = client.get(WRI_CSV_URL, timeout=60.0)
    resp.raise_for_status()

    by_country: dict[str, list[dict[str, Any]]] = {}
    for row in csv.DictReader(io.StringIO(resp.text)):
        iso3 = (row.get("country") or "").strip()
        if iso3 not in WRI_EU_MAP:
            continue
        fuel = (row.get("primary_fuel") or "").strip()
        if fuel not in ("Wind", "Solar", "Hydro", "Storage"):
            continue
        try:
            mw = round(float(row.get("capacity_mw") or 0), 2)
            lat = round(float(row.get("latitude")), 4)
            lon = round(float(row.get("longitude")), 4)
        except (TypeError, ValueError):
            continue
        if mw < 2.0:
            continue

        iso2, country_name, tariff_years = WRI_EU_MAP[iso3]
        raw_year = (row.get("commissioning_year") or "").strip()
        built_year = None
        expiry_year = None
        if raw_year:
            try:
                built_year = int(round(float(raw_year)))
                if 1940 <= built_year <= 2024:
                    if fuel in ("Wind", "Solar") and built_year >= 1995:
                        expiry_year = built_year + tariff_years
                else:
                    built_year = None
            except ValueError:
                pass

        owner = (row.get("owner") or "").strip() or f"{country_name} IPP / Utility"
        name = (row.get("name") or f"{fuel} Plant").strip()
        gppd_id = (row.get("gppd_idnr") or f"WRI-{iso2}-{len(by_country.get(iso2, []))}").strip()
        src_note = (row.get("source") or "National Registry").strip()

        if fuel == "Storage":
            note = f"Utility-scale battery / storage · {src_note}"
        elif fuel == "Hydro":
            note = f"Hydropower asset · {src_note}"
        elif expiry_year and expiry_year <= 2026:
            note = f"Post-subsidy ({tariff_years}-yr window) · Repowering / BESS"
        elif expiry_year:
            note = f"Est. tariff end {expiry_year} · {src_note}"
        else:
            note = f"Utility-scale grid hookup · {src_note}"

        by_country.setdefault(iso2, []).append(
            {
                "id": gppd_id,
                "name": name,
                "operator": owner,
                "country": iso2,
                "region": country_name,
                "tech": fuel,
                "mw": mw,
                "built": built_year,
                "builtDate": str(built_year) if built_year else None,
                "expiry": expiry_year,
                "dso": f"{country_name} TSO/DSO",
                "voltage": "HV / MV",
                "source": "WRI GPPD",
                "note": note,
                "lat": lat,
                "lon": lon,
            }
        )

    # Keep top sites per country (up to 160 for big markets like ES/IT/PT/CZ, all for smaller EU markets)
    assets: list[dict[str, Any]] = []
    for iso2, items in sorted(by_country.items()):
        items.sort(key=lambda x: (x["expiry"] is None, x["expiry"] or 9999, -x["mw"]))
        kept = items[:150]
        assets.extend(kept)
        print(f"  WRI {iso2}: kept {len(kept)} / {len(items)} plants", flush=True)

    return assets


def fetch_smard_markets(client: httpx.Client) -> dict[str, Any]:
    print("Fetching live trailing 12-month SMARD day-ahead prices (12 EU zones)...", flush=True)
    markets: dict[str, Any] = {}

    default_params = {"capWind": 0.86, "capSolar": 0.70, "cfWind": 0.25, "cfSolar": 0.12, "balPap": 4.0, "balBase": 7.2, "goo": 1.2, "bessLift": 0.13}
    overrides = {
        "DE": {"capWind": 0.85, "capSolar": 0.68, "cfWind": 0.24, "cfSolar": 0.115, "balPap": 4.2, "balBase": 7.5, "goo": 1.2, "bessLift": 0.14},
        "FR": {"capWind": 0.88, "capSolar": 0.72, "cfWind": 0.25, "cfSolar": 0.135, "balPap": 3.1, "balBase": 6.2, "goo": 1.1, "bessLift": 0.11},
        "NL": {"capWind": 0.85, "capSolar": 0.67, "cfWind": 0.28, "cfSolar": 0.110, "balPap": 4.4, "balBase": 7.6, "goo": 1.4, "bessLift": 0.15},
        "IT": {"capWind": 0.90, "capSolar": 0.81, "cfWind": 0.23, "cfSolar": 0.165, "balPap": 4.5, "balBase": 7.9, "goo": 1.3, "bessLift": 0.13},
        "DK1": {"capWind": 0.82, "capSolar": 0.68, "cfWind": 0.31, "cfSolar": 0.105, "balPap": 3.8, "balBase": 7.0, "goo": 1.3, "bessLift": 0.15},
        "DK2": {"capWind": 0.83, "capSolar": 0.69, "cfWind": 0.30, "cfSolar": 0.105, "balPap": 3.8, "balBase": 7.0, "goo": 1.3, "bessLift": 0.15},
        "SE4": {"capWind": 0.84, "capSolar": 0.74, "cfWind": 0.29, "cfSolar": 0.10, "balPap": 3.5, "balBase": 6.5, "goo": 1.2, "bessLift": 0.12},
        "PL": {"capWind": 0.88, "capSolar": 0.71, "cfWind": 0.26, "cfSolar": 0.115, "balPap": 4.6, "balBase": 8.0, "goo": 1.3, "bessLift": 0.14},
    }

    for code, cfg in SMARD_MARKETS.items():
        fid = cfg["filter_id"]
        reg = cfg["region"]
        try:
            idx_url = f"{SMARD_BASE}/{fid}/{reg}/index_hour.json"
            r = client.get(idx_url, timeout=20.0)
            r.raise_for_status()
            timestamps = sorted(r.json().get("timestamps") or [])
            selected = timestamps[-52:]
            vals: list[float] = []
            for ts in selected:
                c_url = f"{SMARD_BASE}/{fid}/{reg}/{fid}_{reg}_hour_{ts}.json"
                cr = client.get(c_url, timeout=20.0)
                if cr.status_code != 200:
                    continue
                for pt in cr.json().get("series") or []:
                    if len(pt) >= 2 and pt[1] is not None:
                        vals.append(float(pt[1]))
            if not vals:
                continue
            avg_price = round(sum(vals) / len(vals), 2)
            neg_hours = sum(1 for v in vals if v < 0)
            print(f"  SMARD {code} ({cfg['label']}): {len(vals)} hrs | avg €{avg_price}/MWh | neg hrs: {neg_hours}", flush=True)
            markets[code] = {
                "label": cfg["label"],
                "baseload": avg_price,
                "negHours12m": neg_hours,
                "sampleHours": len(vals),
                "source": "SMARD (Bundesnetzagentur)",
                **overrides.get(code, default_params),
            }
        except Exception as exc:
            print(f"  WARN: SMARD failed for {code}: {exc}", flush=True)

    return markets


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=True, timeout=60.0) as client:
        de_assets = fetch_germany_mastr(client)
        fr_assets = fetch_france_odre(client)
        eu_assets = fetch_wri_pan_eu(client)

    with httpx.Client(
        headers={"User-Agent": "greez-data-pipeline/0.1", "Accept": "application/json"},
        follow_redirects=True,
        timeout=30.0,
    ) as smard_client:
        markets = fetch_smard_markets(smard_client)

    all_assets = sorted(de_assets + fr_assets + eu_assets, key=lambda x: (-x["mw"], x["expiry"] or 9999))
    countries = sorted({a["country"] for a in all_assets})

    assets_payload = {
        "fetchedAt": fetched_at,
        "countries": countries,
        "sources": [
            {"code": "DE", "name": "Bundesnetzagentur MaStR", "count": len(de_assets)},
            {"code": "FR", "name": "ODRE Registre National", "count": len(fr_assets)},
            {"code": "EU", "name": "WRI Global Power Plant Database", "count": len(eu_assets)},
        ],
        "count": len(all_assets),
        "totalMw": round(sum(a["mw"] for a in all_assets), 1),
        "assets": all_assets,
    }

    markets_payload = {
        "fetchedAt": fetched_at,
        "source": "SMARD (Bundesnetzagentur Day-Ahead Hourly, trailing 12m)",
        "markets": markets,
    }

    (OUT_DIR / "assets.json").write_text(json.dumps(assets_payload, ensure_ascii=False), encoding="utf-8")
    (OUT_DIR / "markets.json").write_text(json.dumps(markets_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"\nDONE: Wrote {len(all_assets)} REAL EU assets across {len(countries)} countries "
        f"({assets_payload['totalMw']} MW) and {len(markets)} REAL SMARD markets to {OUT_DIR}",
        flush=True,
    )


if __name__ == "__main__":
    main()
