#!/usr/bin/env python3
"""
Lead routing engine.

Routes qualified leads to different destinations based on qualification status.
Segments newsletter pool into tiers. Supports CSV, webhook, and stdout outputs.

Usage:
    python3 router.py qualified.csv rejected.csv fallback.csv \\
        --config destinations.yaml

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.request import Request, urlopen
from urllib.error import URLError

# ────────────────────────────────────────────────────────────────
# YAML parser (stdlib-only, no PyYAML)
# ────────────────────────────────────────────────────────────────

def _parse_yaml(text: str) -> Dict[str, Any]:
    """
    Minimal YAML parser that handles the destinations.yaml format.

    Supports:
      - Top-level keys (no nesting beyond one level of properties)
      - String, int, float values
      - Comments (#)
      - Quoted and unquoted strings
    """
    result: Dict[str, Any] = {}
    current_key: Optional[str] = None
    current_block: Dict[str, Any] = {}

    for raw_line in text.splitlines():
        # Strip comments (but not inside quotes)
        line = raw_line.split("#")[0].rstrip() if "#" in raw_line and not re.search(r'"[^"]*#[^"]*"', raw_line) else raw_line.rstrip()

        if not line.strip():
            continue

        # Check indentation
        stripped = line.lstrip()
        indent = len(line) - len(stripped)

        if indent == 0 and stripped.endswith(":"):
            # New top-level key
            if current_key is not None:
                result[current_key] = current_block
            current_key = stripped[:-1].strip()
            current_block = {}
        elif indent > 0 and ":" in stripped and current_key is not None:
            # Property within a block
            k, _, v = stripped.partition(":")
            k = k.strip()
            v = v.strip()
            # Remove surrounding quotes
            if v and v[0] in ('"', "'") and v[-1] == v[0]:
                v = v[1:-1]
            # Type coercion
            if v.lower() in ("true", "yes"):
                current_block[k] = True
            elif v.lower() in ("false", "no"):
                current_block[k] = False
            elif v.isdigit():
                current_block[k] = int(v)
            elif re.match(r"^\d+\.\d+$", v):
                current_block[k] = float(v)
            else:
                current_block[k] = v
        # Ignore lines that don't match

    if current_key is not None:
        result[current_key] = current_block

    return result


def load_config(path: str) -> Dict[str, Any]:
    """Load a destinations YAML config file."""
    with open(path, "r", encoding="utf-8") as f:
        return _parse_yaml(f.read())


# ────────────────────────────────────────────────────────────────
# CSV I/O
# ────────────────────────────────────────────────────────────────

_FIELD_ALIASES: Dict[str, Sequence[str]] = {
    "email": ("email", "email_address", "emailaddress", "e-mail", "work_email"),
    "company": ("company", "company_name", "companyname", "company name", "organization"),
    "job_title": ("job_title", "jobtitle", "title", "position", "role"),
    "seniority": ("seniority", "seniority_level", "level"),
    "geo": ("geo", "country", "location", "country_code", "geography"),
    "icp_status": ("icp_status", "icp", "qualification", "qualified"),
    "icp_geo": ("icp_geo", "geo_match", "geo_status"),
    "icp_seniority": ("icp_seniority", "seniority_match", "seniority_status"),
}


def _resolve(row: Dict[str, str], canonical: str) -> str:
    aliases = _FIELD_ALIASES.get(canonical, (canonical,))
    lower_row = {k.strip().lower(): v for k, v in row.items()}
    for alias in aliases:
        if alias in lower_row:
            return lower_row[alias].strip()
    return ""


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
# Newsletter tier segmentation
# ────────────────────────────────────────────────────────────────

def classify_newsletter_tier(row: Dict[str, str]) -> str:
    """
    Segment a lead into a newsletter tier based on ICP match signals.

    Tiers:
      tier_1: passed ICP fully
      tier_2: right geo but wrong seniority
      tier_3: right seniority but wrong geo
      tier_4: has company but nothing else confirmed
      excluded: both geo and seniority known-bad
    """
    icp_status = _resolve(row, "icp_status").lower()
    icp_geo = _resolve(row, "icp_geo").lower()
    icp_seniority = _resolve(row, "icp_seniority").lower()
    company = _resolve(row, "company")

    # Check explicit ICP pass
    if icp_status in ("passed", "qualified", "true", "yes", "1"):
        return "tier_1"

    geo_pass = icp_geo in ("pass", "passed", "true", "yes", "1", "match")
    geo_fail = icp_geo in ("fail", "failed", "false", "no", "0", "mismatch")
    sen_pass = icp_seniority in ("pass", "passed", "true", "yes", "1", "match")
    sen_fail = icp_seniority in ("fail", "failed", "false", "no", "0", "mismatch")

    if geo_pass and sen_pass:
        return "tier_1"
    if geo_pass and not sen_pass:
        return "tier_2"
    if sen_pass and not geo_pass:
        return "tier_3"
    if geo_fail and sen_fail:
        return "excluded"
    if company:
        return "tier_4"

    # No signals at all — default to tier_4 if we have something
    if _resolve(row, "email"):
        return "tier_4"

    return "excluded"


# ────────────────────────────────────────────────────────────────
# Destination writers
# ────────────────────────────────────────────────────────────────

class DestinationWriter:
    """Writes leads to a configured destination."""

    def __init__(self, name: str, config: Dict[str, Any]) -> None:
        self.name = name
        self.dest_type = str(config.get("type", "csv")).lower()
        self.config = config
        self._buffer: List[Dict[str, str]] = []
        self._fieldnames: Optional[List[str]] = None

    def add(self, row: Dict[str, str], fieldnames: List[str]) -> None:
        if self._fieldnames is None:
            self._fieldnames = list(fieldnames)
        self._buffer.append(row)

    def flush(self) -> int:
        """Write buffered rows to destination. Returns count written."""
        if not self._buffer:
            return 0

        count = len(self._buffer)

        if self.dest_type == "csv":
            path = self.config.get("path", f"./{self.name}.csv")
            _write_csv(path, self._fieldnames or [], self._buffer)

        elif self.dest_type == "webhook":
            url = self.config.get("url", "")
            headers = self.config.get("headers", {})
            if isinstance(headers, str):
                headers = {}
            batch_size = int(self.config.get("batch_size", 100))
            self._push_webhook(url, headers, batch_size)

        elif self.dest_type == "stdout":
            print(f"\n--- {self.name} ({count} leads) ---")
            for row in self._buffer[:10]:
                summary = {k: v for k, v in row.items() if v and k in (
                    "email", "name", "first_name", "last_name",
                    "company", "job_title", "newsletter_tier",
                )}
                print(f"  {summary}")
            if count > 10:
                print(f"  ... and {count - 10} more")

        self._buffer.clear()
        return count

    def _push_webhook(self, url: str, headers: Dict[str, str], batch_size: int) -> None:
        """POST leads to a webhook URL in batches."""
        if not url:
            print(f"  WARNING: webhook URL empty for {self.name}, skipping")
            return

        for i in range(0, len(self._buffer), batch_size):
            batch = self._buffer[i : i + batch_size]
            payload = json.dumps(batch).encode("utf-8")
            req = Request(url, data=payload, method="POST")
            req.add_header("Content-Type", "application/json")
            for k, v in headers.items():
                req.add_header(k, v)
            try:
                with urlopen(req, timeout=30) as resp:
                    status = resp.status
                    if status >= 400:
                        print(f"  WARNING: webhook {self.name} batch {i // batch_size} returned {status}")
            except (URLError, OSError) as exc:
                print(f"  ERROR: webhook {self.name} failed: {exc}")


# ────────────────────────────────────────────────────────────────
# Router engine
# ────────────────────────────────────────────────────────────────

class RouterStats:
    def __init__(self) -> None:
        self.total_input: int = 0
        self.routed: Dict[str, int] = {}
        self.tier_counts: Dict[str, int] = {}

    def summary(self) -> str:
        lines = ["=== Routing Stats ===", f"  Total input leads: {self.total_input}"]
        for dest, count in sorted(self.routed.items()):
            lines.append(f"  -> {dest}: {count}")
        if self.tier_counts:
            lines.append("  Newsletter tiers:")
            for tier, count in sorted(self.tier_counts.items()):
                lines.append(f"    {tier}: {count}")
        return "\n".join(lines)


def route_leads(
    qualified_path: Optional[str] = None,
    rejected_path: Optional[str] = None,
    fallback_path: Optional[str] = None,
    config_path: Optional[str] = None,
) -> RouterStats:
    """
    Route leads from input CSVs to configured destinations.

    Reads up to three input CSVs (qualified, rejected, fallback) and routes
    each to the corresponding destination in the config.
    """
    stats = RouterStats()

    # Load config
    config: Dict[str, Any] = {}
    if config_path and os.path.exists(config_path):
        config = load_config(config_path)

    # Default config if not provided
    defaults = {
        "qualified": {"type": "csv", "path": "./output/qualified_leads.csv"},
        "fallback": {"type": "csv", "path": "./output/fallback_leads.csv"},
        "newsletter": {"type": "csv", "path": "./output/newsletter_pool.csv"},
        "rejected": {"type": "csv", "path": "./output/rejected_leads.csv"},
    }
    for key, default_val in defaults.items():
        if key not in config:
            config[key] = default_val

    # Create writers
    writers: Dict[str, DestinationWriter] = {}
    for dest_name, dest_config in config.items():
        if isinstance(dest_config, dict) and "type" in dest_config:
            writers[dest_name] = DestinationWriter(dest_name, dest_config)

    # Route qualified leads
    if qualified_path and os.path.exists(qualified_path):
        fieldnames, rows = _read_csv(qualified_path)
        stats.total_input += len(rows)

        # Ensure newsletter_tier column
        if "newsletter_tier" not in fieldnames:
            fieldnames.append("newsletter_tier")

        for row in rows:
            # Qualified leads go to primary outreach
            if "qualified" in writers:
                writers["qualified"].add(row, fieldnames)

            # Also add to newsletter pool with tier
            tier = classify_newsletter_tier(row)
            row["newsletter_tier"] = tier
            stats.tier_counts[tier] = stats.tier_counts.get(tier, 0) + 1

            if "newsletter" in writers and tier != "excluded":
                writers["newsletter"].add(row, fieldnames)

    # Route fallback leads
    if fallback_path and os.path.exists(fallback_path):
        fieldnames, rows = _read_csv(fallback_path)
        stats.total_input += len(rows)

        if "newsletter_tier" not in fieldnames:
            fieldnames.append("newsletter_tier")

        for row in rows:
            if "fallback" in writers:
                writers["fallback"].add(row, fieldnames)

            # Fallback leads also go to newsletter (lower tiers)
            tier = classify_newsletter_tier(row)
            row["newsletter_tier"] = tier
            stats.tier_counts[tier] = stats.tier_counts.get(tier, 0) + 1

            if "newsletter" in writers and tier != "excluded":
                writers["newsletter"].add(row, fieldnames)

    # Route rejected leads
    if rejected_path and os.path.exists(rejected_path):
        fieldnames, rows = _read_csv(rejected_path)
        stats.total_input += len(rows)

        if "newsletter_tier" not in fieldnames:
            fieldnames.append("newsletter_tier")

        for row in rows:
            if "rejected" in writers:
                writers["rejected"].add(row, fieldnames)

            # Rejected leads might still have email for newsletter
            tier = classify_newsletter_tier(row)
            row["newsletter_tier"] = tier
            stats.tier_counts[tier] = stats.tier_counts.get(tier, 0) + 1

            # Only add non-excluded rejected leads to newsletter
            if "newsletter" in writers and tier not in ("excluded",):
                writers["newsletter"].add(row, fieldnames)

    # Also push to any webhook destinations configured
    for dest_name, writer in writers.items():
        if dest_name not in ("qualified", "fallback", "newsletter", "rejected"):
            # Custom destination — only push qualified leads
            if qualified_path and os.path.exists(qualified_path):
                q_fields, q_rows = _read_csv(qualified_path)
                for row in q_rows:
                    writer.add(row, q_fields)

    # Flush all writers
    for dest_name, writer in writers.items():
        count = writer.flush()
        if count > 0:
            stats.routed[dest_name] = count

    return stats


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Lead routing engine — route leads to destinations based on qualification."
    )
    parser.add_argument(
        "qualified",
        nargs="?",
        default=None,
        help="Path to qualified leads CSV.",
    )
    parser.add_argument(
        "rejected",
        nargs="?",
        default=None,
        help="Path to rejected leads CSV.",
    )
    parser.add_argument(
        "fallback",
        nargs="?",
        default=None,
        help="Path to fallback leads CSV.",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to destinations.yaml config file.",
    )
    args = parser.parse_args(argv)

    if not any([args.qualified, args.rejected, args.fallback]):
        parser.error("At least one input CSV is required.")

    stats = route_leads(
        qualified_path=args.qualified,
        rejected_path=args.rejected,
        fallback_path=args.fallback,
        config_path=args.config,
    )
    print(stats.summary())


if __name__ == "__main__":
    main()
