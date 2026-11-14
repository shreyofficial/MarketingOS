#!/usr/bin/env python3
"""
Multi-level lead deduplicator.

Takes one or more CSV files, deduplicates at three levels:
  1. Within-file  — remove dupes inside each input CSV
  2. Cross-file   — remove dupes across multiple CSVs (keep first occurrence)
  3. Against history — compare against a "seen" CSV of previously processed leads

Outputs deduped.csv (unique leads) and duplicates.csv (removed leads with source info).

Usage:
    python3 deduplicator.py leads1.csv leads2.csv \\
        --history seen.csv --key linkedin_url --output deduped.csv

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import re
import sys
from collections import OrderedDict
from typing import Dict, List, Optional, Sequence, Tuple

# ────────────────────────────────────────────────────────────────
# Normalization helpers
# ────────────────────────────────────────────────────────────────

def normalize_linkedin_url(url: str) -> str:
    """Lowercase, strip query params, ensure /in/ format, strip trailing slash."""
    if not url:
        return ""
    url = url.strip().lower()
    # Remove query string and fragment
    url = re.sub(r"[?#].*$", "", url)
    # Remove trailing slash(es)
    url = url.rstrip("/")
    # Normalise http → https
    url = re.sub(r"^http://", "https://", url)
    # Ensure path starts with /in/ (handle /pub/ alias)
    url = re.sub(r"linkedin\.com/pub/", "linkedin.com/in/", url)
    return url


def normalize_email(email: str) -> str:
    """Lowercase, strip gmail dots, strip +tags."""
    if not email:
        return ""
    email = email.strip().lower()
    local, _, domain = email.partition("@")
    if not domain:
        return email
    # Strip +tag
    local = local.split("+")[0]
    # Strip dots for gmail/googlemail
    if domain in ("gmail.com", "googlemail.com"):
        local = local.replace(".", "")
    return f"{local}@{domain}"


def normalize_name_company(name: str, company: str) -> str:
    """Create a composite key from name + company."""
    name = re.sub(r"\s+", " ", (name or "").strip().lower())
    company = re.sub(r"\s+", " ", (company or "").strip().lower())
    if name and company:
        return f"{name}||{company}"
    return ""


# ────────────────────────────────────────────────────────────────
# Key extraction
# ────────────────────────────────────────────────────────────────

# Column name aliases for common CSV exports
_FIELD_ALIASES: Dict[str, Sequence[str]] = {
    "linkedin_url": (
        "linkedin_url", "linkedinurl", "linkedin url", "profile_url",
        "profileurl", "profile url", "linkedin", "url",
    ),
    "email": (
        "email", "email_address", "emailaddress", "e-mail", "work_email",
        "personal_email",
    ),
    "first_name": (
        "first_name", "firstname", "first name", "fname",
    ),
    "last_name": (
        "last_name", "lastname", "last name", "lname", "surname",
    ),
    "name": (
        "name", "full_name", "fullname", "full name",
    ),
    "company": (
        "company", "company_name", "companyname", "company name",
        "organization", "organisation",
    ),
}


def _resolve_field(row: Dict[str, str], canonical: str) -> str:
    """Look up a canonical field by trying its aliases against the row keys."""
    aliases = _FIELD_ALIASES.get(canonical, (canonical,))
    lower_row = {k.strip().lower(): v for k, v in row.items()}
    for alias in aliases:
        if alias in lower_row:
            return lower_row[alias]
    return ""


def _full_name(row: Dict[str, str]) -> str:
    """Combine first + last if separate, else fall back to 'name'."""
    first = _resolve_field(row, "first_name")
    last = _resolve_field(row, "last_name")
    if first or last:
        return f"{first} {last}".strip()
    return _resolve_field(row, "name")


def extract_key(row: Dict[str, str], key_field: str) -> str:
    """
    Extract the dedup key from a row.

    Cascade:
      1. Try the primary key_field.
      2. Fallback to email.
      3. Fallback to name+company composite.
    Returns empty string if nothing usable is found.
    """
    if key_field == "linkedin_url":
        val = normalize_linkedin_url(_resolve_field(row, "linkedin_url"))
        if val:
            return val
        # fallback → email
        val = normalize_email(_resolve_field(row, "email"))
        if val:
            return val
        # fallback → name+company
        return normalize_name_company(_full_name(row), _resolve_field(row, "company"))

    if key_field == "email":
        val = normalize_email(_resolve_field(row, "email"))
        if val:
            return val
        return normalize_name_company(_full_name(row), _resolve_field(row, "company"))

    # Arbitrary key field
    val = (row.get(key_field) or "").strip().lower()
    return val


# ────────────────────────────────────────────────────────────────
# CSV I/O
# ────────────────────────────────────────────────────────────────

def read_csv(path: str) -> Tuple[List[str], List[Dict[str, str]]]:
    """Read a CSV and return (fieldnames, rows)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    return fieldnames, rows


