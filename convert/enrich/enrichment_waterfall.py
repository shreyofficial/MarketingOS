#!/usr/bin/env python3
"""
Enrichment waterfall — free data extraction before paid API calls.

Pipeline:
  Step 1 (FREE): Parse headlines for job_title and company_name.
  Step 2 (FREE): Cross-reference against known-leads CSV for emails.
  Step 3 (PAID, optional): Call enrichment provider for remaining gaps.

Usage:
    python3 enrichment_waterfall.py normalized.csv \\
        --known-leads crm_export.csv \\
        --provider dummy \\
        --output enriched.csv

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import abc
import argparse
import csv
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Import the headline parser from the same package
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
from headline_parser import parse_headline, clean_name  # noqa: E402

# ────────────────────────────────────────────────────────────────
# CSV I/O
# ────────────────────────────────────────────────────────────────

def _read_csv(path: str) -> Tuple[List[str], List[Dict[str, str]]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    return fieldnames, rows


def _write_csv(path: str, fieldnames: List[str], rows: List[Dict[str, str]]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


# ────────────────────────────────────────────────────────────────
# Field resolution (handle varied column names)
# ────────────────────────────────────────────────────────────────

_FIELD_ALIASES: Dict[str, Sequence[str]] = {
    "linkedin_url": (
        "linkedin_url", "linkedinurl", "linkedin url", "profile_url",
        "profileurl", "profile url", "linkedin",
    ),
    "email": (
        "email", "email_address", "emailaddress", "e-mail", "work_email",
    ),
    "headline": (
        "headline", "linkedin_headline", "title_headline", "tagline",
    ),
    "first_name": ("first_name", "firstname", "first name", "fname"),
    "last_name": ("last_name", "lastname", "last name", "lname", "surname"),
    "name": ("name", "full_name", "fullname", "full name"),
    "company": (
        "company", "company_name", "companyname", "company name",
        "organization", "organisation",
    ),
    "job_title": (
        "job_title", "jobtitle", "title", "position", "role",
    ),
}


def _resolve(row: Dict[str, str], canonical: str) -> str:
    aliases = _FIELD_ALIASES.get(canonical, (canonical,))
    lower_row = {k.strip().lower(): v for k, v in row.items()}
    for alias in aliases:
        if alias in lower_row:
            return lower_row[alias].strip()
    return ""


def _full_name(row: Dict[str, str]) -> str:
    first = _resolve(row, "first_name")
    last = _resolve(row, "last_name")
    if first or last:
        return f"{first} {last}".strip()
    return _resolve(row, "name")


def _normalize_linkedin(url: str) -> str:
    if not url:
        return ""
    url = url.strip().lower()
    url = re.sub(r"[?#].*$", "", url)
    url = url.rstrip("/")
    url = re.sub(r"^http://", "https://", url)
    url = re.sub(r"linkedin\.com/pub/", "linkedin.com/in/", url)
    return url


# ────────────────────────────────────────────────────────────────
# Enrichment providers
# ────────────────────────────────────────────────────────────────

class EnrichmentProvider(abc.ABC):
    """Abstract interface for paid enrichment providers."""

    @abc.abstractmethod
    def enrich(self, linkedin_url: str) -> Dict[str, str]:
        """
        Enrich a lead by LinkedIn URL.

        Returns a dict with any of: email, job_title, company, phone, etc.
        Empty dict if nothing found.
        """
        ...


class DummyProvider(EnrichmentProvider):
    """Returns empty results. Use for testing without API keys."""

    def enrich(self, linkedin_url: str) -> Dict[str, str]:
        return {}


class FileProvider(EnrichmentProvider):
    """
    Loads enrichment data from a JSON file for offline testing.

    JSON format: { "linkedin_url": { "email": "...", "company": "..." }, ... }
    """

    def __init__(self, json_path: str) -> None:
        with open(json_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        # Normalize keys
        self._data: Dict[str, Dict[str, str]] = {
            _normalize_linkedin(k): v for k, v in raw.items()
        }

    def enrich(self, linkedin_url: str) -> Dict[str, str]:
        key = _normalize_linkedin(linkedin_url)
        return dict(self._data.get(key, {}))


# ────────────────────────────────────────────────────────────────
# Known-leads index (for cross-reference)
# ────────────────────────────────────────────────────────────────

class KnownLeadsIndex:
    """
    Index of known leads (CRM exports, form submissions, etc.)
    keyed by linkedin_url and name+company.
    """

    def __init__(self) -> None:
        self._by_linkedin: Dict[str, Dict[str, str]] = {}
        self._by_name_company: Dict[str, Dict[str, str]] = {}

    @classmethod
    def from_csv(cls, path: str) -> "KnownLeadsIndex":
        idx = cls()
        _, rows = _read_csv(path)
        for row in rows:
            li_url = _normalize_linkedin(_resolve(row, "linkedin_url"))
            if li_url:
                idx._by_linkedin[li_url] = row

            name = _full_name(row).strip().lower()
            company = _resolve(row, "company").strip().lower()
            if name and company:
                key = f"{name}||{company}"
                idx._by_name_company[key] = row
        return idx

    def lookup(self, linkedin_url: str, name: str, company: str) -> Optional[Dict[str, str]]:
        li_key = _normalize_linkedin(linkedin_url)
        if li_key and li_key in self._by_linkedin:
            return self._by_linkedin[li_key]
        name_lower = (name or "").strip().lower()
        company_lower = (company or "").strip().lower()
        if name_lower and company_lower:
            key = f"{name_lower}||{company_lower}"
            if key in self._by_name_company:
                return self._by_name_company[key]
        return None


# ────────────────────────────────────────────────────────────────
# Waterfall engine
# ────────────────────────────────────────────────────────────────

class WaterfallStats:
    """Tracks enrichment statistics."""

    def __init__(self) -> None:
        self.total: int = 0
        self.headline_enriched: int = 0
        self.known_leads_enriched: int = 0
        self.provider_enriched: int = 0
        self.provider_calls: int = 0
        self.still_missing: int = 0

    @property
    def free_count(self) -> int:
        return self.headline_enriched + self.known_leads_enriched

    @property
    def free_pct(self) -> float:
        if self.total == 0:
            return 0.0
        return (self.free_count / self.total) * 100

    @property
    def paid_pct(self) -> float:
        if self.total == 0:
            return 0.0
        return (self.provider_enriched / self.total) * 100

    def summary(self) -> str:
        lines = [
            "=== Enrichment Waterfall Stats ===",
            f"  Total leads:               {self.total}",
            f"  Step 1 (headline parse):   {self.headline_enriched} enriched",
            f"  Step 2 (known leads):      {self.known_leads_enriched} enriched",
            f"  Step 3 (paid provider):    {self.provider_enriched} enriched ({self.provider_calls} API calls)",
            f"  Still missing data:        {self.still_missing}",
            f"  Free vs Paid:              {self.free_pct:.1f}% free / {self.paid_pct:.1f}% paid",
        ]
        return "\n".join(lines)


def _is_blank(val: Optional[str]) -> bool:
    return not val or not val.strip()


def run_waterfall(
    input_path: str,
    output_path: str = "enriched.csv",
    known_leads_path: Optional[str] = None,
    provider: Optional[EnrichmentProvider] = None,
) -> WaterfallStats:
    """
    Run the enrichment waterfall on a CSV of leads.

    Returns WaterfallStats with counts at each step.
    """
    stats = WaterfallStats()
    fieldnames, rows = _read_csv(input_path)
    stats.total = len(rows)

    # Ensure output columns exist
    enrichment_cols = ["job_title", "company", "email", "enrichment_source"]
    for col in enrichment_cols:
        if col not in fieldnames:
            fieldnames.append(col)

    # Build known-leads index
    known_index: Optional[KnownLeadsIndex] = None
    if known_leads_path and os.path.exists(known_leads_path):
        known_index = KnownLeadsIndex.from_csv(known_leads_path)

    for row in rows:
        enriched_something = False
        source_parts: List[str] = []

        # ── Step 1: Headline parsing (FREE) ──
        headline = _resolve(row, "headline")
        if headline:
            parsed = parse_headline(headline)
            if _is_blank(row.get("job_title")) and parsed.get("job_title"):
                row["job_title"] = parsed["job_title"]
                enriched_something = True
                source_parts.append("headline")
            if _is_blank(row.get("company")) and parsed.get("company"):
                row["company"] = parsed["company"]
                enriched_something = True
                if "headline" not in source_parts:
                    source_parts.append("headline")

        # Also clean the name if present
        name = _full_name(row)
        if name:
            cleaned = clean_name(name)
            if cleaned != name:
                # Update the name fields
                if "name" in row:
                    row["name"] = cleaned
                elif "full_name" in row:
                    row["full_name"] = cleaned

        if enriched_something:
            stats.headline_enriched += 1

        # ── Step 2: Known-leads cross-reference (FREE) ──
        if known_index is not None:
            li_url = _resolve(row, "linkedin_url")
            lead_name = _full_name(row)
            lead_company = row.get("company", "") or _resolve(row, "company")
            match = known_index.lookup(li_url, lead_name, lead_company)
            if match:
                step2_enriched = False
                # Fill in email if missing
                if _is_blank(row.get("email")):
                    matched_email = _resolve(match, "email")
                    if matched_email:
                        row["email"] = matched_email
                        step2_enriched = True
                # Fill in company if still missing
                if _is_blank(row.get("company")):
                    matched_company = _resolve(match, "company")
                    if matched_company:
                        row["company"] = matched_company
                        step2_enriched = True
                # Fill in job_title if still missing
                if _is_blank(row.get("job_title")):
                    matched_title = _resolve(match, "job_title")
                    if matched_title:
                        row["job_title"] = matched_title
                        step2_enriched = True
                if step2_enriched:
                    stats.known_leads_enriched += 1
                    source_parts.append("known_leads")

        # ── Step 3: Paid provider (optional) ──
        if provider is not None:
            # Only call if key data is still missing
            missing_email = _is_blank(row.get("email"))
            missing_company = _is_blank(row.get("company"))
            missing_title = _is_blank(row.get("job_title"))

            if missing_email or missing_company or missing_title:
                li_url = _resolve(row, "linkedin_url")
                if li_url:
                    stats.provider_calls += 1
                    result = provider.enrich(li_url)
                    step3_enriched = False
                    if missing_email and result.get("email"):
                        row["email"] = result["email"]
                        step3_enriched = True
                    if missing_company and result.get("company"):
                        row["company"] = result["company"]
                        step3_enriched = True
                    if missing_title and result.get("job_title"):
                        row["job_title"] = result["job_title"]
                        step3_enriched = True
                    if step3_enriched:
                        stats.provider_enriched += 1
                        source_parts.append("provider")

        # Record enrichment sources
        row["enrichment_source"] = ",".join(source_parts) if source_parts else "none"

        # Check if still missing key data
        if _is_blank(row.get("email")) and _is_blank(row.get("company")):
            stats.still_missing += 1

    _write_csv(output_path, fieldnames, rows)
    return stats


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def _make_provider(name: str, provider_arg: Optional[str] = None) -> EnrichmentProvider:
    """Instantiate a provider by name."""
    name_lower = name.strip().lower()
    if name_lower == "dummy":
        return DummyProvider()
    if name_lower == "file":
        if not provider_arg:
            raise ValueError("FileProvider requires --provider-arg <path-to-json>")
        return FileProvider(provider_arg)
    raise ValueError(f"Unknown provider: {name}. Available: dummy, file")


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Enrichment waterfall — free data extraction before paid API calls."
    )
    parser.add_argument(
        "input_csv",
        help="Input CSV of leads to enrich.",
    )
    parser.add_argument(
        "--known-leads",
        default=None,
        help="Path to known-leads CSV (CRM export, form submissions).",
    )
    parser.add_argument(
        "--provider",
        default=None,
        help="Enrichment provider name: dummy, file (default: none).",
    )
    parser.add_argument(
        "--provider-arg",
        default=None,
        help="Extra argument for provider (e.g. JSON path for FileProvider).",
    )
    parser.add_argument(
        "--output",
        default="enriched.csv",
        help="Output path (default: enriched.csv).",
    )
    args = parser.parse_args(argv)

    provider: Optional[EnrichmentProvider] = None
    if args.provider:
        provider = _make_provider(args.provider, args.provider_arg)

    stats = run_waterfall(
        input_path=args.input_csv,
        output_path=args.output,
        known_leads_path=args.known_leads,
        provider=provider,
    )
    print(stats.summary())


if __name__ == "__main__":
    main()
