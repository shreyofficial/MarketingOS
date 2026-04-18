#!/usr/bin/env python3
"""
bulk_import.py -- Bulk subscriber import with batching and parallel tagging.

Takes a CSV of subscribers (email required, name/tags optional), batches the
imports through a pluggable NewsletterProvider, and assigns tags in parallel
via ThreadPoolExecutor.

Built-in providers:
  - DummyProvider  -- logs actions to console (testing)
  - CsvProvider    -- writes imported subscribers to a CSV file
  - BeehiivProvider -- real Beehiiv API integration (requires API key)

Usage:
    python3 bulk_import.py subscribers.csv --provider csv --tags "source:website,campaign:q2"
    python3 bulk_import.py subscribers.csv --provider dummy --batch-size 100
    python3 bulk_import.py subscribers.csv --provider beehiiv --tags "source:import"

Built by Sendora AI -- sendora.ai
"""

from __future__ import annotations

import abc
import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence


# ────────────────────────────────────────────────────────────────
# Data types
# ────────────────────────────────────────────────────────────────

@dataclass
class Subscriber:
    email: str
    first_name: str = ""
    last_name: str = ""
    tags: list[str] = field(default_factory=list)
    custom_fields: dict[str, str] = field(default_factory=dict)


@dataclass
class ImportStats:
    imported: int = 0
    failed: int = 0
    skipped: int = 0
    tagged: int = 0
    tag_failed: int = 0

    def summary(self) -> str:
        return (
            f"Import complete: "
            f"{self.imported} imported, "
            f"{self.skipped} skipped (already exists), "
            f"{self.failed} failed, "
            f"{self.tagged} tagged, "
            f"{self.tag_failed} tag failures"
        )


# ────────────────────────────────────────────────────────────────
# Abstract provider interface
# ────────────────────────────────────────────────────────────────

class NewsletterProvider(abc.ABC):
    """Abstract newsletter platform provider."""

    @abc.abstractmethod
    def create_subscriber(self, sub: Subscriber) -> str:
        """
        Create a subscriber. Returns:
          "created"  -- new subscriber added
          "exists"   -- subscriber already existed (skip)
        Raises Exception on failure.
        """
        ...

    @abc.abstractmethod
    def tag_subscriber(self, email: str, tag: str) -> bool:
        """Add a tag to a subscriber. Returns True on success."""
        ...

    @abc.abstractmethod
    def get_subscriber(self, email: str) -> Optional[dict]:
        """Look up a subscriber by email. Returns dict or None."""
        ...


# ────────────────────────────────────────────────────────────────
# DummyProvider — logs to console
# ────────────────────────────────────────────────────────────────

class DummyProvider(NewsletterProvider):
    """Logs all actions to console. For testing and dry runs."""

    def __init__(self) -> None:
        self._store: dict[str, Subscriber] = {}

    def create_subscriber(self, sub: Subscriber) -> str:
        if sub.email in self._store:
            print(f"  [DUMMY] SKIP (exists): {sub.email}")
            return "exists"
        self._store[sub.email] = sub
        print(f"  [DUMMY] CREATE: {sub.email} ({sub.first_name} {sub.last_name})")
        return "created"

    def tag_subscriber(self, email: str, tag: str) -> bool:
        print(f"  [DUMMY] TAG: {email} -> {tag}")
        return True

    def get_subscriber(self, email: str) -> Optional[dict]:
        sub = self._store.get(email)
        if sub is None:
            return None
        return {"email": sub.email, "first_name": sub.first_name, "last_name": sub.last_name}


# ────────────────────────────────────────────────────────────────
# CsvProvider — outputs to a CSV file
# ────────────────────────────────────────────────────────────────

