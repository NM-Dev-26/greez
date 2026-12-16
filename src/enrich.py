"""Step 3: Deterministic Impressum contact enrichment via DuckDuckGo & httpx."""

from __future__ import annotations

import logging
import re
import time
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from ddgs import DDGS

from src.models import AggregatedSite, EnrichedContact

logger = logging.getLogger(__name__)

EXCLUDED_DOMAINS = {
    "northdata.de",
    "northdata.com",
    "creditreform.de",
    "gelbeseiten.de",
    "firmenwissen.de",
    "implisense.com",
    "unternehmensregister.de",
    "bundesanzeiger.de",
    "online-handelsregister.de",
    "handelsregister.de",
    "handelsregisterbekanntmachungen.de",
    "kununu.com",
    "xing.com",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "wikipedia.org",
    "dastelefonbuch.de",
    "dasoertliche.de",
    "11880.com",
    "wlw.de",
    "kompass.com",
    "yelp.de",
    "yelp.com",
    "golocal.de",
    "cylex.de",
    "branchenbuch.meinestadt.de",
    "meinestadt.de",
    "companyhouse.de",
    "opencorporates.com",
    "dnb.com",
    "zoominfo.com",
    "bloomberg.com",
    "reuters.com",
    "marktstammdatenregister.de",
    "energy-charts.info",
    "smard.de",
    "wer-zu-wem.de",
    "moneyhouse.de",
    "firmenabc.de",
    "europages.de",
    "trustpilot.com",
    "glassdoor.de",
    "stepstone.de",
    "indeed.com",
    "kleinanzeigen.de",
    "ebay.de",
    "amazon.de",
    "google.com",
    "google.de",
    "bing.com",
    "duckduckgo.com",
    "web2.cylex.de",
    "oeffnungszeitenbuch.de",
    "firmen.de",
    "dialo.de",
    "kennstduenen.de",
    "kennstdueinen.de",
    "munichx.de",
    "muenchen.de",
    "deutschebiz.de",
    "branchen-info.net",
    "webwiki.de",
    "firmenverzeichnis.de",
    "stadtbranchenbuch.com",
    "provenexpert.com",
    "list-of-companies.org",
    "kompany.de",
    "firmenkontor24.com",
}

FREEMAIL_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "gmx.de",
    "gmx.net",
    "web.de",
    "t-online.de",
    "yahoo.de",
    "yahoo.com",
    "outlook.de",
    "outlook.com",
    "hotmail.de",
    "hotmail.com",
    "icloud.com",
    "freenet.de",
    "arcor.de",
    "aol.com",
    "posteo.de",
    "mailbox.org",
}

LEGAL_STOPWORDS = {
    "gmbh",
    "co",
    "kg",
    "ag",
    "se",
    "ohg",
    "ug",
    "eg",
    "mbh",
    "haftungsbeschraenkt",
    "haftungsbeschränkt",
    "verwaltungs",
    "verwaltung",
    "beteiligungs",
    "beteiligung",
    "holding",
    "immobilien",
    "gesellschaft",
    "fuer",
    "für",
    "und",
    "der",
    "die",
    "das",
    "von",
    "am",
    "im",
    "in",
    "zu",
    "mit",
    "münchen",
    "muenchen",
    "munich",
    "deutschland",
    "germany",
    "solar",
    "energie",
    "photovoltaik",
    "strom",
}

EMAIL_RE = re.compile(
    r"\b([a-zA-Z0-9._%+\-]+)\s*(?:@|\[at\]|\(at\)|\{at\}|\[ät\]|\(ät\)|\sat\s)\s*"
    r"([a-zA-Z0-9.\-]+\.[a-zA-Z]{2,12})\b",
    re.IGNORECASE,
)

INVALID_EMAIL_EXTS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".css",
    ".js",
    ".woff",
    ".woff2",
    ".pdf",
}

PHONE_LINE_RE = re.compile(
    r"(?:Tel(?:efon|\.)?|Fon|Phone|Telefonnummer|Zentrale|Durchwahl)\s*[:.]?\s*"
    r"((?:\+|00)?\d[\d\s/\-().]{6,22}\d)",
    re.IGNORECASE,
)

PHONE_GENERIC_RE = re.compile(
    r"((?:\+49|0049|0[1-9]\d{1,4})[\s/\-().]{0,3}\d[\d\s/\-().]{4,18}\d)"
)

