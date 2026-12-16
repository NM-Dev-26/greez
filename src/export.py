"""Step 4: Export CSV, 1-page German executive PDF audits, and EPC cold email."""

from __future__ import annotations

import csv
import logging
import re
from datetime import date
from pathlib import Path

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.models import ScoredLead

logger = logging.getLogger(__name__)

NAVY = colors.HexColor("#0F2942")
TEAL = colors.HexColor("#0B6E4F")
SLATE_BG = colors.HexColor("#F4F7FA")
BORDER = colors.HexColor("#D5DEE8")
TEXT_DARK = colors.HexColor("#1B2430")
TEXT_MUTED = colors.HexColor("#5B6878")
ACCENT_RED = colors.HexColor("#B43B2E")


def slugify_company(name: str, max_len: int = 48) -> str:
    """Create filesystem-safe lowercase ASCII slug from German company name."""
    s = name.lower()
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:max_len].strip("_") or "unternehmen"


def format_eur_de(val: float, decimals: int = 0) -> str:
    """Format euro amounts in German locale style (e.g. '12.450 €')."""
    formatted = f"{val:,.{decimals}f}"
    formatted = formatted.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{formatted} €"


def format_num_de(val: float, decimals: int = 1) -> str:
    """Format numeric value in German locale style."""
    formatted = f"{val:,.{decimals}f}"
    return formatted.replace(",", "X").replace(".", ",").replace("X", ".")