class CsvProvider(NewsletterProvider):
    """Writes imported subscribers to a CSV file. No API needed."""

    def __init__(self, output_path: str = "imported_subscribers.csv") -> None:
        self.output_path = output_path
        self._seen: set[str] = set()
        self._rows: list[dict] = []
        self._tags: dict[str, list[str]] = {}  # email -> [tags]

    def create_subscriber(self, sub: Subscriber) -> str:
        email = sub.email.lower().strip()
        if email in self._seen:
            return "exists"
        self._seen.add(email)
        self._rows.append({
            "email": email,
            "first_name": sub.first_name,
            "last_name": sub.last_name,
        })
        return "created"

    def tag_subscriber(self, email: str, tag: str) -> bool:
        email = email.lower().strip()
        self._tags.setdefault(email, []).append(tag)
        return True

    def get_subscriber(self, email: str) -> Optional[dict]:
        email = email.lower().strip()
        for row in self._rows:
            if row["email"] == email:
                return dict(row)
        return None

    def flush(self) -> str:
        """Write accumulated data to CSV. Returns the output path."""
        fieldnames = ["email", "first_name", "last_name", "tags"]
        with open(self.output_path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for row in self._rows:
                email = row["email"]
                tags = self._tags.get(email, [])
                writer.writerow({
                    **row,
                    "tags": ";".join(tags),
                })
        return self.output_path


# ────────────────────────────────────────────────────────────────
# BeehiivProvider — real Beehiiv API integration
# ────────────────────────────────────────────────────────────────

class BeehiivProvider(NewsletterProvider):
    """
    Real Beehiiv API integration.

    Requires environment variables:
      BEEHIIV_API_KEY
      BEEHIIV_PUBLICATION_ID
    """

    BASE_URL = "https://api.beehiiv.com/v2"

    def __init__(
        self,
        api_key: Optional[str] = None,
        publication_id: Optional[str] = None,
        rate_limit_delay: float = 0.2,
    ) -> None:
        self.api_key = api_key or os.environ.get("BEEHIIV_API_KEY", "")
        self.publication_id = publication_id or os.environ.get("BEEHIIV_PUBLICATION_ID", "")
        self.rate_limit_delay = rate_limit_delay

        if not self.api_key:
            raise ValueError("BEEHIIV_API_KEY is required (set env var or pass api_key)")
        if not self.publication_id:
            raise ValueError("BEEHIIV_PUBLICATION_ID is required (set env var or pass publication_id)")

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[dict] = None,
    ) -> dict:
        """Make an authenticated API request to Beehiiv."""
        url = f"{self.BASE_URL}/publications/{self.publication_id}{path}"
        data = json.dumps(body).encode("utf-8") if body else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Beehiiv API {e.code}: {error_body}") from e
        finally:
            time.sleep(self.rate_limit_delay)

    def create_subscriber(self, sub: Subscriber) -> str:
        body: dict[str, Any] = {
            "email": sub.email,
            "reactivate_existing": False,
            "send_welcome_email": False,
        }
        if sub.first_name:
            body["custom_fields"] = [{"name": "first_name", "value": sub.first_name}]

        try:
            result = self._request("POST", "/subscriptions", body)
            status = result.get("data", {}).get("status", "")
            if status == "active":
                return "created"
            return "exists"
        except RuntimeError as e:
            if "already" in str(e).lower() or "409" in str(e):
                return "exists"
            raise

    def tag_subscriber(self, email: str, tag: str) -> bool:
        # Beehiiv uses POST /subscriptions with tags on create,
        # or PATCH to add tags. We use a simplified approach.
        try:
            # Look up subscriber ID first
            sub_data = self.get_subscriber(email)
            if sub_data is None:
                return False
            sub_id = sub_data.get("id", "")
            if not sub_id:
                return False

            self._request("POST", f"/subscriptions/{sub_id}/tags", {"tags": [tag]})
            return True
        except Exception:
            return False

    def get_subscriber(self, email: str) -> Optional[dict]:
        try:
            result = self._request("GET", f"/subscriptions?email={email}")
            data_list = result.get("data", [])
            if data_list:
                return data_list[0]
            return None
        except Exception:
            return None


# ────────────────────────────────────────────────────────────────
# Provider registry
# ────────────────────────────────────────────────────────────────

PROVIDERS: dict[str, type[NewsletterProvider]] = {
    "dummy": DummyProvider,
    "csv": CsvProvider,
    "beehiiv": BeehiivProvider,
}


def get_provider(name: str, **kwargs) -> NewsletterProvider:
    cls = PROVIDERS.get(name.lower())
    if cls is None:
        raise ValueError(f"Unknown provider '{name}'. Available: {list(PROVIDERS)}")
    return cls(**kwargs)


# ────────────────────────────────────────────────────────────────
# CSV reader helpers
# ────────────────────────────────────────────────────────────────

def _detect_column(headers: list[str], candidates: list[str]) -> Optional[str]:
    """Find the first header matching any candidate (case-insensitive, stripped)."""
    norm_map = {h.lower().strip().replace("_", "").replace(" ", ""): h for h in headers}
    for c in candidates:
        key = c.lower().replace("_", "").replace(" ", "")
        if key in norm_map:
            return norm_map[key]
    return None


