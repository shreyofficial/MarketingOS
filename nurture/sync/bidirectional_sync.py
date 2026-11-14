#!/usr/bin/env python3
"""
bidirectional_sync.py -- DB-to-newsletter platform bidirectional sync.

Pulls subscriber data from the newsletter platform (engagement stats, tags,
status) and pushes enrichment data from a local database to the platform
(name, company, custom fields).

Built-in implementations:
  - CsvDatabase     -- reads/writes a CSV file as the local database
  - DummyNewsletter -- mock newsletter platform with synthetic engagement data

Usage:
    python3 bidirectional_sync.py --db subscribers.csv --provider dummy --direction both
    python3 bidirectional_sync.py --db subscribers.csv --provider dummy --direction pull
    python3 bidirectional_sync.py --db subscribers.csv --provider dummy --direction push

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import abc
import argparse
import csv
import hashlib
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence


# ────────────────────────────────────────────────────────────────
# Data types
# ────────────────────────────────────────────────────────────────

@dataclass
class SubscriberRecord:
    """Unified subscriber record for syncing between DB and platform."""
    email: str
    first_name: str = ""
    last_name: str = ""
    company: str = ""
    status: str = ""       # e.g. "active", "inactive", "unsubscribed"
    tags: list[str] = field(default_factory=list)
    open_rate: float = 0.0
    click_rate: float = 0.0
    total_sent: int = 0
    total_opened: int = 0
    total_clicked: int = 0
    last_active_date: str = ""
    custom_fields: dict[str, str] = field(default_factory=dict)


@dataclass
class SyncStats:
    pulled: int = 0
    pushed: int = 0
    pull_failed: int = 0
    push_failed: int = 0
    unchanged: int = 0

    def summary(self) -> str:
        return (
            f"Sync complete: "
            f"{self.pulled} pulled from platform, "
            f"{self.pushed} pushed to platform, "
            f"{self.pull_failed} pull failures, "
            f"{self.push_failed} push failures, "
            f"{self.unchanged} unchanged"
        )


# ────────────────────────────────────────────────────────────────
# Abstract database interface
# ────────────────────────────────────────────────────────────────

class SubscriberDatabase(abc.ABC):
    """Abstract local subscriber database."""

    @abc.abstractmethod
    def get_all(self) -> list[SubscriberRecord]:
        """Retrieve all subscribers from the local database."""
        ...

    @abc.abstractmethod
    def upsert(self, record: SubscriberRecord) -> bool:
        """Insert or update a subscriber record. Returns True on success."""
        ...

    @abc.abstractmethod
    def get_by_email(self, email: str) -> Optional[SubscriberRecord]:
        """Look up a single subscriber by email."""
        ...


# ────────────────────────────────────────────────────────────────
# Abstract newsletter platform interface
# ────────────────────────────────────────────────────────────────

class NewsletterPlatform(abc.ABC):
    """Abstract newsletter platform for syncing."""

    @abc.abstractmethod
    def pull_subscribers(self) -> list[SubscriberRecord]:
        """Pull all subscriber data from the platform."""
        ...

    @abc.abstractmethod
    def push_subscriber(self, record: SubscriberRecord) -> bool:
        """Push enrichment data for a subscriber to the platform."""
        ...


# ────────────────────────────────────────────────────────────────
# CsvDatabase -- reads/writes a CSV as the local DB
# ────────────────────────────────────────────────────────────────

_CSV_FIELDS = [
    "email", "first_name", "last_name", "company", "status",
    "tags", "open_rate", "click_rate", "total_sent", "total_opened",
    "total_clicked", "last_active_date",
]


class CsvDatabase(SubscriberDatabase):
    """Uses a CSV file as a simple subscriber database."""

    def __init__(self, csv_path: str) -> None:
        self.csv_path = csv_path
        self._records: dict[str, SubscriberRecord] = {}
        self._load()

    def _load(self) -> None:
        """Load records from CSV into memory."""
        if not os.path.exists(self.csv_path):
            return

        with open(self.csv_path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                email = (row.get("email") or "").strip().lower()
                if not email:
                    continue

                tags_raw = (row.get("tags") or "").strip()
                tags = [t.strip() for t in tags_raw.split(";") if t.strip()] if tags_raw else []

                rec = SubscriberRecord(
                    email=email,
                    first_name=(row.get("first_name") or "").strip(),
                    last_name=(row.get("last_name") or "").strip(),
                    company=(row.get("company") or "").strip(),
                    status=(row.get("status") or "").strip(),
                    tags=tags,
                    open_rate=_safe_float(row.get("open_rate")),
                    click_rate=_safe_float(row.get("click_rate")),
                    total_sent=_safe_int(row.get("total_sent")),
                    total_opened=_safe_int(row.get("total_opened")),
                    total_clicked=_safe_int(row.get("total_clicked")),
                    last_active_date=(row.get("last_active_date") or "").strip(),
                )
                self._records[email] = rec

    def _save(self) -> None:
        """Flush all records back to CSV."""
        with open(self.csv_path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=_CSV_FIELDS)
            writer.writeheader()
            for rec in self._records.values():
                writer.writerow({
                    "email": rec.email,
                    "first_name": rec.first_name,
                    "last_name": rec.last_name,
                    "company": rec.company,
                    "status": rec.status,
                    "tags": ";".join(rec.tags),
                    "open_rate": f"{rec.open_rate:.1f}",
                    "click_rate": f"{rec.click_rate:.1f}",
                    "total_sent": rec.total_sent,
                    "total_opened": rec.total_opened,
                    "total_clicked": rec.total_clicked,
                    "last_active_date": rec.last_active_date,
                })

    def get_all(self) -> list[SubscriberRecord]:
        return list(self._records.values())

    def upsert(self, record: SubscriberRecord) -> bool:
        email = record.email.lower().strip()
        self._records[email] = record
        self._save()
        return True

    def get_by_email(self, email: str) -> Optional[SubscriberRecord]:
        return self._records.get(email.lower().strip())


# ────────────────────────────────────────────────────────────────
# DummyNewsletter -- mock platform with synthetic engagement
# ────────────────────────────────────────────────────────────────

class DummyNewsletter(NewsletterPlatform):
    """
    Mock newsletter platform that generates synthetic engagement data.
    Uses deterministic hashing so the same email always gets the same stats.
    """

    def __init__(self, seed_emails: Optional[list[str]] = None) -> None:
        self._emails = seed_emails or []
        self._pushed: dict[str, SubscriberRecord] = {}

    def pull_subscribers(self) -> list[SubscriberRecord]:
        records: list[SubscriberRecord] = []
        for email in self._emails:
            records.append(self._generate_engagement(email))
        return records

    def push_subscriber(self, record: SubscriberRecord) -> bool:
        self._pushed[record.email.lower()] = record
        print(f"  [DUMMY] PUSH: {record.email} (name={record.first_name} {record.last_name}, company={record.company})")
        return True

    def _generate_engagement(self, email: str) -> SubscriberRecord:
        """Generate deterministic synthetic engagement for an email."""
        h = int(hashlib.md5(email.encode()).hexdigest(), 16)

        total_sent = 10 + (h % 40)
        open_pct = (h % 100) / 100.0
        total_opened = int(total_sent * open_pct)
        click_pct = (open_pct * ((h >> 8) % 50)) / 100.0
        total_clicked = int(total_opened * click_pct)

        open_rate = (total_opened / total_sent * 100) if total_sent > 0 else 0.0
        click_rate = (total_clicked / total_sent * 100) if total_sent > 0 else 0.0

        # Synthetic last active date based on hash
        days_ago = h % 90
        from datetime import datetime, timedelta
        last_active = (datetime(2026, 4, 11) - timedelta(days=days_ago)).strftime("%Y-%m-%d")

        status = "active" if (h % 10) < 8 else "inactive"

        return SubscriberRecord(
            email=email,
            status=status,
            open_rate=round(open_rate, 1),
            click_rate=round(click_rate, 1),
            total_sent=total_sent,
            total_opened=total_opened,
            total_clicked=total_clicked,
            last_active_date=last_active,
        )


# ────────────────────────────────────────────────────────────────
# Engagement metric computation
# ────────────────────────────────────────────────────────────────

def compute_engagement(record: SubscriberRecord) -> SubscriberRecord:
    """
    Recompute derived engagement metrics from raw counts.
    Updates open_rate and click_rate in place from total_* fields.
    """
    if record.total_sent > 0:
        record.open_rate = round(record.total_opened / record.total_sent * 100, 1)
        record.click_rate = round(record.total_clicked / record.total_sent * 100, 1)
    else:
        record.open_rate = 0.0
        record.click_rate = 0.0
    return record


# ────────────────────────────────────────────────────────────────
# Sync engine
# ────────────────────────────────────────────────────────────────

def sync(
    db: SubscriberDatabase,
    platform: NewsletterPlatform,
    direction: str = "both",
) -> SyncStats:
    """
    Run bidirectional sync between local DB and newsletter platform.

    direction: "pull" | "push" | "both"
      - pull: platform -> local DB (engagement stats, tags, status)
      - push: local DB -> platform (enrichment data: name, company)
      - both: pull first, then push
    """
    stats = SyncStats()

    # --- PULL: platform -> DB ---
    if direction in ("pull", "both"):
        print("Pulling subscriber data from platform...")
        try:
            platform_records = platform.pull_subscribers()
        except Exception as e:
            print(f"  ERROR pulling from platform: {e}", file=sys.stderr)
            platform_records = []

        for prec in platform_records:
            try:
                existing = db.get_by_email(prec.email)
                if existing:
                    # Merge: platform engagement data INTO existing local record
                    existing.status = prec.status or existing.status
                    existing.open_rate = prec.open_rate
                    existing.click_rate = prec.click_rate
                    existing.total_sent = prec.total_sent
                    existing.total_opened = prec.total_opened
                    existing.total_clicked = prec.total_clicked
                    existing.last_active_date = prec.last_active_date or existing.last_active_date
                    # Merge tags (union)
                    merged_tags = list(set(existing.tags + prec.tags))
                    existing.tags = sorted(merged_tags)
                    # Recompute engagement
                    compute_engagement(existing)
                    db.upsert(existing)
                else:
                    # New subscriber from platform -- insert
                    compute_engagement(prec)
                    db.upsert(prec)
                stats.pulled += 1
            except Exception as e:
                stats.pull_failed += 1
                print(f"  FAIL pulling {prec.email}: {e}", file=sys.stderr)

    # --- PUSH: DB -> platform ---
    if direction in ("push", "both"):
        print("Pushing enrichment data to platform...")
        all_records = db.get_all()

        for rec in all_records:
            # Only push if we have enrichment data worth sending
            has_enrichment = bool(rec.first_name or rec.last_name or rec.company)
            if not has_enrichment:
                stats.unchanged += 1
                continue

            try:
                if platform.push_subscriber(rec):
                    stats.pushed += 1
                else:
                    stats.push_failed += 1
            except Exception as e:
                stats.push_failed += 1
                print(f"  FAIL pushing {rec.email}: {e}", file=sys.stderr)

    return stats


# ────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────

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
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Bidirectional subscriber sync between local DB and newsletter platform."
    )
    parser.add_argument("--db", required=True, help="Path to CSV database file")
    parser.add_argument(
        "--provider", default="dummy",
        choices=["dummy"],
        help="Newsletter platform provider (default: dummy)",
    )
    parser.add_argument(
        "--direction", default="both",
        choices=["pull", "push", "both"],
        help="Sync direction (default: both)",
    )
    args = parser.parse_args(argv)

    # Initialize database
    db = CsvDatabase(args.db)

    # Initialize platform
    if args.provider == "dummy":
        # Seed the dummy platform with emails from the DB
        all_emails = [r.email for r in db.get_all()]
        platform: NewsletterPlatform = DummyNewsletter(seed_emails=all_emails)
    else:
        print(f"Unknown provider: {args.provider}", file=sys.stderr)
        sys.exit(1)

    print(f"Syncing with direction={args.direction}, provider={args.provider}")
    stats = sync(db=db, platform=platform, direction=args.direction)
    print(stats.summary())


if __name__ == "__main__":
    main()
