#!/usr/bin/env python3
"""
engagement_scorer.py -- Subscriber engagement scoring and tiering.

Reads subscriber data with engagement metrics (open_rate, click_rate,
last_active_date) and assigns each subscriber to an engagement tier:
  - super_fan:  open_rate >= 70% AND click_rate >= 10%
  - active:     engaged in last 30 days OR open_rate >= 40%
  - cooling:    last engaged 31-60 days ago
  - inactive:   last engaged 60+ days ago
  - ghost:      subscribed but never opened (open_rate == 0 and total_opened == 0)

Thresholds are configurable via a YAML file or command-line defaults.

Usage:
    python3 engagement_scorer.py subscribers.csv --output scored.csv
    python3 engagement_scorer.py subscribers.csv --config thresholds.yaml
    cat subscribers.csv | python3 engagement_scorer.py - --output scored.csv

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import sys
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Optional, Sequence


# ────────────────────────────────────────────────────────────────
# Minimal YAML parser (stdlib only, no external deps)
# ────────────────────────────────────────────────────────────────

def _parse_yaml(text: str) -> dict:
    """
    Parse a simple YAML document into a Python dict.
    Supports: string/int/float/bool scalars, nested dicts, comments.
    Covers the subset needed for threshold config files.
    """
    lines: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        line = raw_line
        # Strip comments (respecting quotes)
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
        stripped = line.rstrip()
        if not stripped or not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip())
        lines.append((indent, stripped.lstrip()))

    root: dict = {}
    _yaml_block(lines, 0, len(lines), root)
    return root


def _yaml_block(
    lines: list[tuple[int, str]], start: int, end: int, target: dict
) -> None:
    i = start
    while i < end:
        indent, content = lines[i]
        if content.startswith("- "):
            i += 1
            continue
        colon_pos = content.find(":")
        if colon_pos < 0:
            i += 1
            continue
        key = content[:colon_pos].strip()
        val_part = content[colon_pos + 1 :].strip()
        if val_part:
            target[key] = _yaml_scalar(val_part)
            i += 1
        else:
            block_start = i + 1
            if block_start >= end:
                target[key] = {}
                i += 1
                continue
            child_indent = lines[block_start][0]
            block_end = block_start
            while block_end < end and lines[block_end][0] >= child_indent:
                block_end += 1
            child: dict = {}
            _yaml_block(lines, block_start, block_end, child)
            target[key] = child
            i = block_end


def _yaml_scalar(val: str) -> Any:
    if not val:
        return ""
    if (val.startswith('"') and val.endswith('"')) or (
        val.startswith("'") and val.endswith("'")
    ):
        return val[1:-1]
    lower = val.lower()
    if lower in ("true", "yes"):
        return True
    if lower in ("false", "no"):
        return False
    if lower in ("null", "none", "~"):
        return None
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        pass
    return val


# ────────────────────────────────────────────────────────────────
# Default thresholds
# ────────────────────────────────────────────────────────────────

DEFAULT_THRESHOLDS = {
    "super_fan": {
        "min_open_rate": 70.0,
        "min_click_rate": 10.0,
    },
    "active": {
        "min_open_rate": 40.0,
        "max_days_inactive": 30,
    },
    "cooling": {
        "min_days_inactive": 31,
        "max_days_inactive": 60,
    },
    "inactive": {
        "min_days_inactive": 60,
    },
    # ghost: open_rate == 0 and total_opened == 0
}


def load_thresholds(config_path: Optional[str] = None) -> dict:
    """Load thresholds from YAML or return defaults."""
    if config_path and os.path.exists(config_path):
        with open(config_path, encoding="utf-8") as fh:
            parsed = _parse_yaml(fh.read())
            thresholds = parsed.get("thresholds", parsed)
            # Merge with defaults for any missing keys
            merged = dict(DEFAULT_THRESHOLDS)
            for tier, values in thresholds.items():
                if isinstance(values, dict):
                    if tier in merged and isinstance(merged[tier], dict):
                        merged[tier].update(values)
                    else:
                        merged[tier] = values
            return merged
    return dict(DEFAULT_THRESHOLDS)


# ────────────────────────────────────────────────────────────────
# Scoring engine
# ────────────────────────────────────────────────────────────────

def score_subscriber(
    open_rate: float,
    click_rate: float,
    total_opened: int,
    last_active_date: str,
    reference_date: datetime,
    thresholds: dict,
) -> str:
    """
    Assign an engagement tier to a subscriber.

    Tier priority (evaluated in order):
      1. super_fan: open_rate >= threshold AND click_rate >= threshold
      2. ghost: never opened (total_opened == 0 and open_rate == 0)
      3. active: recent engagement OR high open rate
      4. cooling: moderately stale
      5. inactive: very stale
    """
    sf = thresholds.get("super_fan", {})
    act = thresholds.get("active", {})
    cool = thresholds.get("cooling", {})
    inact = thresholds.get("inactive", {})

    # 1. Super fan
    sf_open = float(sf.get("min_open_rate", 70))
    sf_click = float(sf.get("min_click_rate", 10))
    if open_rate >= sf_open and click_rate >= sf_click:
        return "super_fan"

    # 2. Ghost (never opened anything)
    if total_opened == 0 and open_rate == 0:
        return "ghost"

    # Calculate days since last active
    days_inactive = _days_since(last_active_date, reference_date)

    # 3. Active
    act_open = float(act.get("min_open_rate", 40))
    act_days = int(act.get("max_days_inactive", 30))
    if days_inactive is not None and days_inactive <= act_days:
        return "active"
    if open_rate >= act_open:
        return "active"

    # 4. Cooling
    cool_min = int(cool.get("min_days_inactive", 31))
    cool_max = int(cool.get("max_days_inactive", 60))
    if days_inactive is not None and cool_min <= days_inactive <= cool_max:
        return "cooling"

    # 5. Inactive
    inact_min = int(inact.get("min_days_inactive", 60))
    if days_inactive is not None and days_inactive >= inact_min:
        return "inactive"

    # Fallback: if we can't determine days but they have some opens, call them active
    if days_inactive is None and open_rate > 0:
        return "active"

    return "inactive"


def _days_since(date_str: str, reference: datetime) -> Optional[int]:
    """Parse a date string and return days since that date."""
    if not date_str or not date_str.strip():
        return None
    date_str = date_str.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(date_str, fmt)
            delta = reference - dt
            return max(0, delta.days)
        except ValueError:
            continue
    return None


# ────────────────────────────────────────────────────────────────
# Column detection
# ────────────────────────────────────────────────────────────────

def _detect_col(headers: list[str], candidates: list[str]) -> Optional[str]:
    norm_map = {h.lower().strip().replace("_", "").replace(" ", ""): h for h in headers}
    for c in candidates:
        key = c.lower().replace("_", "").replace(" ", "")
        if key in norm_map:
            return norm_map[key]
    return None


def _safe_float(val: Optional[str]) -> float:
    if not val:
        return 0.0
    try:
        return float(val.strip().rstrip("%"))
    except (ValueError, AttributeError):
        return 0.0


def _safe_int(val: Optional[str]) -> int:
    if not val:
        return 0
    try:
        return int(val.strip())
    except (ValueError, AttributeError):
        return 0


# ────────────────────────────────────────────────────────────────
# Main scoring pipeline
# ────────────────────────────────────────────────────────────────

def score_csv(
    input_file,
    output_path: str,
    thresholds: dict,
    reference_date: Optional[datetime] = None,
) -> dict[str, Any]:
    """
    Score all subscribers in a CSV. Returns tier stats.

    input_file: file path (str) or file-like object (stdin)
    """
    if reference_date is None:
        reference_date = datetime(2026, 4, 11)

    # Read input
    if isinstance(input_file, str):
        if input_file == "-":
            raw = sys.stdin.read()
            reader = csv.DictReader(io.StringIO(raw))
        else:
            fh = open(input_file, newline="", encoding="utf-8-sig")
            reader = csv.DictReader(fh)
    else:
        reader = csv.DictReader(input_file)

    headers = reader.fieldnames or []

    # Detect columns
    open_rate_col = _detect_col(headers, ["open_rate", "openrate", "open"])
    click_rate_col = _detect_col(headers, ["click_rate", "clickrate", "click"])
    total_opened_col = _detect_col(headers, ["total_opened", "totalopened", "opens"])
    last_active_col = _detect_col(headers, [
        "last_active_date", "lastactivedate", "lastactive",
        "last_active", "lastengaged", "last_engaged_date",
    ])

    # Score each row
    scored_rows: list[dict] = []
    tier_counts: Counter = Counter()
    tier_open_rates: dict[str, list[float]] = {}
    tier_click_rates: dict[str, list[float]] = {}

    for row in reader:
        open_rate = _safe_float(row.get(open_rate_col) if open_rate_col else None)
        click_rate = _safe_float(row.get(click_rate_col) if click_rate_col else None)
        total_opened = _safe_int(row.get(total_opened_col) if total_opened_col else None)
        last_active = (row.get(last_active_col) or "") if last_active_col else ""

        tier = score_subscriber(
            open_rate=open_rate,
            click_rate=click_rate,
            total_opened=total_opened,
            last_active_date=last_active,
            reference_date=reference_date,
            thresholds=thresholds,
        )

        row["engagement_tier"] = tier
        scored_rows.append(row)

        tier_counts[tier] += 1
        tier_open_rates.setdefault(tier, []).append(open_rate)
        tier_click_rates.setdefault(tier, []).append(click_rate)

    # Close file if we opened one
    if isinstance(input_file, str) and input_file != "-":
        try:
            fh.close()  # type: ignore[possibly-undefined]
        except Exception:
            pass

    # Write output
    out_fields = headers + (["engagement_tier"] if "engagement_tier" not in headers else [])
    with open(output_path, "w", newline="", encoding="utf-8") as out_fh:
        writer = csv.DictWriter(out_fh, fieldnames=out_fields)
        writer.writeheader()
        for row in scored_rows:
            writer.writerow({k: row.get(k, "") for k in out_fields})

    # Compute stats
    stats: dict[str, Any] = {
        "total": len(scored_rows),
        "tiers": {},
    }
    for tier in ["super_fan", "active", "cooling", "inactive", "ghost"]:
        count = tier_counts.get(tier, 0)
        opens = tier_open_rates.get(tier, [])
        clicks = tier_click_rates.get(tier, [])
        avg_open = sum(opens) / len(opens) if opens else 0.0
        avg_click = sum(clicks) / len(clicks) if clicks else 0.0
        stats["tiers"][tier] = {
            "count": count,
            "pct": round(count / len(scored_rows) * 100, 1) if scored_rows else 0,
            "avg_open_rate": round(avg_open, 1),
            "avg_click_rate": round(avg_click, 1),
        }

    return stats


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Score subscriber engagement and assign tiers."
    )
    parser.add_argument(
        "input",
        nargs="?",
        default="-",
        help="Input CSV file (or '-' for stdin)",
    )
    parser.add_argument("--output", default="scored.csv", help="Output CSV with engagement_tier column")
    parser.add_argument("--config", default=None, help="YAML config file with custom thresholds")
    parser.add_argument(
        "--reference-date",
        default=None,
        help="Reference date for staleness calc (YYYY-MM-DD, default: today)",
    )
    args = parser.parse_args(argv)

    thresholds = load_thresholds(args.config)

    ref_date: Optional[datetime] = None
    if args.reference_date:
        ref_date = datetime.strptime(args.reference_date, "%Y-%m-%d")

    stats = score_csv(
        input_file=args.input,
        output_path=args.output,
        thresholds=thresholds,
        reference_date=ref_date,
    )

    print(f"Scored {stats['total']} subscribers -> {args.output}")
    print()
    print(f"  {'Tier':<15} {'Count':>6} {'Pct':>6} {'Avg Open':>10} {'Avg Click':>10}")
    print(f"  {'-'*15} {'-'*6} {'-'*6} {'-'*10} {'-'*10}")
    for tier in ["super_fan", "active", "cooling", "inactive", "ghost"]:
        t = stats["tiers"].get(tier, {})
        print(
            f"  {tier:<15} {t.get('count', 0):>6} {t.get('pct', 0):>5.1f}% "
            f"{t.get('avg_open_rate', 0):>9.1f}% {t.get('avg_click_rate', 0):>9.1f}%"
        )


if __name__ == "__main__":
    main()