def _read_subscribers(
    csv_path: str,
    extra_tags: list[str],
) -> list[Subscriber]:
    """Read subscribers from a CSV file."""
    subscribers: list[Subscriber] = []

    with open(csv_path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []

        email_col = _detect_column(headers, ["email", "emailaddress", "email_address", "mail"])
        name_col = _detect_column(headers, ["name", "fullname", "full_name"])
        first_col = _detect_column(headers, ["firstname", "first_name", "first"])
        last_col = _detect_column(headers, ["lastname", "last_name", "last"])
        tags_col = _detect_column(headers, ["tags", "tag"])

        if email_col is None:
            print("ERROR: Could not detect email column.", file=sys.stderr)
            sys.exit(1)

        for row in reader:
            email = (row.get(email_col) or "").strip()
            if not email:
                continue

            first_name = ""
            last_name = ""

            if first_col:
                first_name = (row.get(first_col) or "").strip()
            if last_col:
                last_name = (row.get(last_col) or "").strip()

            # Fallback: split full name
            if name_col and not first_name:
                full = (row.get(name_col) or "").strip()
                parts = full.split(None, 1)
                if parts:
                    first_name = parts[0]
                    last_name = parts[1] if len(parts) > 1 else ""

            # Tags from CSV column + extra tags from CLI
            row_tags = []
            if tags_col:
                raw = (row.get(tags_col) or "").strip()
                if raw:
                    row_tags = [t.strip() for t in raw.replace(";", ",").split(",") if t.strip()]
            all_tags = row_tags + extra_tags

            subscribers.append(Subscriber(
                email=email,
                first_name=first_name,
                last_name=last_name,
                tags=all_tags,
            ))

    return subscribers


# ────────────────────────────────────────────────────────────────
# Import engine
# ────────────────────────────────────────────────────────────────

def run_import(
    subscribers: list[Subscriber],
    provider: NewsletterProvider,
    batch_size: int = 200,
    tag_workers: int = 4,
    rate_limit_delay: float = 0.0,
) -> ImportStats:
    """
    Import subscribers in batches, then assign tags in parallel.
    """
    stats = ImportStats()
    total = len(subscribers)

    # Phase 1: batched import
    for batch_start in range(0, total, batch_size):
        batch_end = min(batch_start + batch_size, total)
        batch = subscribers[batch_start:batch_end]
        print(f"Importing batch {batch_start + 1}-{batch_end} of {total}...")

        for sub in batch:
            try:
                result = provider.create_subscriber(sub)
                if result == "created":
                    stats.imported += 1
                elif result == "exists":
                    stats.skipped += 1
                else:
                    stats.imported += 1
            except Exception as e:
                stats.failed += 1
                print(f"  FAIL: {sub.email} -- {e}", file=sys.stderr)

            if rate_limit_delay > 0:
                time.sleep(rate_limit_delay)

    # Phase 2: parallel tag assignment
    tag_jobs: list[tuple[str, str]] = []
    for sub in subscribers:
        for tag in sub.tags:
            tag_jobs.append((sub.email, tag))

    if tag_jobs:
        print(f"Assigning {len(tag_jobs)} tags across {tag_workers} workers...")

        def _tag_one(job: tuple[str, str]) -> bool:
            email, tag = job
            try:
                return provider.tag_subscriber(email, tag)
            except Exception:
                return False

        with ThreadPoolExecutor(max_workers=tag_workers) as pool:
            futures = {pool.submit(_tag_one, job): job for job in tag_jobs}
            for future in as_completed(futures):
                if future.result():
                    stats.tagged += 1
                else:
                    stats.tag_failed += 1

    # Flush if provider supports it (CsvProvider)
    if hasattr(provider, "flush"):
        path = provider.flush()  # type: ignore[attr-defined]
        print(f"Output written to: {path}")

    return stats


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Bulk import subscribers into a newsletter platform."
    )
    parser.add_argument("input", help="CSV file with subscriber data")
    parser.add_argument(
        "--provider", default="dummy",
        choices=list(PROVIDERS),
        help="Newsletter provider (default: dummy)",
    )
    parser.add_argument(
        "--tags", default="",
        help='Comma-separated tags to apply to all subscribers (e.g. "source:website,campaign:q2")',
    )
    parser.add_argument("--batch-size", type=int, default=200, help="Batch size (default: 200)")
    parser.add_argument("--tag-workers", type=int, default=4, help="Parallel tag workers (default: 4)")
    parser.add_argument("--rate-limit", type=float, default=0.0, help="Delay between API calls in seconds")
    parser.add_argument("--output", default="imported_subscribers.csv", help="Output path for CSV provider")
    args = parser.parse_args(argv)

    extra_tags = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else []

    # Build provider
    provider_kwargs: dict[str, Any] = {}
    if args.provider == "csv":
        provider_kwargs["output_path"] = args.output

    provider = get_provider(args.provider, **provider_kwargs)
    subscribers = _read_subscribers(args.input, extra_tags)

    if not subscribers:
        print("No subscribers found in input file.")
        return

    print(f"Loaded {len(subscribers)} subscribers from {args.input}")
    stats = run_import(
        subscribers=subscribers,
        provider=provider,
        batch_size=args.batch_size,
        tag_workers=args.tag_workers,
        rate_limit_delay=args.rate_limit,
    )
    print(stats.summary())


if __name__ == "__main__":
    main()
