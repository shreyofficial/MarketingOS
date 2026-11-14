#!/usr/bin/env python3
"""
verify_subscribers.py -- Pre-import email verification for subscriber CSVs.

Takes a subscriber CSV, verifies all emails using the email_verifier engine
from convert/enrich/, and splits the output into:
  - verified.csv   -- clean emails that passed verification
  - invalid.csv    -- removed emails with rejection reasons

Usage:
    python3 verify_subscribers.py subscribers.csv --provider regex
    python3 verify_subscribers.py subscribers.csv --provider regex --output verified.csv --invalid invalid.csv

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from typing import Optional, Sequence

# ────────────────────────────────────────────────────────────────
# Import the email verifier from convert/enrich/
# ────────────────────────────────────────────────────────────────

# Resolve the path to convert/enrich/ relative to this file's location
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_MARKETING_OS_ROOT = os.path.abspath(os.path.join(_THIS_DIR, "..", ".."))
_ENRICH_DIR = os.path.join(_MARKETING_OS_ROOT, "convert", "enrich")

if _ENRICH_DIR not in sys.path:
    sys.path.insert(0, _ENRICH_DIR)

from email_verifier import (  # noqa: E402
    VerificationProvider,
    RegexProvider,
    DummyProvider,
    VerifyResult,
    VerifyStatus,
    _make_provider,
)

# Provider names accepted by the CLI (must match email_verifier._make_provider)
_PROVIDER_CHOICES = ["regex", "dummy", "millionverifier"]


# ────────────────────────────────────────────────────────────────
# Column detection
# ────────────────────────────────────────────────────────────────

def _detect_email_column(headers: list[str]) -> Optional[str]:
    """Heuristic: find the column most likely to contain emails."""
    norm_map = {h.lower().strip().replace("_", "").replace(" ", "").replace("-", ""): h for h in headers}
    for candidate in ("email", "emailaddress", "emailaddr", "mail", "workemail"):
        if candidate in norm_map:
            return norm_map[candidate]
    return None


# ────────────────────────────────────────────────────────────────
# Core verification logic
# ────────────────────────────────────────────────────────────────

def verify_csv(
    input_path: str,
    provider: VerificationProvider,
    output_path: str = "verified.csv",
    invalid_path: str = "invalid.csv",
    email_column: Optional[str] = None,
) -> dict[str, int]:
    """
    Read a subscriber CSV, verify each email, split into two outputs.

    Returns a dict of stats: total, valid, invalid, and counts per reason.
    """
    with open(input_path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []

        email_col = email_column or _detect_email_column(headers)
        if email_col is None:
            print("ERROR: Could not detect email column. Use --email-column.", file=sys.stderr)
            sys.exit(1)

        valid_rows: list[dict] = []
        invalid_rows: list[dict] = []
        reason_counts: dict[str, int] = {}

        for row in reader:
            # Skip completely empty rows
            if not any(v.strip() for v in row.values() if v):
                continue

            email = (row.get(email_col) or "").strip()
            result = provider.verify(email)

            if result.is_verified:
                valid_rows.append(row)
            else:
                reason = result.detail or result.status.value
                row["_reject_reason"] = reason
                invalid_rows.append(row)
                reason_counts[reason] = reason_counts.get(reason, 0) + 1

    # Write verified (clean) output
    with open(output_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers)
        writer.writeheader()
        for row in valid_rows:
            writer.writerow({k: row.get(k, "") for k in headers})

    # Write invalid output
    inv_fields = headers + ["_reject_reason"]
    with open(invalid_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=inv_fields)
        writer.writeheader()
        for row in invalid_rows:
            writer.writerow({k: row.get(k, "") for k in inv_fields})

    total = len(valid_rows) + len(invalid_rows)
    stats = {
        "total": total,
        "valid": len(valid_rows),
        "invalid": len(invalid_rows),
    }
    stats.update(reason_counts)
    return stats


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Verify subscriber emails before import."
    )
    parser.add_argument("input", help="Input CSV file with subscriber data")
    parser.add_argument(
        "--provider", default="regex",
        choices=_PROVIDER_CHOICES,
        help="Verification provider (default: regex)",
    )
    parser.add_argument("--email-column", default=None, help="Column containing emails")
    parser.add_argument("--output", default="verified.csv", help="Output file for verified emails")
    parser.add_argument("--invalid", default="invalid.csv", help="Output file for invalid emails")
    args = parser.parse_args(argv)

    provider = _make_provider(args.provider)
    stats = verify_csv(
        input_path=args.input,
        provider=provider,
        output_path=args.output,
        invalid_path=args.invalid,
        email_column=args.email_column,
    )

    print(f"Verification complete:")
    print(f"  Total:   {stats['total']}")
    print(f"  Valid:   {stats['valid']}")
    print(f"  Invalid: {stats['invalid']}")

    # Print rejection reasons
    known_keys = {"total", "valid", "invalid"}
    for key, count in stats.items():
        if key not in known_keys:
            print(f"    - {key}: {count}")

    print(f"\n  Verified -> {args.output}")
    print(f"  Invalid  -> {args.invalid}")


if __name__ == "__main__":
    main()
