#!/usr/bin/env python3
"""
icp_filter.py — Configurable ICP (Ideal Customer Profile) filtering engine.

Reads a normalized leads CSV and applies geographic, seniority, and custom
field filters based on rules defined in icp.yaml. Produces three output CSVs:
  - qualified.csv   — leads that fully pass all filters
  - rejected.csv    — leads that definitively fail a filter
  - fallback.csv    — leads with incomplete data rescued by company_fallback

The KEY design principle: missing data != known bad data.
  - If a lead has no location data but does have a company name, they get
    the benefit of the doubt (company_fallback).
  - If a lead has a country code that is NOT in the allowlist, that is a
    definitive rejection.

Usage:
  python3 icp_filter.py normalized.csv
  python3 icp_filter.py normalized.csv --config custom-icp.yaml
  python3 icp_filter.py normalized.csv --output-dir /tmp/filtered/

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Optional

# ---------------------------------------------------------------------------
# YAML parser — minimal, stdlib-only implementation
# Handles the subset of YAML used in icp.yaml: scalars, lists, dicts,
# comments, and basic nesting. No external dependencies.
# ---------------------------------------------------------------------------

def _parse_yaml(text: str) -> dict:
    """
    Parse a simple YAML document into a Python dict.
    Supports: string/int/float/bool scalars, lists (- item), nested dicts,
    and # comments. Covers everything in icp.yaml without PyYAML.
    """
    # Phase 1: strip comments and blank lines, collect (indent, content) tuples
    lines: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        line = raw_line
        if "#" in line:
            in_quote = False
            qchar: Optional[str] = None
            for i, ch in enumerate(line):
                if ch in ('"', "'") and not in_quote:
                    in_quote = True
                    qchar = ch
                elif ch == qchar and in_quote:
                    in_quote = False
                elif ch == "#" and not in_quote:
                    line = line[:i]
                    break
        rstripped = line.rstrip()
        if not rstripped or not rstripped.strip():
            continue
        indent = len(rstripped) - len(rstripped.lstrip())
        lines.append((indent, rstripped.lstrip()))

    # Phase 2: recursive descent
    root: dict = {}
    _yaml_parse_block(lines, 0, len(lines), -1, root)
    return root


def _yaml_parse_block(
    lines: list[tuple[int, str]],
    start: int,
    end: int,
    parent_indent: int,
    target: dict,
) -> None:
    """Parse a block of YAML lines into target dict."""
    i = start
    while i < end:
        indent, content = lines[i]

        # List item at this level
        if content.startswith("- "):
            # This shouldn't happen at dict level; skip
            i += 1
            continue

        # Must be a key: ... line
        colon_pos = content.find(":")
        if colon_pos < 0:
            i += 1
            continue

        key = content[:colon_pos].strip()
        val_part = content[colon_pos + 1:].strip()

        if val_part:
            # Inline value
            target[key] = _parse_scalar(val_part)
            i += 1
        else:
            # Block value — look ahead to determine if list or dict
            block_start = i + 1
            if block_start >= end:
                target[key] = {}
                i += 1
                continue

            child_indent = lines[block_start][0]
            # Collect all lines at this child indent level or deeper
            block_end = block_start
            while block_end < end and lines[block_end][0] >= child_indent:
                block_end += 1

            first_content = lines[block_start][1]
            if first_content.startswith("- "):
                # It's a list — use list-safe scalar parser to avoid
                # interpreting short codes like "NO" (Norway) as booleans
                lst: list = []
                for j in range(block_start, block_end):
                    _, line_content = lines[j]
                    if line_content.startswith("- "):
                        lst.append(_parse_list_scalar(line_content[2:].strip()))
                target[key] = lst
            else:
                # It's a nested dict
                child: dict = {}
                _yaml_parse_block(lines, block_start, block_end, indent, child)
                target[key] = child

            i = block_end
    return


def _parse_scalar(val: str) -> Any:
    """Convert a YAML scalar string to a Python value."""
    if not val:
        return ""

    # Strip surrounding quotes
    if (val.startswith('"') and val.endswith('"')) or \
       (val.startswith("'") and val.endswith("'")):
        return val[1:-1]

    # Booleans
    lower = val.lower()
    if lower in ("true", "yes", "on"):
        return True
    if lower in ("false", "no", "off"):
        return False
    if lower in ("null", "none", "~"):
        return None

    # Integers
    try:
        return int(val)
    except ValueError:
        pass

    # Floats
    try:
        return float(val)
    except ValueError:
        pass

    # Inline list: [A, B, C]
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1]
        if not inner.strip():
            return []
        items = [_parse_scalar(s.strip()) for s in inner.split(",")]
        return items

    return val


def _parse_list_scalar(val: str) -> Any:
    """
    Parse a scalar value in a YAML list context.
    Identical to _parse_scalar EXCEPT: short all-alpha strings (2-4 chars)
    are preserved as-is, preventing country codes like "NO" (Norway) or
    "IS" (Iceland) from being interpreted as booleans.
    """
    if not val:
        return ""

    # Strip surrounding quotes — always honor explicit quoting
    if (val.startswith('"') and val.endswith('"')) or \
       (val.startswith("'") and val.endswith("'")):
        return val[1:-1]

    # Short alphabetic tokens are almost certainly identifiers/codes, not booleans
    if len(val) <= 4 and val.isalpha():
        return val

    # Fall through to standard scalar parsing for everything else
    return _parse_scalar(val)


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_config(config_path: Path) -> dict:
    """Load and validate ICP configuration from a YAML file."""
    if not config_path.exists():
        print(f"ERROR: Config file not found: {config_path}", file=sys.stderr)
        sys.exit(1)

    raw_text = config_path.read_text(encoding="utf-8")
    cfg = _parse_yaml(raw_text)

    # Ensure required top-level keys exist with defaults
    cfg.setdefault("geographic", {})
    cfg.setdefault("seniority", {})
    cfg.setdefault("fallback", {"enabled": True, "require_company_name": True})

    return cfg


def build_allowed_countries(geo_cfg: dict) -> set[str]:
    """
    Build the set of allowed country codes from the geographic config.
    Merges explicit country codes and region expansions.
    """
    from geo import expand_regions_to_codes

    codes: set[str] = set()

    # Explicit country list
    raw_countries = geo_cfg.get("countries", [])
    if isinstance(raw_countries, list):
        for c in raw_countries:
            if isinstance(c, str) and c.strip():
                codes.add(c.strip().upper())

    # Region expansion
    raw_regions = geo_cfg.get("regions", [])
    if isinstance(raw_regions, list):
        region_codes = expand_regions_to_codes(raw_regions)
        codes |= region_codes

    return codes


# ---------------------------------------------------------------------------
# Filter logic
# ---------------------------------------------------------------------------

def evaluate_lead(
    lead: dict,
    allowed_countries: set[str],
    geo_mode: str,
    min_seniority: str,
    fallback_enabled: bool,
    fallback_require_company: bool,
    custom_filters: list[dict],
) -> tuple[str, str]:
    """
    Evaluate a single lead against ICP rules.

    Returns:
        (outcome, reason)
        outcome: "qualified", "rejected", or "fallback"
        reason:  human-readable explanation (empty string for qualified leads)
    """
    from geo import is_allowed_geo, resolve_country_code, get_country_display_name
    from seniority import get_seniority_tier, meets_minimum_level

    # ------------------------------------------------------------------
    # 1. Custom field filters (applied first — hard reject)
    # ------------------------------------------------------------------
    for cf in custom_filters:
        field_name = cf.get("field", "")
        operator = cf.get("operator", "")
        target_val = str(cf.get("value", ""))
        case_sensitive = cf.get("case_sensitive", False)
        field_val = lead.get(field_name, "")

        if not _apply_custom_filter(field_val, operator, target_val, case_sensitive):
            return ("rejected", f"custom_filter:{field_name}:{operator}")

    # ------------------------------------------------------------------
    # 2. Geographic evaluation
    # ------------------------------------------------------------------
    raw_country = (lead.get("country_code") or lead.get("country") or "").strip()
    country_code = resolve_country_code(raw_country) if raw_country else None

    geo_status: Optional[bool] = None  # None = missing data, True/False = known
    geo_reason = ""

    if country_code:
        if geo_mode == "blocklist":
            geo_status = not is_allowed_geo(country_code, allowed_countries)
        else:
            geo_status = is_allowed_geo(country_code, allowed_countries)

        if not geo_status:
            display = get_country_display_name(country_code)
            geo_reason = f"geo_rejected:{country_code}:{display}"
    else:
        # No country data at all — this is "missing", not "known bad"
        geo_status = None

    # ------------------------------------------------------------------
    # 3. Seniority evaluation
    # ------------------------------------------------------------------
    job_title = (lead.get("job_title") or "").strip()
    headline = (lead.get("headline") or "").strip()

    seniority_status: Optional[bool] = None  # None = missing, True/False = known
    seniority_reason = ""

    if job_title or headline:
        tier = get_seniority_tier(job_title, headline)
        if tier is not None:
            # We detected a tier — check if it meets the minimum
            if meets_minimum_level(job_title, headline, min_seniority):
                seniority_status = True
            else:
                seniority_status = False
                seniority_reason = f"seniority_below_minimum:{tier}:need:{min_seniority}"
        else:
            # Title/headline present but no senior pattern matched
            seniority_status = False
            seniority_reason = f"seniority_not_detected:title={job_title[:50]}"
    else:
        # No title or headline — missing data
        seniority_status = None

    # ------------------------------------------------------------------
    # 4. Decision logic — the missing vs. known bad distinction
    # ------------------------------------------------------------------

    # Known bad: any filter definitively failed
    if geo_status is False:
        return ("rejected", geo_reason)

    if seniority_status is False:
        return ("rejected", seniority_reason)

    # Everything passed definitively
    if geo_status is True and seniority_status is True:
        return ("qualified", "")

    # At least one dimension is missing — apply fallback logic
    if fallback_enabled:
        has_company = bool((lead.get("company_name") or "").strip())

        if fallback_require_company and not has_company:
            missing_parts = []
            if geo_status is None:
                missing_parts.append("geo")
            if seniority_status is None:
                missing_parts.append("seniority")
            return ("rejected", f"missing_data_no_company:{'+'.join(missing_parts)}")

        # Fallback rescue — give benefit of the doubt
        return ("fallback", "company_fallback")
    else:
        # Strict mode: any missing data = reject
        missing_parts = []
        if geo_status is None:
            missing_parts.append("geo")
        if seniority_status is None:
            missing_parts.append("seniority")
        return ("rejected", f"missing_data_strict:{'+'.join(missing_parts)}")


def _apply_custom_filter(
    field_val: str,
    operator: str,
    target: str,
    case_sensitive: bool,
) -> bool:
    """Apply a single custom field filter. Returns True if the lead passes."""
    fv = field_val if case_sensitive else field_val.lower()
    tv = target if case_sensitive else target.lower()

    if operator == "not_empty":
        return bool(field_val.strip())
    if operator == "empty":
        return not field_val.strip()
    if operator == "equals":
        return fv.strip() == tv.strip()
    if operator == "not_equals":
        return fv.strip() != tv.strip()
    if operator == "contains":
        return tv in fv
    if operator == "not_contains":
        return tv not in fv
    if operator == "regex":
        flags = 0 if case_sensitive else re.IGNORECASE
        return bool(re.search(target, field_val, flags))

    # Unknown operator — pass by default (don't silently reject)
    return True


# ---------------------------------------------------------------------------
# CSV I/O
# ---------------------------------------------------------------------------

def read_leads_csv(csv_path: Path) -> list[dict]:
    """Read a normalized leads CSV into a list of dicts."""
    if not csv_path.exists():
        print(f"ERROR: Input CSV not found: {csv_path}", file=sys.stderr)
        sys.exit(1)

    rows = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows


def write_leads_csv(leads: list[dict], output_path: Path, extra_fields: list[str] | None = None) -> None:
    """Write a list of lead dicts to CSV, preserving all original fields + extras."""
    if not leads:
        # Write an empty file with no data rows
        output_path.write_text("", encoding="utf-8")
        return

    # Collect all field names across all leads, preserving order
    seen: set[str] = set()
    fieldnames: list[str] = []
    for lead in leads:
        for key in lead:
            if key not in seen:
                seen.add(key)
                fieldnames.append(key)

    # Append extra fields if not already present
    if extra_fields:
        for ef in extra_fields:
            if ef not in seen:
                fieldnames.append(ef)

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for lead in leads:
            writer.writerow(lead)


# ---------------------------------------------------------------------------
# Summary report
# ---------------------------------------------------------------------------

def print_summary(
    total: int,
    qualified: list[dict],
    rejected: list[dict],
    fallback: list[dict],
    rejection_reasons: Counter,
) -> None:
    """Print a human-readable summary of the filtering results."""
    divider = "=" * 64
    print(f"\n{divider}")
    print("  ICP FILTER RESULTS")
    print(divider)
    print(f"  Total leads processed:    {total:>7,}")
    print(f"  Qualified (full pass):    {len(qualified):>7,}  ({_pct(len(qualified), total)})")
    print(f"  Fallback (company rescue): {len(fallback):>6,}  ({_pct(len(fallback), total)})")
    print(f"  Rejected:                 {len(rejected):>7,}  ({_pct(len(rejected), total)})")

    combined_pass = len(qualified) + len(fallback)
    print(f"  ---")
    print(f"  Total passing (qual+fb):  {combined_pass:>7,}  ({_pct(combined_pass, total)})")

    if rejection_reasons:
        print(f"\n  --- REJECTION BREAKDOWN ---")
        for reason, count in rejection_reasons.most_common(20):
            # Truncate long reasons for display
            display_reason = reason if len(reason) <= 55 else reason[:52] + "..."
            print(f"  {display_reason:<55s} {count:>5,}")

    # Field completeness on qualified + fallback
    passing = qualified + fallback
    if passing:
        print(f"\n  --- FIELD COMPLETENESS (passing leads) ---")
        check_fields = [
            "first_name", "last_name", "email", "company_name",
            "job_title", "linkedin_profile_url", "country_code",
        ]
        for field in check_fields:
            filled = sum(1 for l in passing if (l.get(field) or "").strip())
            print(f"  {field:<28s} {filled:>6,} / {len(passing):,} ({_pct(filled, len(passing))})")

    print(divider)


def _pct(part: int, whole: int) -> str:
    """Format a percentage string."""
    if whole == 0:
        return "0.0%"
    return f"{part / whole * 100:.1f}%"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="ICP filter — qualify leads against your Ideal Customer Profile.",
        epilog="Built by OsmoSync -- osmosync.com",
    )
    parser.add_argument(
        "input_csv",
        type=Path,
        help="Path to normalized leads CSV (output of normalize_csv.py)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).parent / "icp.yaml",
        help="Path to ICP configuration YAML (default: icp.yaml in same directory)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory for output CSVs (default: same directory as input CSV)",
    )
    args = parser.parse_args()

    # Resolve output directory
    output_dir = args.output_dir or args.input_csv.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    qualified_path = output_dir / "qualified.csv"
    rejected_path = output_dir / "rejected.csv"
    fallback_path = output_dir / "fallback.csv"

    # ------------------------------------------------------------------
    # Load config
    # ------------------------------------------------------------------
    print(f"Loading ICP config: {args.config}")
    cfg = load_config(args.config)

    geo_cfg = cfg.get("geographic", {})
    geo_mode = str(geo_cfg.get("mode", "allowlist")).lower()
    allowed_countries = build_allowed_countries(geo_cfg)
    print(f"  Geographic mode: {geo_mode} ({len(allowed_countries)} countries)")

    seniority_cfg = cfg.get("seniority", {})
    min_seniority = str(seniority_cfg.get("minimum_level", "manager")).lower()
    print(f"  Minimum seniority: {min_seniority}")

    fallback_cfg = cfg.get("fallback", {})
    fallback_enabled = bool(fallback_cfg.get("enabled", True))
    fallback_require_company = bool(fallback_cfg.get("require_company_name", True))
    print(f"  Fallback: {'enabled' if fallback_enabled else 'disabled'}"
          f" (require_company={fallback_require_company})")

    custom_filters = cfg.get("custom_filters", [])
    if not isinstance(custom_filters, list):
        custom_filters = []
    if custom_filters:
        print(f"  Custom filters: {len(custom_filters)} rules")

    # ------------------------------------------------------------------
    # Load leads
    # ------------------------------------------------------------------
    print(f"\nReading leads: {args.input_csv}")
    leads = read_leads_csv(args.input_csv)
    total = len(leads)
    print(f"  -> {total:,} leads loaded")

    if total == 0:
        print("No leads to process. Exiting.")
        sys.exit(0)

    # ------------------------------------------------------------------
    # Evaluate each lead
    # ------------------------------------------------------------------
    print("\nFiltering...")
    qualified_leads: list[dict] = []
    rejected_leads: list[dict] = []
    fallback_leads: list[dict] = []
    rejection_counter: Counter = Counter()

    for lead in leads:
        outcome, reason = evaluate_lead(
            lead=lead,
            allowed_countries=allowed_countries,
            geo_mode=geo_mode,
            min_seniority=min_seniority,
            fallback_enabled=fallback_enabled,
            fallback_require_company=fallback_require_company,
            custom_filters=custom_filters,
        )

        if outcome == "qualified":
            lead["icp_status"] = "qualified"
            lead["icp_pass_reason"] = "full_pass"
            qualified_leads.append(lead)
        elif outcome == "fallback":
            lead["icp_status"] = "fallback"
            lead["icp_pass_reason"] = reason
            fallback_leads.append(lead)
        else:
            lead["icp_status"] = "rejected"
            lead["rejection_reason"] = reason
            rejected_leads.append(lead)
            rejection_counter[reason] += 1

    # ------------------------------------------------------------------
    # Write outputs
    # ------------------------------------------------------------------
    print(f"\nWriting results to: {output_dir}/")

    extra_pass = ["icp_status", "icp_pass_reason"]
    extra_reject = ["icp_status", "rejection_reason"]

    write_leads_csv(qualified_leads, qualified_path, extra_fields=extra_pass)
    print(f"  qualified.csv  -> {len(qualified_leads):,} leads")

    write_leads_csv(rejected_leads, rejected_path, extra_fields=extra_reject)
    print(f"  rejected.csv   -> {len(rejected_leads):,} leads")

    write_leads_csv(fallback_leads, fallback_path, extra_fields=extra_pass)
    print(f"  fallback.csv   -> {len(fallback_leads):,} leads")

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    print_summary(total, qualified_leads, rejected_leads, fallback_leads, rejection_counter)


if __name__ == "__main__":
    main()