def export_leads_csv(leads: list[ScoredLead], output_path: Path) -> Path:
    """Write clean UTF-8 CSV of all scored leads."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "rank",
        "mastr_unit_ids",
        "operator_mastr_id",
        "company_name",
        "plz",
        "ort",
        "address",
        "bundesland",
        "unit_count",
        "total_kwp",
        "commissioning_date",
        "eeg_rule",
        "neg_solar_hours",
        "exposed_neg_mwh",
        "neg_spot_bleed_eur",
        "bess_kw",
        "bess_kwh",
        "bess_arbitrage_eur",
        "total_annual_impact_eur",
        "website_url",
        "geschaeftsfuehrer",
        "email",
        "phone",
        "impressum_url",
    ]

    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for lead in leads:
            writer.writerow(
                {
                    "rank": lead.rank,
                    "mastr_unit_ids": ";".join(lead.site.mastr_unit_ids),
                    "operator_mastr_id": lead.site.operator_mastr_id or "",
                    "company_name": lead.site.company_name,
                    "plz": lead.site.plz,
                    "ort": lead.site.ort,
                    "address": lead.site.address or "",
                    "bundesland": lead.site.bundesland or "",
                    "unit_count": lead.site.unit_count,
                    "total_kwp": lead.site.total_kwp,
                    "commissioning_date": (
                        lead.site.commissioning_date.isoformat() if lead.site.commissioning_date else ""
                    ),
                    "eeg_rule": lead.loss.eeg_rule_label,
                    "neg_solar_hours": lead.loss.neg_solar_hours,
                    "exposed_neg_mwh": lead.loss.exposed_neg_mwh,
                    "neg_spot_bleed_eur": lead.loss.neg_spot_bleed_eur,
                    "bess_kw": lead.loss.bess_kw,
                    "bess_kwh": lead.loss.bess_kwh,
                    "bess_arbitrage_eur": lead.loss.bess_arbitrage_eur,
                    "total_annual_impact_eur": lead.loss.total_annual_impact_eur,
                    "website_url": lead.contact.website_url or "",
                    "geschaeftsfuehrer": lead.contact.geschaeftsfuehrer or "",
                    "email": lead.contact.email or "",
                    "phone": lead.contact.phone or "",
                    "impressum_url": lead.contact.impressum_url or "",
                }
            )

    logger.info("Exported %d scored leads to %s", len(leads), output_path)
    return output_path


def _build_monthly_chart(lead: ScoredLead, width: float, height: float = 148.0) -> Drawing:
    """Create a clean 12-month bar chart of negative-price loss vs. BESS arbitrage (EUR)."""
    drawing = Drawing(width, height)

    monthly = lead.loss.monthly_breakdown[-12:]
    labels = [m.month[2:] for m in monthly]  # YY-MM
    bleed_vals = [m.neg_spot_bleed_eur for m in monthly]
    arb_vals = [m.bess_arbitrage_eur for m in monthly]

    max_val = max([v for v in (bleed_vals + arb_vals)] + [100.0])
    y_max = max(100.0, ((int(max_val) // 500) + 1) * 500.0) if max_val >= 500 else max(100.0, round(max_val * 1.25, -1))

    chart = VerticalBarChart()
    chart.x = 42
    chart.y = 24
    chart.width = width - 54
    chart.height = height - 48
    chart.data = [bleed_vals, arb_vals]
    chart.groupSpacing = 6
    chart.barSpacing = 1.5
    chart.bars[0].fillColor = ACCENT_RED
    chart.bars[0].strokeColor = None
    chart.bars[1].fillColor = TEAL
    chart.bars[1].strokeColor = None

    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = y_max
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labels.fillColor = TEXT_MUTED
    chart.valueAxis.strokeColor = BORDER
    chart.valueAxis.gridStrokeColor = colors.HexColor("#E8EEF4")
    chart.valueAxis.visibleGrid = True

    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 7
    chart.categoryAxis.labels.fillColor = TEXT_MUTED
    chart.categoryAxis.strokeColor = BORDER

    drawing.add(chart)

    # Compact legend at top-right of chart drawing
    legend_y = height - 13
    drawing.add(Rect(42, legend_y, 8, 8, fillColor=ACCENT_RED, strokeColor=None))
    drawing.add(
        String(54, legend_y + 1, "Negativpreis-Verlust (€/Monat)", fontName="Helvetica", fontSize=7.5, fillColor=TEXT_DARK)
    )
    drawing.add(Rect(205, legend_y, 8, 8, fillColor=TEAL, strokeColor=None))
    drawing.add(
        String(217, legend_y + 1, "BESS-Abend-Arbitrage (€/Monat)", fontName="Helvetica", fontSize=7.5, fillColor=TEXT_DARK)
    )

    return drawing


def _draw_footer(canvas, doc) -> None:
    """Draw fixed bottom data attribution footer on page 1 without overlap."""
    canvas.saveState()
    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.6)
    canvas.line(36, 32, A4[0] - 36, 32)
    canvas.setFont("Helvetica", 6.6)
    canvas.setFillColor(TEXT_MUTED)
    canvas.drawString(
        36,
        21,
        "Datenquellen: MaStR (DL-DE-BY-2.0) & SMARD (CC BY 4.0) der Bundesnetzagentur.",
    )
    canvas.drawRightString(
        A4[0] - 36,
        21,
        f"Stand: {date.today().strftime('%d.%m.%Y')} | Vertrauliche B2B-Potenzialanalyse",
    )
    canvas.restoreState()


def generate_audit_pdf(lead: ScoredLead, output_path: Path) -> Path:
    """Generate an executive 1-page German B2B PDF loss audit for a single lead."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=28,
        bottomMargin=40,
        title=f"Potenzialanalyse {lead.site.company_name}",
    )
    usable_w = A4[0] - 72  # ~523 pt

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AuditTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=12.5,
        leading=15.5,
        textColor=colors.white,
    )
    subtitle_style = ParagraphStyle(
        "AuditSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#CFDCE8"),
    )
    section_style = ParagraphStyle(
        "SectionHead",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=12,
        textColor=NAVY,
        spaceBefore=4,
        spaceAfter=4,
    )
    cell_label = ParagraphStyle(
        "CellLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.8,
        leading=10,
        textColor=TEXT_MUTED,
    )
    cell_val = ParagraphStyle(
        "CellVal",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.0,
        leading=10.2,
        textColor=TEXT_DARK,
    )
    kpi_label = ParagraphStyle(
        "KpiLabel",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        textColor=TEXT_MUTED,
        alignment=1,
    )
    kpi_num = ParagraphStyle(
        "KpiNum",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=16,
        textColor=NAVY,
        alignment=1,
    )
    kpi_num_accent = ParagraphStyle(
        "KpiNumAccent",
        parent=kpi_num,
        textColor=TEAL,
    )
    kpi_num_red = ParagraphStyle(
        "KpiNumRed",
        parent=kpi_num,
        textColor=ACCENT_RED,
    )
    body_small = ParagraphStyle(
        "BodySmall",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.0,
        leading=11.0,
        textColor=TEXT_DARK,
    )

    story = []

    # 1. Executive Header Band
    header_table = Table(
        [
            [
                Paragraph(
                    "Potenzialanalyse: § 51 EEG Negativpreis-Verluste &amp; Gewerbespeicher-Dimensionierung",
                    title_style,
                )
            ],
            [
                Paragraph(
                    f"{lead.site.company_name} &nbsp;|&nbsp; {lead.site.plz} {lead.site.ort} &nbsp;|&nbsp; "
                    f"Analysezeitraum (SMARD 15-Min): {lead.loss.analysis_start_date} bis {lead.loss.analysis_end_date}",
                    subtitle_style,
                )
            ],
        ],
        colWidths=[usable_w],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 9),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 1),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 9),
            ]
        )
    )
    story.append(header_table)
    story.append(Spacer(1, 8))

    # 2. 4-Column KPI Row
    kpi_w = usable_w / 4.0
    kpi_table = Table(
        [
            [
                Paragraph("PV-Dachleistung", kpi_label),
                Paragraph("Negativpreis-Verlust / Jahr", kpi_label),
                Paragraph("BESS-Arbitrage / Jahr", kpi_label),
                Paragraph("Gesamtpotenzial / Jahr", kpi_label),
            ],
            [
                Paragraph(f"{format_num_de(lead.site.total_kwp, 1)} kWp", kpi_num),
                Paragraph(format_eur_de(lead.loss.neg_spot_bleed_eur), kpi_num_red),
                Paragraph(format_eur_de(lead.loss.bess_arbitrage_eur), kpi_num),
                Paragraph(format_eur_de(lead.loss.total_annual_impact_eur), kpi_num_accent),
            ],
        ],
        colWidths=[kpi_w] * 4,
    )
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_BG),
                ("BOX", (0, 0), (0, -1), 0.6, BORDER),
                ("BOX", (1, 0), (1, -1), 0.6, BORDER),
                ("BOX", (2, 0), (2, -1), 0.6, BORDER),
                ("BOX", (3, 0), (3, -1), 1.0, TEAL),
                ("TOPPADDING", (0, 0), (-1, 0), 6),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 1),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 7),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 9))

    # 3. Side-by-Side Plant Specs (MaStR) & Contact (Impressum)
    mastr_ids_display = ", ".join(lead.site.mastr_unit_ids[:2])
    if len(lead.site.mastr_unit_ids) > 2:
        mastr_ids_display += f" (+{len(lead.site.mastr_unit_ids) - 2})"

    addr_line = f"{lead.site.address}, {lead.site.plz} {lead.site.ort}" if lead.site.address else f"{lead.site.plz} {lead.site.ort}"
    comm_str = lead.site.commissioning_date.strftime("%d.%m.%Y") if lead.site.commissioning_date else "k. A."

    na = "Nicht öffentlich verifiziert"
    imp_url_short = lead.contact.impressum_url or na
    if len(imp_url_short) > 48:
        imp_url_short = imp_url_short[:45] + "..."

    left_rows = [
        [Paragraph("<b>Anlagendaten (MaStR-Register)</b>", section_style), ""],
        [Paragraph("Betreiber", cell_label), Paragraph(lead.site.company_name, cell_val)],
        [Paragraph("Standort", cell_label), Paragraph(addr_line, cell_val)],
        [Paragraph("MaStR-Einheit(en)", cell_label), Paragraph(mastr_ids_display, cell_val)],
        [Paragraph("Inbetriebnahme", cell_label), Paragraph(f"{comm_str} ({lead.site.unit_count} Einheit(en))", cell_val)],
        [Paragraph("Anwendbare Regel", cell_label), Paragraph(lead.loss.eeg_rule_label, cell_val)],
        [Paragraph("Gebäudenutzung", cell_label), Paragraph(lead.site.nutzungsbereich or "Gewerbe / Industrie", cell_val)],
    ]
    right_rows = [
        [Paragraph("<b>Unternehmenskontakt (Impressum)</b>", section_style), ""],
        [Paragraph("Geschäftsführung", cell_label), Paragraph(lead.contact.geschaeftsfuehrer or na, cell_val)],
        [Paragraph("Website", cell_label), Paragraph(lead.contact.website_url or na, cell_val)],
        [Paragraph("E-Mail", cell_label), Paragraph(lead.contact.email or na, cell_val)],
        [Paragraph("Telefon", cell_label), Paragraph(lead.contact.phone or na, cell_val)],
        [Paragraph("Impressum-Quelle", cell_label), Paragraph(imp_url_short, cell_val)],
        [Paragraph("Bestandsspeicher", cell_label), Paragraph("Kein Stromspeicher im MaStR registriert", cell_val)],
    ]

    half_w = (usable_w - 10) / 2.0
    sub_style = TableStyle(
        [
            ("SPAN", (0, 0), (1, 0)),
            ("LINEBELOW", (0, 0), (1, 0), 0.8, NAVY),
            ("LINEBELOW", (0, 1), (1, -1), 0.35, colors.HexColor("#E6ECF2")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ]
    )
    left_tbl = Table(left_rows, colWidths=[half_w * 0.36, half_w * 0.64])
    left_tbl.setStyle(sub_style)
    right_tbl = Table(right_rows, colWidths=[half_w * 0.36, half_w * 0.64])
    right_tbl.setStyle(sub_style)

    meta_wrapper = Table([[left_tbl, "", right_tbl]], colWidths=[half_w, 10, half_w])
    meta_wrapper.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(meta_wrapper)
    story.append(Spacer(1, 9))

    # 4. Trailing 12-Month SMARD Loss Breakdown Table
    story.append(Paragraph("Negativpreis-Exposition &amp; Vermarktungsverlust (letzte 12 Monate)", section_style))
    breakdown_rows = [
        [
            Paragraph("<b>Kennzahl (15-Minuten-Basis, DE-LU / 950 kWh/kWp/a)</b>", cell_label),
            Paragraph("<b>Wert</b>", cell_label),
            Paragraph("<b>Erläuterung</b>", cell_label),
        ],
        [
            Paragraph("Betroffene Solarstunden mit negativem Spotpreis", cell_val),
            Paragraph(f"{format_num_de(lead.loss.neg_solar_hours, 1)} h", cell_val),
            Paragraph(f"Qualifizierende Intervalle gemäß {lead.loss.eeg_rule_label}", cell_val),
        ],
        [
            Paragraph("Betroffene Solar-Einspeisemenge", cell_val),
            Paragraph(f"{format_num_de(lead.loss.exposed_neg_mwh, 1)} MWh", cell_val),
            Paragraph("Physisch gewichtet nach realer DE-PV-Erzeugungskurve", cell_val),
        ],
        [
            Paragraph("Ø DE-LU Spotpreis in Negativstunden / Abend-Peak", cell_val),
            Paragraph(
                f"{format_num_de(lead.loss.avg_neg_price_eur_mwh, 1)} / {format_num_de(lead.loss.avg_evening_peak_eur_mwh, 1)} €/MWh",
                cell_val,
            ),
            Paragraph("Negativpreis-Mittel vs. Abend-Peak (17:00–21:00 Uhr)", cell_val),
        ],
        [
            Paragraph("Direkter Negativpreis-Verlust inkl. Marktwert-Ausfall", cell_val),
            Paragraph(f"<b>{format_eur_de(lead.loss.neg_spot_bleed_eur)}</b>", cell_val),
            Paragraph("Negativer Spotpreis + entgangener Referenzmarktwert (~75 €/MWh)", cell_val),
        ],
        [
            Paragraph("Zusätzlicher BESS-Arbitrage-Erlös (Abend-Entladung)", cell_val),
            Paragraph(f"<b>{format_eur_de(lead.loss.bess_arbitrage_eur)}</b>", cell_val),
            Paragraph("88 % Wirkungsgrad, max. 1 Zyklus/Tag, Entladung 17–21 Uhr", cell_val),
        ],
    ]
    bd_tbl = Table(breakdown_rows, colWidths=[usable_w * 0.40, usable_w * 0.21, usable_w * 0.39])
    bd_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SLATE_BG),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, NAVY),
                ("LINEBELOW", (0, 1), (-1, -1), 0.35, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(bd_tbl)
    story.append(Spacer(1, 8))

    # 5. Monthly Bar Chart
    story.append(Paragraph("Monatliche Verteilung: Negativpreis-Verlust vs. Speicher-Arbitrage (EUR)", section_style))
    story.append(_build_monthly_chart(lead, width=usable_w, height=142.0))
    story.append(Spacer(1, 7))

    # 6. Recommended Commercial BESS Sizing Box
    bess_box = Table(
        [
            [
                Paragraph(
                    f"<b>Empfohlene Gewerbespeicher-Dimensionierung (1C / 2h): "
                    f"{format_num_de(lead.loss.bess_kw, 0)} kW / {format_num_de(lead.loss.bess_kwh, 0)} kWh</b>",
                    ParagraphStyle("BessHead", parent=section_style, textColor=TEAL, spaceBefore=0, spaceAfter=2),
                )
            ],
            [
                Paragraph(
                    f"Ein gewerblicher Batteriespeicher mit <b>{format_num_de(lead.loss.bess_kw, 0)} kW</b> Wechselrichterleistung "
                    f"und <b>{format_num_de(lead.loss.bess_kwh, 0)} kWh</b> nutzbarer Kapazität (0,5× / 1,0× PV-Leistung) fängt "
                    f"mittägliche Negativpreis-Spitzen ab und verschiebt die Energie mit 88 % Wirkungsgrad in den "
                    f"Abend-Peak (17:00–21:00 Uhr, Ø {format_num_de(lead.loss.avg_evening_peak_eur_mwh, 1)} €/MWh). "
                    f"Gesamtwirtschaftliches Jahrespotenzial allein aus Negativpreis-Vermeidung und Spot-Arbitrage: "
                    f"<b>{format_eur_de(lead.loss.total_annual_impact_eur)} / Jahr</b> (zusätzliches Peak-Shaving und "
                    f"Eigenverbrauchsoptimierung nicht eingerechnet).",
                    body_small,
                )
            ],
        ],
        colWidths=[usable_w],
    )
    bess_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EEF7F4")),
                ("BOX", (0, 0), (-1, -1), 0.9, TEAL),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, 0), 7),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 1),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
            ]
        )
    )
    story.append(bess_box)

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return output_path