GF_LABEL_RE = re.compile(
    r"(?:Geschäftsführer(?:in|innen)?|Geschäftsführung|"
    r"Vertreten\s+durch(?:\s+die\s+Geschäftsführung|\s+den\s+Vorstand|\s+die\s+Geschäftsführer)?|"
    r"Vorstand(?:svorsitzender)?|Persönlich\s+haftende[r]?\s+Gesellschafter(?:in)?|"
    r"Vertretungsberechtigte[r]?\s+Geschäftsführer(?:in)?)"
    r"\s*[:\-]?\s*([^\n\r;|]{3,140})",
    re.IGNORECASE,
)

GF_STOP_PHRASES = [
    "registergericht",
    "handelsregister",
    "amtsgericht",
    "ust-id",
    "umsatzsteuer",
    "steuernummer",
    "hrb",
    "hra",
    "sitz der gesellschaft",
    "kontakt",
    "telefon",
    "tel.",
    "tel:",
    "telefax",
    "fax",
    "e-mail",
    "email",
    "internet",
    "website",
    "webseite",
    "anschrift",
    "adresse",
    "straße",
    "strasse",
    "haftung",
    "verantwortlich",
    "inhaltlich",
    "redaktionell",
    "aufsichtsrat",
    "prokura",
    "komplementär",
    "persönlich haftend",
    "datenschutz",
    "impressum",
    "urheberrecht",
    "streitschlichtung",
]

PERSON_NAME_RE = re.compile(
    r"(?:(?:Prof\.|Dr\.|Dipl\.-[A-Za-zÄÖÜäöüß.]+|Ing\.|RA|StB|WP|Mag\.)\s+)*"
    r"[A-ZÄÖÜ][a-zäöüß\-]{1,24}(?:\s+(?:von|van|de|zu|der|den|la))?"
    r"(?:\s+[A-ZÄÖÜ][a-zäöüß\-]{1,24}){1,2}"
)

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.7",
}


def _is_excluded_domain(url: str) -> bool:
    """Return True if URL belongs to a directory aggregator or social/search platform."""
    try:
        host = urlparse(url).netloc.lower()
    except ValueError:
        return True
    if not host:
        return True
    if host.startswith("www."):
        host = host[4:]
    for blocked in EXCLUDED_DOMAINS:
        if host == blocked or host.endswith("." + blocked):
            return True
    return False


def _company_significant_tokens(company_name: str) -> list[str]:
    """Extract distinctive alphanumeric tokens from a company name for domain/page verification."""
    cleaned = company_name.lower().replace("\uff06", "&")
    cleaned = cleaned.replace("ä", "a").replace("ö", "o").replace("ü", "u").replace("ß", "ss")
    raw_tokens = re.findall(r"[a-z0-9]{3,}", cleaned)
    tokens = [t for t in raw_tokens if t not in LEGAL_STOPWORDS and not t.isdigit()]
    return tokens or raw_tokens[:2]


def _page_matches_company(company_name: str, url: str, page_text: str) -> bool:
    """Verify the fetched web page plausibly belongs to the target company using word boundaries."""
    tokens = _company_significant_tokens(company_name)
    if not tokens:
        return True
    norm_text = (
        page_text.lower()
        .replace("ä", "a")
        .replace("ö", "o")
        .replace("ü", "u")
        .replace("ß", "ss")
    )
    norm_host = urlparse(url).netloc.lower()

    def _has_word(token: str, text: str) -> bool:
        return bool(re.search(rf"\b{re.escape(token)}\b", text))

    host_hits = sum(1 for t in tokens if t in norm_host)
    text_hits = sum(1 for t in tokens if _has_word(t, norm_text))

    if len(tokens) == 1:
        # Single-token names (e.g. 'gew', 'solin') require exact word match in text AND
        # either host match or the full company legal form in text
        return text_hits >= 1 and (host_hits >= 1 or company_name.lower()[:12] in page_text.lower())

    # Multi-token names (e.g. 'allianz arena stadion'): require at least 2 distinct word hits
    return text_hits >= min(2, len(tokens))


def _extract_clean_lines(html: str) -> tuple[str, list[str], list[str], list[str]]:
    """Parse HTML into visible text, lines, mailto emails, and impressum/kontakt links."""
    soup = BeautifulSoup(html, "html.parser")

    mailto_emails: list[str] = []
    legal_links: list[str] = []

    for a in soup.find_all("a", href=True):
        href = str(a.get("href") or "").strip()
        text = a.get_text(" ", strip=True).lower()
        if href.lower().startswith("mailto:"):
            raw_addr = href[7:].split("?")[0].strip()
            if "@" in raw_addr:
                mailto_emails.append(raw_addr)
        elif any(k in href.lower() or k in text for k in ("impressum", "imprint", "kontakt", "contact")):
            legal_links.append(href)

    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()

    text = soup.get_text(separator="\n")
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines), lines, mailto_emails, legal_links


