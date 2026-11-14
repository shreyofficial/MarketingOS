#!/usr/bin/env python3
"""
segmenter.py -- Lead segmentation for newsletter pool.

Takes a full lead dataset (qualified + rejected + fallback) and segments
into tiers based on qualification signals:

  tier_1_qualified:     passed ICP fully
  tier_2_geo_only:      right country, wrong/unknown seniority
  tier_3_seniority_only: right seniority, wrong/unknown country
  tier_4_company_only:  has company name but nothing else confirmed
  excluded:             both geo and seniority known-bad AND no company name

Outputs one CSV per tier plus a summary.

Usage:
    python3 segmenter.py all_leads.csv --output-dir ./segments/
    python3 segmenter.py all_leads.csv --output-dir ./segments/ --geo-col country_code --seniority-col seniority_level

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter
from typing import Optional, Sequence


# ────────────────────────────────────────────────────────────────
# ICP qualification constants
# ────────────────────────────────────────────────────────────────

# Tier-1 countries (US, Canada, UK, major EU, UAE)
QUALIFIED_COUNTRIES: set[str] = {
    "US", "CA", "GB", "UK", "DE", "FR", "NL", "SE", "NO", "DK", "FI",
    "IE", "CH", "AT", "BE", "LU", "IT", "ES", "PT", "AE", "AU", "NZ",
    "SG", "IL",
}

# Qualified seniority keywords (Manager+)
QUALIFIED_SENIORITY: set[str] = {
    "ceo", "cto", "coo", "cfo", "cmo", "cro", "cio", "cso",
    "chief", "founder", "co-founder", "cofounder", "owner",
    "president", "partner",
    "vp", "vice president", "vice-president",
    "svp", "evp", "avp",
    "director", "head", "lead",
    "manager", "gm", "general manager",
}


# ────────────────────────────────────────────────────────────────
# Column detection
# ────────────────────────────────────────────────────────────────

def _detect_column(headers: list[str], candidates: list[str]) -> Optional[str]:
    """Find the first header matching any candidate (case-insensitive, normalized)."""
    norm_map = {h.lower().strip().replace("_", "").replace(" ", "").replace("-", ""): h for h in headers}
    for c in candidates:
        key = c.lower().replace("_", "").replace(" ", "").replace("-", "")
        if key in norm_map:
            return norm_map[key]
    return None


# ────────────────────────────────────────────────────────────────
# Seniority detection from headline/title
# ────────────────────────────────────────────────────────────────

def _extract_seniority_match(headline: str) -> bool:
    """Check if a headline/title contains a qualified seniority keyword."""
    if not headline:
        return False
    headline_lower = headline.lower()
    for kw in QUALIFIED_SENIORITY:
        # Check for the keyword as a word boundary match
        # Simple approach: check if keyword appears surrounded by non-alpha chars
        idx = headline_lower.find(kw)
        while idx >= 0:
            # Check left boundary
            left_ok = (idx == 0) or not headline_lower[idx - 1].isalpha()
            # Check right boundary
            end_idx = idx + len(kw)
            right_ok = (end_idx >= len(headline_lower)) or not headline_lower[end_idx].isalpha()
            if left_ok and right_ok:
                return True
            idx = headline_lower.find(kw, idx + 1)
    return False


def _extract_country_match(location: str, country_code: str) -> bool:
    """Check if a lead's location or country code matches qualified geo."""
    if country_code:
        code_upper = country_code.strip().upper()
        if code_upper in QUALIFIED_COUNTRIES:
            return True

    if location:
        loc_upper = location.strip().upper()
        # Check for country codes in location string
        for cc in QUALIFIED_COUNTRIES:
            if cc in loc_upper.split(",")[-1].strip().split():
                return True
        # Check common country name patterns
        country_names = {
            "UNITED STATES": True, "USA": True, "U.S.": True,
            "CANADA": True, "UNITED KINGDOM": True,
            "GERMANY": True, "FRANCE": True, "NETHERLANDS": True,
            "AUSTRALIA": True, "SINGAPORE": True,
            "UNITED ARAB EMIRATES": True, "UAE": True,
            "SWITZERLAND": True, "IRELAND": True,
            "SWEDEN": True, "NORWAY": True, "DENMARK": True,
            "FINLAND": True, "BELGIUM": True, "AUSTRIA": True,
            "NEW ZEALAND": True, "ISRAEL": True,
            "ITALY": True, "SPAIN": True, "PORTUGAL": True,
        }
        for name in country_names:
            if name in loc_upper:
                return True

    return False


# ────────────────────────────────────────────────────────────────
# Segmentation engine
# ────────────────────────────────────────────────────────────────

TIER_ORDER = [
    "tier_1_qualified",
    "tier_2_geo_only",
    "tier_3_seniority_only",
    "tier_4_company_only",
    "excluded",
]


