"""CLI entry point for the gewerbespeicher-leads pipeline."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from src.enrich import enrich_top_leads
from src.export import export_audit_pdfs, export_cold_email_epc, export_leads_csv
from src.mastr import discover_commercial_rooftop_sites
from src.models import EnrichedContact, ScoredLead
from src.smard import analyze_site_losses, load_trailing_12m_smard

logger = logging.getLogger("gewerbespeicher_leads")


def configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("primp").setLevel(logging.WARNING)
    logging.getLogger("ddgs").setLevel(logging.WARNING)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gewerbespeicher-leads",
        description=(
            "Identify German commercial rooftop PV operators losing money during negative "
            "electricity price intervals, enrich Geschäftsführer Impressum contacts, and "
            "generate 1-page German B2B PDF loss audits."
        ),
    )
    parser.add_argument(
        "--plz-prefix",
        type=str,
        required=True,
        help="German postal code prefix to scan in MaStR (e.g., '80' or '8').",
    )
    parser.add_argument(
        "--enrich-top",
        type=int,
        default=25,
        help="Number of top-ranked sites to enrich via Impressum and generate PDFs for (default: 25).",
    )
    parser.add_argument(
        "--min-kwp",
        type=float,
        default=100.0,
        help="Minimum PV gross capacity in kWp (default: 100.0, mandatory Direktvermarktung threshold).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Output directory for CSV, PDF audits, and EPC cold email (default: output).",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Force fresh download of all SMARD weekly chunks instead of reusing .cache/smard.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )
    return parser


def run_pipeline(
    plz_prefix: str,
    enrich_top: int = 25,
    min_kwp: float = 100.0,
    output_dir: Path = Path("output"),
    use_cache: bool = True,
) -> list[ScoredLead]:
    """Execute the full 4-step live pipeline end-to-end."""
    logger.info("=== Step 1: MaStR Live Discovery (PLZ prefix '%s', > %.1f kWp) ===", plz_prefix, min_kwp)
    sites = discover_commercial_rooftop_sites(plz_prefix=plz_prefix, min_kwp=min_kwp)
    if not sites:
        logger.warning("No qualifying corporate rooftop PV sites without BESS found for PLZ %s.", plz_prefix)
        return []

    logger.info("=== Step 2: SMARD 15-Min Solar-Weighted Loss Engine ===")
    smard_df = load_trailing_12m_smard(use_cache=use_cache)

    scored: list[ScoredLead] = []
    for site in sites:
        loss = analyze_site_losses(site, smard_df)
        scored.append(ScoredLead(site=site, loss=loss))

    scored.sort(key=lambda item: item.loss.total_annual_impact_eur, reverse=True)
    for idx, item in enumerate(scored, start=1):
        item.rank = idx

    logger.info(
        "Scored %d sites. Top site: %s (%.1f kWp) -> %.2f EUR/year total impact",
        len(scored),
        scored[0].site.company_name,
        scored[0].site.total_kwp,
        scored[0].loss.total_annual_impact_eur,
    )

    logger.info("=== Step 3: Impressum Contact Enrichment (top %d sites) ===", min(enrich_top, len(scored)))
    top_sites = [lead.site for lead in scored[:enrich_top]]
    contacts_map = enrich_top_leads(top_sites, top_n=enrich_top)
    for lead in scored:
        if lead.site.site_key in contacts_map:
            lead.contact = contacts_map[lead.site.site_key]
        else:
            lead.contact = EnrichedContact()

    logger.info("=== Step 4: Exporting Deliverables to %s ===", output_dir)
    csv_path = export_leads_csv(scored, output_dir / "leads_scored.csv")
    pdfs = export_audit_pdfs(scored, output_dir / "audits", top_n=min(enrich_top, len(scored)))
    email_path = export_cold_email_epc(scored, output_dir / "cold_email_epc.md", plz_prefix=plz_prefix)

    verified_urls = sum(1 for l in scored[:enrich_top] if l.contact.impressum_url)
    verified_gf = sum(1 for l in scored[:enrich_top] if l.contact.geschaeftsfuehrer)
    verified_emails = sum(1 for l in scored[:enrich_top] if l.contact.email)
    verified_phones = sum(1 for l in scored[:enrich_top] if l.contact.phone)

    logger.info(
        "=== Pipeline Complete === Sites=%d | Enriched=%d (Impressum=%d, GF=%d, Email=%d, Phone=%d) | "
        "CSV=%s | PDFs=%d | Email=%s",
        len(scored),
        min(enrich_top, len(scored)),
        verified_urls,
        verified_gf,
        verified_emails,
        verified_phones,
        csv_path,
        len(pdfs),
        email_path,
    )
    return scored


def cli(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(verbose=args.verbose)
    run_pipeline(
        plz_prefix=args.plz_prefix,
        enrich_top=args.enrich_top,
        min_kwp=args.min_kwp,
        output_dir=args.output_dir,
        use_cache=not args.no_cache,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