def _extract_email(text: str, mailto_emails: list[str], site_host: str) -> Optional[str]:
    """Extract and rank verified email addresses, preferring corporate domain over freemail."""
    candidates: list[str] = []

    for addr in mailto_emails:
        cleaned = addr.strip(" <>.,;:\"'()[]")
        if re.match(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,12}$", cleaned):
            candidates.append(cleaned.lower())

    for match in EMAIL_RE.finditer(text):
        local_part, domain_part = match.group(1), match.group(2)
        addr = f"{local_part}@{domain_part}".lower().strip(".")
        candidates.append(addr)

    # Filter junk / image / placeholder emails
    valid: list[str] = []
    seen: set[str] = set()
    for addr in candidates:
        if addr in seen:
            continue
        seen.add(addr)
        if any(addr.endswith(ext) for ext in INVALID_EMAIL_EXTS):
            continue
        if any(bad in addr for bad in ("example.com", "muster", "domain.de", "wixpress", "sentry.io")):
            continue
        if len(addr) > 80:
            continue
        valid.append(addr)

    if not valid:
        return None

    base_host = site_host.lower().removeprefix("www.")
    base_root = ".".join(base_host.split(".")[-2:]) if "." in base_host else base_host

    def _score_email(addr: str) -> tuple[int, int]:
        domain = addr.split("@", 1)[1]
        is_corp = 1 if (domain == base_host or domain.endswith("." + base_root) or domain == base_root) else 0
        is_non_freemail = 1 if domain not in FREEMAIL_DOMAINS else 0
        is_preferred_prefix = (
            1
            if any(addr.startswith(p) for p in ("info@", "kontakt@", "office@", "zentrale@", "gf@", "mail@"))
            else 0
        )
        return (is_corp * 4 + is_non_freemail * 2 + is_preferred_prefix, -len(addr))

    valid.sort(key=_score_email, reverse=True)
    return valid[0]


def _extract_phone(lines: list[str]) -> Optional[str]:
    """Extract verified German corporate phone number (explicitly skipping Fax numbers)."""
    for idx, line in enumerate(lines):
        low = line.lower()
        if "fax" in low and "tel" not in low and "fon" not in low:
            continue
        # Remove fax portion if both Tel and Fax appear on the same line
        tel_segment = re.split(r"(?:tele)?fax", line, maxsplit=1, flags=re.IGNORECASE)[0]
        match = PHONE_LINE_RE.search(tel_segment)
        if match:
            cleaned = re.sub(r"\s+", " ", match.group(1)).strip(" -–—.,;:")
            digits = re.sub(r"\D", "", cleaned)
            if 7 <= len(digits) <= 16:
                return cleaned
        # Handle label on one line, number on next line
        if re.fullmatch(r"(?:Tel(?:efon|\.)?|Fon|Phone)\s*[:.]?", line.strip(), re.IGNORECASE):
            if idx + 1 < len(lines):
                nxt = lines[idx + 1]
                m2 = PHONE_GENERIC_RE.search(nxt)
                if m2:
                    cleaned = re.sub(r"\s+", " ", m2.group(1)).strip(" -–—.,;:")
                    digits = re.sub(r"\D", "", cleaned)
                    if 7 <= len(digits) <= 16:
                        return cleaned

    # Fallback: scan lines mentioning phone/kontakt context
    for line in lines:
        low = line.lower()
        if "fax" in low or "hrb" in low or "ust" in low or "steuer" in low or "iban" in low:
            continue
        if "+49" in line or "0049" in line:
            m = PHONE_GENERIC_RE.search(line)
            if m:
                cleaned = re.sub(r"\s+", " ", m.group(1)).strip(" -–—.,;:")
                digits = re.sub(r"\D", "", cleaned)
                if 8 <= len(digits) <= 16:
                    return cleaned
    return None