def segment_lead(
    row: dict,
    geo_col: Optional[str],
    country_col: Optional[str],
    seniority_col: Optional[str],
    headline_col: Optional[str],
    company_col: Optional[str],
) -> str:
    """
    Assign a single lead to a tier.

    Logic:
      1. Determine geo_match (right country)
      2. Determine seniority_match (right title/seniority)
      3. Determine has_company (has a company name)
      4. Apply tier rules
    """
    # Geo signal
    location = (row.get(geo_col) or "").strip() if geo_col else ""
    country_code = (row.get(country_col) or "").strip() if country_col else ""
    geo_match = _extract_country_match(location, country_code)
    geo_known_bad = bool(location or country_code) and not geo_match

    # Seniority signal
    seniority_val = (row.get(seniority_col) or "").strip() if seniority_col else ""
    headline_val = (row.get(headline_col) or "").strip() if headline_col else ""

    seniority_match = False
    if seniority_val:
        seniority_match = _extract_seniority_match(seniority_val)
    if not seniority_match and headline_val:
        seniority_match = _extract_seniority_match(headline_val)

    seniority_known_bad = bool(seniority_val or headline_val) and not seniority_match

    # Company signal
    company = (row.get(company_col) or "").strip() if company_col else ""
    has_company = bool(company)

    # Apply tier rules
    if geo_match and seniority_match:
        return "tier_1_qualified"

    if geo_match and not seniority_match:
        return "tier_2_geo_only"

    if seniority_match and not geo_match:
        return "tier_3_seniority_only"

    if has_company and not (geo_known_bad and seniority_known_bad):
        return "tier_4_company_only"

    if geo_known_bad and seniority_known_bad and not has_company:
        return "excluded"

    # Fallback: if we have a company, keep them
    if has_company:
        return "tier_4_company_only"

    return "excluded"


def run_segmentation(
    input_path: str,
    output_dir: str,
    geo_col: Optional[str] = None,
    country_col: Optional[str] = None,
    seniority_col: Optional[str] = None,
    headline_col: Optional[str] = None,
    company_col: Optional[str] = None,
) -> dict[str, int]:
    """
    Segment all leads from a CSV and write per-tier output files.

    Returns a dict of tier -> count.
    """
    os.makedirs(output_dir, exist_ok=True)

    with open(input_path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = list(reader.fieldnames or [])

        # Auto-detect columns if not specified
        if geo_col is None:
            geo_col = _detect_column(headers, [
                "location", "geo", "city", "region", "address",
            ])
        if country_col is None:
            country_col = _detect_column(headers, [
                "country_code", "countrycode", "country", "geo_country",
            ])
        if seniority_col is None:
            seniority_col = _detect_column(headers, [
                "seniority", "seniority_level", "senioritylevel", "level",
            ])
        if headline_col is None:
            headline_col = _detect_column(headers, [
                "headline", "author_headline", "authorheadline", "title",
                "job_title", "jobtitle", "bio", "position",
            ])
        if company_col is None:
            company_col = _detect_column(headers, [
                "company", "company_name", "companyname", "organization", "org",
            ])

        # Buckets
        buckets: dict[str, list[dict]] = {tier: [] for tier in TIER_ORDER}

        for row in reader:
            # Skip empty rows
            if not any(v.strip() for v in row.values() if v):
                continue

            tier = segment_lead(
                row=row,
                geo_col=geo_col,
                country_col=country_col,
                seniority_col=seniority_col,
                headline_col=headline_col,
                company_col=company_col,
            )
            row["_segment_tier"] = tier
            buckets[tier].append(row)

    # Write per-tier CSV files
    out_fields = headers + ["_segment_tier"]
    tier_counts: dict[str, int] = {}

    for tier in TIER_ORDER:
        rows = buckets[tier]
        tier_counts[tier] = len(rows)
        out_path = os.path.join(output_dir, f"{tier}.csv")

        with open(out_path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=out_fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in out_fields})

    # Write summary
    total = sum(tier_counts.values())
    summary_path = os.path.join(output_dir, "summary.txt")
    with open(summary_path, "w", encoding="utf-8") as fh:
        fh.write("Lead Segmentation Summary\n")
        fh.write("=" * 40 + "\n")
        fh.write(f"Total leads: {total}\n\n")
        for tier in TIER_ORDER:
            count = tier_counts[tier]
            pct = (count / total * 100) if total > 0 else 0
            fh.write(f"  {tier:<25} {count:>5}  ({pct:>5.1f}%)\n")
        fh.write(f"\nOutput directory: {output_dir}\n")

    return tier_counts


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Segment leads into tiers based on ICP qualification signals."
    )
    parser.add_argument("input", help="Input CSV with all leads")
    parser.add_argument("--output-dir", default="./segments/", help="Output directory for tier CSVs")
    parser.add_argument("--geo-col", default=None, help="Column for location/geo data")
    parser.add_argument("--country-col", default=None, help="Column for country code")
    parser.add_argument("--seniority-col", default=None, help="Column for seniority level")
    parser.add_argument("--headline-col", default=None, help="Column for headline/title")
    parser.add_argument("--company-col", default=None, help="Column for company name")
    args = parser.parse_args(argv)

    tier_counts = run_segmentation(
        input_path=args.input,
        output_dir=args.output_dir,
        geo_col=args.geo_col,
        country_col=args.country_col,
        seniority_col=args.seniority_col,
        headline_col=args.headline_col,
        company_col=args.company_col,
    )

    total = sum(tier_counts.values())
    print(f"Segmented {total} leads into {args.output_dir}")
    print()
    print(f"  {'Tier':<25} {'Count':>6} {'Pct':>7}")
    print(f"  {'-'*25} {'-'*6} {'-'*7}")
    for tier in TIER_ORDER:
        count = tier_counts.get(tier, 0)
        pct = (count / total * 100) if total > 0 else 0
        print(f"  {tier:<25} {count:>6} {pct:>6.1f}%")


if __name__ == "__main__":
    main()