def write_csv(path: str, fieldnames: List[str], rows: List[Dict[str, str]]) -> None:
    """Write rows to a CSV file."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


# ────────────────────────────────────────────────────────────────
# Deduplication engine
# ────────────────────────────────────────────────────────────────

class DedupStats:
    """Tracks deduplication statistics."""

    def __init__(self) -> None:
        self.total_input: int = 0
        self.within_file_dupes: int = 0
        self.cross_file_dupes: int = 0
        self.history_dupes: int = 0
        self.unique: int = 0

    def summary(self) -> str:
        lines = [
            "=== Dedup Stats ===",
            f"  Total input rows:         {self.total_input}",
            f"  Within-file duplicates:    {self.within_file_dupes}",
            f"  Cross-file duplicates:     {self.cross_file_dupes}",
            f"  History duplicates:        {self.history_dupes}",
            f"  Unique output rows:        {self.unique}",
        ]
        return "\n".join(lines)


def deduplicate(
    csv_paths: Sequence[str],
    key_field: str = "linkedin_url",
    history_path: Optional[str] = None,
    output_path: str = "deduped.csv",
    duplicates_path: Optional[str] = None,
) -> DedupStats:
    """
    Run the three-level deduplication pipeline.

    Returns a DedupStats object with counts at each level.
    """
    stats = DedupStats()

    if duplicates_path is None:
        base, ext = os.path.splitext(output_path)
        duplicates_path = f"{base}_duplicates{ext}"

    # Collect all fieldnames for a unified schema
    all_fieldnames: List[str] = []
    file_data: List[Tuple[str, List[str], List[Dict[str, str]]]] = []
    for path in csv_paths:
        fieldnames, rows = read_csv(path)
        file_data.append((path, fieldnames, rows))
        for fn in fieldnames:
            if fn not in all_fieldnames:
                all_fieldnames.append(fn)
        stats.total_input += len(rows)

    # Add metadata columns
    meta_cols = ["_dedup_source_file", "_dedup_removed_level"]
    for mc in meta_cols:
        if mc not in all_fieldnames:
            all_fieldnames.append(mc)

    duplicates: List[Dict[str, str]] = []

    # ── Level 1: Within-file dedup ──
    within_deduped: List[Tuple[str, List[Dict[str, str]]]] = []
    for path, _fields, rows in file_data:
        seen_keys: OrderedDict[str, None] = OrderedDict()
        kept: List[Dict[str, str]] = []
        for row in rows:
            key = extract_key(row, key_field)
            if not key:
                # No usable key — keep the row
                kept.append(row)
                continue
            if key in seen_keys:
                stats.within_file_dupes += 1
                dup = dict(row)
                dup["_dedup_source_file"] = os.path.basename(path)
                dup["_dedup_removed_level"] = "within_file"
                duplicates.append(dup)
            else:
                seen_keys[key] = None
                kept.append(row)
        within_deduped.append((path, kept))

    # ── Level 2: Cross-file dedup ──
    global_seen: OrderedDict[str, None] = OrderedDict()
    cross_deduped: List[Dict[str, str]] = []
    for path, rows in within_deduped:
        for row in rows:
            key = extract_key(row, key_field)
            if not key:
                cross_deduped.append(row)
                continue
            if key in global_seen:
                stats.cross_file_dupes += 1
                dup = dict(row)
                dup["_dedup_source_file"] = os.path.basename(path)
                dup["_dedup_removed_level"] = "cross_file"
                duplicates.append(dup)
            else:
                global_seen[key] = None
                row["_dedup_source_file"] = os.path.basename(path)
                cross_deduped.append(row)

    # ── Level 3: Against history ──
    history_keys: OrderedDict[str, None] = OrderedDict()
    if history_path and os.path.exists(history_path):
        _, history_rows = read_csv(history_path)
        for row in history_rows:
            key = extract_key(row, key_field)
            if key:
                history_keys[key] = None

    final: List[Dict[str, str]] = []
    for row in cross_deduped:
        key = extract_key(row, key_field)
        if key and key in history_keys:
            stats.history_dupes += 1
            dup = dict(row)
            dup["_dedup_removed_level"] = "history"
            duplicates.append(dup)
        else:
            final.append(row)

    stats.unique = len(final)

    # Write outputs
    write_csv(output_path, all_fieldnames, final)
    write_csv(duplicates_path, all_fieldnames, duplicates)

    return stats


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Multi-level lead deduplicator."
    )
    parser.add_argument(
        "csvs",
        nargs="+",
        help="One or more input CSV files.",
    )
    parser.add_argument(
        "--history",
        default=None,
        help="Path to a 'seen' CSV of previously processed leads.",
    )
    parser.add_argument(
        "--key",
        default="linkedin_url",
        help="Primary dedup key field (default: linkedin_url).",
    )
    parser.add_argument(
        "--output",
        default="deduped.csv",
        help="Output path for deduplicated leads (default: deduped.csv).",
    )
    parser.add_argument(
        "--duplicates",
        default=None,
        help="Output path for removed duplicates (default: <output>_duplicates.csv).",
    )
    args = parser.parse_args(argv)

    stats = deduplicate(
        csv_paths=args.csvs,
        key_field=args.key,
        history_path=args.history,
        output_path=args.output,
        duplicates_path=args.duplicates,
    )
    print(stats.summary())


if __name__ == "__main__":
    main()