def export_audit_pdfs(leads: list[ScoredLead], audits_dir: Path, top_n: int) -> list[Path]:
    """Generate 1-page German PDF loss audits for each of the top_n enriched leads."""
    audits_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    for lead in leads[:top_n]:
        slug = slugify_company(lead.site.company_name)
        pdf_path = audits_dir / f"{lead.site.plz}_{slug}.pdf"
        generate_audit_pdf(lead, pdf_path)
        generated.append(pdf_path)
    logger.info("Generated %d executive 1-page PDF audits in %s", len(generated), audits_dir)
    return generated


def export_cold_email_epc(leads: list[ScoredLead], output_path: Path, plz_prefix: str) -> Path:
    """Generate a ready-to-send German B2B cold email for a commercial BESS EPC MD."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Prefer enriched leads that have at least a verified website or GF, else top 3 overall
    enriched_first = sorted(
        leads[:10],
        key=lambda l: (
            1 if (l.contact.geschaeftsfuehrer and l.contact.email) else 0,
            1 if l.contact.impressum_url else 0,
            l.loss.total_annual_impact_eur,
        ),
        reverse=True,
    )
    proof_leads = enriched_first[:3]

    bullet_lines = []
    for lead in proof_leads:
        mastr_ref = lead.site.mastr_unit_ids[0] if lead.site.mastr_unit_ids else "MaStR"
        gf_part = (
            f"Geschäftsführung: {lead.contact.geschaeftsfuehrer}"
            if lead.contact.geschaeftsfuehrer
            else "Geschäftsführung: im Impressum verifizierbar"
        )
        contact_part = lead.contact.email or lead.contact.website_url or "Impressum-Kontakt auf Anfrage"
        bullet_lines.append(
            f"- **{lead.site.company_name}** ({lead.site.plz} {lead.site.ort}, MaStR `{mastr_ref}`): "
            f"**{format_num_de(lead.site.total_kwp, 1)} kWp** Dach-PV ohne registrierten Speicher | "
            f"Kalkuliertes Jahrespotenzial (Negativpreis-Vermeidung + 17–21h-Arbitrage): "
            f"**{format_eur_de(lead.loss.total_annual_impact_eur)}/Jahr** | "
            f"Empfohlener Speicher: **{format_num_de(lead.loss.bess_kw, 0)} kW / {format_num_de(lead.loss.bess_kwh, 0)} kWh** | "
            f"{gf_part} ({contact_part})"
        )

    bullets_md = "\n".join(bullet_lines)

    content = f"""# B2B Kaltakquise-E-Mail (Gewerbespeicher-EPC / Projektierer)