def _clean_gf_candidate(raw: str) -> Optional[str]:
    """Clean and validate a raw Geschäftsführer / Vorstand text snippet."""
    snippet = raw.strip(" :;-–—.,\t")
    # Remove German salutations that would confuse name regexes
    snippet = re.sub(r"\b(?:Herr|Frau|Herren|Damen)\b\.?\s*", "", snippet)
    low = snippet.lower()
    for stop in GF_STOP_PHRASES:
        pos = low.find(stop)
        if pos != -1:
            snippet = snippet[:pos].strip(" :;-–—.,")
            low = snippet.lower()

    if not snippet or len(snippet) < 4:
        return None

    # Reject corporate entity names instead of human directors if no person name present
    names = PERSON_NAME_RE.findall(snippet)
    # Filter out false-positive capitalized German nouns
    bad_words = {
        "GmbH",
        "Gmb",
        "Co",
        "KG",
        "AG",
        "SE",
        "UG",
        "OHG",
        "eG",
        "Herr",
        "Frau",
        "Geschäftsführer",
        "Geschäftsführung",
        "Vorstand",
        "Vertreten",
        "Registergericht",
        "Amtsgericht",
        "Handelsregister",
        "München",
        "Deutschland",
        "Bayern",
        "Straße",
        "Strasse",
        "Platz",
        "Allee",
        "Impressum",
        "Datenschutz",
        "Kontakt",
        "Telefon",
        "Telefax",
        "Persönlich",
        "Haftende",
        "Gesellschafterin",
        "Verwaltungs",
        "Gesellschaft",
        "Allgemeine",
        "Geschäftsbedingungen",
    }
    clean_names: list[str] = []
    for n in names:
        if n.endswith("-") or n.startswith("-"):
            continue
        words = [w.strip(".") for w in n.split()]
        if any(w in bad_words or w.endswith("-") for w in words):
            continue
        if n not in clean_names:
            clean_names.append(n)

    if not clean_names:
        return None
    return ", ".join(clean_names[:3])


def _extract_geschaeftsfuehrer(lines: list[str]) -> Optional[str]:
    """Extract Geschäftsführer / Vorstand names deterministically from Impressum lines."""
    for idx, line in enumerate(lines):
        match = GF_LABEL_RE.search(line)
        if match:
            candidate = _clean_gf_candidate(match.group(1))
            if candidate:
                return candidate
        # Handle label-only line followed by name on the next 1-2 lines
        if re.search(
            r"^(?:Geschäftsführer(?:in|innen)?|Geschäftsführung|Vertreten\s+durch|"
            r"Vertretungsberechtigte[r]?\s+Geschäftsführer(?:in)?|Vorstand)\s*:?$",
            line.strip(),
            re.IGNORECASE,
        ):
            for offset in (1, 2):
                if idx + offset < len(lines):
                    candidate = _clean_gf_candidate(lines[idx + offset])
                    if candidate:
                        return candidate
    return None


def _search_candidate_urls(company_name: str, ort: str) -> list[str]:
    """Query DuckDuckGo for the official corporate Impressum / website URLs."""
    # Strip verbose legal suffix for a clean fallback query
    short_name = re.sub(
        r"\b(GmbH\s*&\s*Co\.\s*KG|GmbH|AG|SE|KG|OHG|UG|eG|mbH)\b",
        "",
        company_name,
        flags=re.IGNORECASE,
    ).strip(" ,.-")
    queries = [
        f'"{company_name}" "{ort}" Impressum',
        f"{short_name} {ort} Impressum" if short_name else f"{company_name} {ort} Impressum",
        f"{short_name} Impressum" if short_name else f"{company_name} Impressum",
    ]
    # Deduplicate while preserving order
    queries = list(dict.fromkeys(queries))
    urls: list[str] = []
    seen_urls: set[str] = set()

    for query in queries:
        try:
            with DDGS() as ddgs:
                results = ddgs.text(query, region="de-de", max_results=8) or []
        except Exception as exc:
            logger.warning("DuckDuckGo search error for %r: %s", query, exc)
            time.sleep(1.5)
            continue

        for item in results:
            href = (item.get("href") or item.get("url") or "").strip()
            if not href or not href.startswith("http"):
                continue
            if _is_excluded_domain(href):
                continue
            if href not in seen_urls:
                seen_urls.add(href)
                urls.append(href)

        if len(urls) >= 3:
            break
        time.sleep(0.8)

    # Prioritize URLs that already contain 'impressum' or 'imprint'
    urls.sort(key=lambda u: (0 if ("impressum" in u.lower() or "imprint" in u.lower()) else 1))
    return urls[:5]


