#!/usr/bin/env python3
"""
Parallel email verification with pluggable backends.

Verifies email addresses using a ThreadPoolExecutor and configurable providers.
Only "ok" / "valid" results are marked as verified (strict mode).

Providers:
  - DummyProvider:           returns "valid" for all (testing)
  - RegexProvider:           validates email format only (no API needed)
  - MillionVerifierProvider: real API integration (requires API key)

Usage:
    python3 email_verifier.py leads.csv --provider regex --workers 5

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import abc
import argparse
import csv
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import URLError

# ────────────────────────────────────────────────────────────────
# Types
# ────────────────────────────────────────────────────────────────

class VerifyStatus(Enum):
    VALID = "valid"
    INVALID = "invalid"
    CATCH_ALL = "catch_all"
    UNKNOWN = "unknown"
    ERROR = "error"


@dataclass
class VerifyResult:
    email: str
    status: VerifyStatus
    detail: str = ""

    @property
    def is_verified(self) -> bool:
        """Strict: only 'valid' counts as verified."""
        return self.status == VerifyStatus.VALID


# ────────────────────────────────────────────────────────────────
# Providers
# ────────────────────────────────────────────────────────────────

class VerificationProvider(abc.ABC):
    """Abstract interface for email verification backends."""

    @abc.abstractmethod
    def verify(self, email: str) -> VerifyResult:
        """Verify a single email address."""
        ...


class DummyProvider(VerificationProvider):
    """Returns 'valid' for all emails. Use for testing."""

    def verify(self, email: str) -> VerifyResult:
        return VerifyResult(email=email, status=VerifyStatus.VALID, detail="dummy")


class RegexProvider(VerificationProvider):
    """
    Validates email format only (no network calls).

    Checks:
      - Basic RFC-like pattern
      - No consecutive dots
      - Domain has at least one dot
      - TLD is 2+ chars
    """

    _PATTERN = re.compile(
        r"^[a-zA-Z0-9]"
        r"[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]*"
        r"@"
        r"[a-zA-Z0-9]"
        r"(?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
        r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*"
        r"\.[a-zA-Z]{2,}$"
    )

    def verify(self, email: str) -> VerifyResult:
        email = email.strip().lower()
        if not email:
            return VerifyResult(email=email, status=VerifyStatus.INVALID, detail="empty")
        if ".." in email:
            return VerifyResult(email=email, status=VerifyStatus.INVALID, detail="consecutive_dots")
        if self._PATTERN.match(email):
            return VerifyResult(email=email, status=VerifyStatus.VALID, detail="format_ok")
        return VerifyResult(email=email, status=VerifyStatus.INVALID, detail="bad_format")


class MillionVerifierProvider(VerificationProvider):
    """
    Real API integration with Million Verifier.

    Requires MILLION_VERIFIER_API_KEY environment variable or explicit key.
    API docs: https://www.millionverifier.com/api-reference
    """

    API_URL = "https://api.millionverifier.com/api/v3/"

    # Map MV result codes to our status enum
    _STATUS_MAP = {
        "ok": VerifyStatus.VALID,
        "catch_all": VerifyStatus.CATCH_ALL,
        "unknown": VerifyStatus.UNKNOWN,
        "invalid": VerifyStatus.INVALID,
        "disposable": VerifyStatus.INVALID,
        "role": VerifyStatus.VALID,  # role addresses are technically valid
    }

    def __init__(self, api_key: Optional[str] = None, rate_delay: float = 0.2) -> None:
        self._api_key = api_key or os.environ.get("MILLION_VERIFIER_API_KEY", "")
        if not self._api_key:
            raise ValueError(
                "MillionVerifierProvider requires an API key. "
                "Set MILLION_VERIFIER_API_KEY env var or pass api_key."
            )
        self._rate_delay = rate_delay

    def verify(self, email: str) -> VerifyResult:
        email = email.strip().lower()
        if not email:
            return VerifyResult(email=email, status=VerifyStatus.INVALID, detail="empty")

        params = urlencode({"api": self._api_key, "email": email})
        url = f"{self.API_URL}?{params}"

        try:
            req = Request(url, method="GET")
            req.add_header("Accept", "application/json")
            with urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))

            result_code = (body.get("result") or body.get("resultcode") or "unknown").lower()
            status = self._STATUS_MAP.get(result_code, VerifyStatus.UNKNOWN)
            detail = body.get("subresult", result_code)

            if self._rate_delay > 0:
                time.sleep(self._rate_delay)

            return VerifyResult(email=email, status=status, detail=str(detail))

        except (URLError, OSError, json.JSONDecodeError, KeyError) as exc:
            return VerifyResult(
                email=email,
                status=VerifyStatus.ERROR,
                detail=str(exc)[:200],
            )


# ────────────────────────────────────────────────────────────────
# CSV I/O
# ────────────────────────────────────────────────────────────────

_EMAIL_ALIASES = (
    "email", "email_address", "emailaddress", "e-mail", "work_email",
    "personal_email",
)


def _find_email_col(fieldnames: List[str]) -> Optional[str]:
    lower_map = {fn.strip().lower(): fn for fn in fieldnames}
    for alias in _EMAIL_ALIASES:
        if alias in lower_map:
            return lower_map[alias]
    return None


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
# Verification engine
# ────────────────────────────────────────────────────────────────

@dataclass
class VerificationStats:
    total: int = 0
    valid: int = 0
    invalid: int = 0
    catch_all: int = 0
    unknown: int = 0
    error: int = 0
    skipped_empty: int = 0

    def summary(self) -> str:
        lines = [
            "=== Email Verification Stats ===",
            f"  Total leads:      {self.total}",
            f"  Verified (valid): {self.valid}",
            f"  Invalid:          {self.invalid}",
            f"  Catch-all:        {self.catch_all}",
            f"  Unknown:          {self.unknown}",
            f"  Errors:           {self.error}",
            f"  Skipped (empty):  {self.skipped_empty}",
        ]
        if self.total > 0:
            pct = (self.valid / self.total) * 100
            lines.append(f"  Valid rate:       {pct:.1f}%")
        return "\n".join(lines)


def _verify_single(
    row_idx: int,
    email: str,
    provider: VerificationProvider,
) -> Tuple[int, VerifyResult]:
    """Worker function for thread pool."""
    result = provider.verify(email)
    return row_idx, result


def verify_emails(
    input_path: str,
    output_path: str = "verified.csv",
    provider: Optional[VerificationProvider] = None,
    workers: int = 5,
) -> VerificationStats:
    """
    Verify all emails in a CSV using the given provider.

    Adds email_status and email_verified columns to the output.
    """
    if provider is None:
        provider = RegexProvider()

    stats = VerificationStats()
    fieldnames, rows = _read_csv(input_path)
    stats.total = len(rows)

    email_col = _find_email_col(fieldnames)
    if email_col is None:
        print("WARNING: No email column found. Writing input unchanged.")
        _write_csv(output_path, fieldnames, rows)
        stats.skipped_empty = len(rows)
        return stats

    # Ensure output columns
    for col in ("email_status", "email_verified"):
        if col not in fieldnames:
            fieldnames.append(col)

    # Build work items: (row_index, email)
    work_items: List[Tuple[int, str]] = []
    for idx, row in enumerate(rows):
        email = (row.get(email_col) or "").strip()
        if email:
            work_items.append((idx, email))
        else:
            rows[idx]["email_status"] = "empty"
            rows[idx]["email_verified"] = "false"
            stats.skipped_empty += 1

    # Run verification in parallel
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(_verify_single, idx, email, provider): idx
            for idx, email in work_items
        }

        for future in as_completed(futures):
            row_idx, result = future.result()
            rows[row_idx]["email_status"] = result.status.value
            rows[row_idx]["email_verified"] = "true" if result.is_verified else "false"

            # Update stats
            if result.status == VerifyStatus.VALID:
                stats.valid += 1
            elif result.status == VerifyStatus.INVALID:
                stats.invalid += 1
            elif result.status == VerifyStatus.CATCH_ALL:
                stats.catch_all += 1
            elif result.status == VerifyStatus.UNKNOWN:
                stats.unknown += 1
            elif result.status == VerifyStatus.ERROR:
                stats.error += 1

    _write_csv(output_path, fieldnames, rows)
    return stats


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def _make_provider(name: str, api_key: Optional[str] = None, rate_delay: float = 0.2) -> VerificationProvider:
    name_lower = name.strip().lower()
    if name_lower == "dummy":
        return DummyProvider()
    if name_lower == "regex":
        return RegexProvider()
    if name_lower in ("mv", "millionverifier", "million_verifier"):
        return MillionVerifierProvider(api_key=api_key, rate_delay=rate_delay)
    raise ValueError(f"Unknown provider: {name}. Available: dummy, regex, millionverifier")


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Parallel email verification with pluggable backends."
    )
    parser.add_argument(
        "input_csv",
        help="Input CSV with an email column.",
    )
    parser.add_argument(
        "--provider",
        default="regex",
        help="Verification provider: dummy, regex, millionverifier (default: regex).",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="API key for paid providers (or set MILLION_VERIFIER_API_KEY env var).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=5,
        help="Number of parallel workers (default: 5).",
    )
    parser.add_argument(
        "--rate-delay",
        type=float,
        default=0.2,
        help="Delay in seconds between API calls per worker (default: 0.2).",
    )
    parser.add_argument(
        "--output",
        default="verified.csv",
        help="Output path (default: verified.csv).",
    )
    args = parser.parse_args(argv)

    provider = _make_provider(args.provider, api_key=args.api_key, rate_delay=args.rate_delay)

    stats = verify_emails(
        input_path=args.input_csv,
        output_path=args.output,
        provider=provider,
        workers=args.workers,
    )
    print(stats.summary())


if __name__ == "__main__":
    main()