**Betreff:** Konkrete Gewerbespeicher-Kandidaten (PLZ {plz_prefix}xxx) inkl. § 51 EEG Negativpreis-Audit

Sehr geehrter Herr [Nachname],

viele Betreiber gewerblicher PV-Dachanlagen über 100 kWp verlieren durch § 51 EEG und häufige negative Day-Ahead-Preise an der EPEX Spot mittlerweile vier- bis fünfstellige Beträge pro Jahr – und haben laut Marktstammdatenregister (MaStR) bislang keinen Batteriespeicher installiert.

Wir haben für die PLZ-Region **{plz_prefix}xxx** alle aktiven gewerblichen Dach-PV-Anlagen (> 100 kWp, ohne registrierten Stromspeicher) automatisiert gegen die realen 15-Minuten-Daten der Bundesnetzagentur (SMARD DE-LU Spotpreise & PV-Einspeisung der letzten 12 Monate) gerechnet und die Impressums-Kontaktdaten der Betreiber verifiziert.

Als unverbindliche Kostprobe drei aktuelle Kandidaten aus Ihrer Region:

{bullets_md}

Für jeden dieser Standorte liegt bereits ein fertiger, einseitiger **PDF-Verlust- und Speicher-Audit** vor, den Ihr Vertrieb direkt im Erstgespräch mit der Geschäftsführung einsetzen kann.

Haben Sie nächste Woche 15 Minuten für ein kurzes Gespräch? Ich schicke Ihnen die drei vollständigen PDF-Audits vorab gern kostenfrei zu.

Mit freundlichen Grüßen

[Ihr Name]  
[Ihre Funktion / Unternehmen]  
[Telefon] | [E-Mail]

---
*Hinweis zur Datenbasis: Marktstammdatenregister (MaStR, DL-DE-BY-2.0) und SMARD (CC BY 4.0) der Bundesnetzagentur; Unternehmensdaten ausschließlich juristische Personen (B2B) aus öffentlichen Impressen.*
"""
    output_path.write_text(content, encoding="utf-8")
    logger.info("Exported German EPC cold email to %s", output_path)
    return output_path