def _fetch_html(client: httpx.Client, url: str) -> Optional[tuple[str, str]]:
    """Fetch HTML page with 8s timeout; return (final_url, html) or None."""
    try:
        resp = client.get(url, timeout=8.0)
        if resp.status_code >= 400:
            return None
        final_url = str(resp.url)
        if "/404" in final_url.lower() or "not-found" in final_url.lower():
            return None
        ctype = (resp.headers.get("content-type") or "").lower()
        if "text/html" not in ctype and "application/xhtml" not in ctype:
            return None
        return final_url, resp.text
    except httpx.HTTPError:
        return None


def enrich_site_contact(site: AggregatedSite, client: httpx.Client) -> EnrichedContact:
    """Discover official corporate website and scrape verified Impressum contact fields."""
    candidate_urls = _search_candidate_urls(site.company_name, site.ort)
    if not candidate_urls:
        logger.info("[Enrich] No non-aggregator domains found for %s (%s)", site.company_name, site.ort)
        return EnrichedContact()

    checked_hosts: set[str] = set()

    for cand_url in candidate_urls:
        parsed = urlparse(cand_url)
        host = parsed.netloc.lower()
        base_url = f"{parsed.scheme}://{parsed.netloc}"
        if host in checked_hosts:
            continue
        checked_hosts.add(host)

        # Build prioritized page list for this domain: direct candidate, /impressum, /kontakt
        pages_to_try = [cand_url]
        for suffix in ("/impressum", "/impressum/", "/impressum.html", "/kontakt", "/kontakt/"):
            u = urljoin(base_url, suffix)
            if u not in pages_to_try:
                pages_to_try.append(u)

        verified_domain = False
        best_impressum_url: Optional[str] = None
        gf: Optional[str] = None
        email: Optional[str] = None
        phone: Optional[str] = None
        discovered_links: list[str] = []

        idx = 0
        while idx < len(pages_to_try) and idx < 6:
            target_url = pages_to_try[idx]
            idx += 1
            fetched = _fetch_html(client, target_url)
            if not fetched:
                continue
            final_url, html = fetched
            text, lines, mailto_emails, legal_links = _extract_clean_lines(html)

            if not _page_matches_company(site.company_name, final_url, text):
                continue

            verified_domain = True

            # Queue any same-domain Impressum/Kontakt links discovered on the page
            for link in legal_links:
                abs_link = urljoin(final_url, link)
                if urlparse(abs_link).netloc.lower() == host and abs_link not in pages_to_try:
                    if abs_link not in discovered_links:
                        discovered_links.append(abs_link)
                        if "impressum" in abs_link.lower() or "imprint" in abs_link.lower():
                            pages_to_try.insert(idx, abs_link)
                        else:
                            pages_to_try.append(abs_link)

            is_impressum_page = any(
                k in final_url.lower() for k in ("impressum", "imprint", "rechtlich")
            ) or ("impressum" in text.lower()[:1500])

            if is_impressum_page and best_impressum_url is None:
                best_impressum_url = final_url

            if gf is None:
                gf = _extract_geschaeftsfuehrer(lines)
            if email is None:
                email = _extract_email(text, mailto_emails, host)
            if phone is None:
                phone = _extract_phone(lines)

            if gf and email and phone and best_impressum_url:
                break

        if verified_domain:
            contact = EnrichedContact(
                website_url=base_url,
                impressum_url=best_impressum_url or cand_url,
                geschaeftsfuehrer=gf,
                email=email,
                phone=phone,
            )
            logger.info(
                "[Enrich] Verified %s -> domain=%s | GF=%s | email=%s | phone=%s",
                site.company_name,
                contact.website_url,
                contact.geschaeftsfuehrer,
                contact.email,
                contact.phone,
            )
            return contact

    logger.info("[Enrich] Could not verify Impressum for %s (%s)", site.company_name, site.ort)
    return EnrichedContact()


def enrich_top_leads(sites: list[AggregatedSite], top_n: int) -> dict[str, EnrichedContact]:
    """Enrich top N sites sequentially with polite pacing."""
    results: dict[str, EnrichedContact] = {}
    targets = sites[:top_n]
    logger.info("Starting Impressum contact enrichment for top %d sites", len(targets))

    with httpx.Client(headers=HTTP_HEADERS, follow_redirects=True) as client:
        for i, site in enumerate(targets, start=1):
            logger.info("Enriching %d/%d: %s (%s %s)", i, len(targets), site.company_name, site.plz, site.ort)
            results[site.site_key] = enrich_site_contact(site, client)
            time.sleep(0.5)

    return results
