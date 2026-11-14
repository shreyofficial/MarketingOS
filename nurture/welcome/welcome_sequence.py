#!/usr/bin/env python3
"""
welcome_sequence.py -- Automated welcome email sequence with send-time optimization.

Reads a queue of new subscribers and sends emails at configured delays.
Uses prime/off-peak windowing to control batch sizes and spreading.

Features:
  - Configurable email sequence via YAML
  - Send-time optimization: prime window (9:30 AM - 4 PM) vs off-peak
  - Spread sends evenly across the run window (not burst)
  - State file (JSON) tracks sent emails to prevent double-sends
  - Abstract EmailSender interface with built-in providers

Usage:
    python3 welcome_sequence.py --config sequence.yaml --subscribers new_subscribers.csv
    python3 welcome_sequence.py --config sequence.yaml --subscribers new_subscribers.csv --sender console

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import abc
import argparse
import csv
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional, Sequence


# ────────────────────────────────────────────────────────────────
# Minimal YAML parser (stdlib only)
# ────────────────────────────────────────────────────────────────

def _parse_yaml(text: str) -> dict:
    """
    Parse a simple YAML document. Supports scalars, lists, nested dicts,
    and comments. Covers everything in sequence.yaml without PyYAML.
    """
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
        val_part = content[colon_pos + 1:].strip()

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

            first_content = lines[block_start][1]
            if first_content.startswith("- "):
                # It's a list of dicts or scalars
                lst = _yaml_parse_list(lines, block_start, block_end, child_indent)
                target[key] = lst
            else:
                child: dict = {}
                _yaml_block(lines, block_start, block_end, child)
                target[key] = child

            i = block_end


def _yaml_parse_list(
    lines: list[tuple[int, str]], start: int, end: int, base_indent: int,
) -> list:
    """Parse a YAML list (- item or - key: val blocks)."""
    result: list = []
    i = start
    while i < end:
        indent, content = lines[i]
        if not content.startswith("- "):
            i += 1
            continue

        item_text = content[2:].strip()

        # Check if it's a dict item (- key: val)
        if ":" in item_text:
            item_dict: dict = {}
            colon_pos = item_text.find(":")
            k = item_text[:colon_pos].strip()
            v = item_text[colon_pos + 1:].strip()
            if v:
                item_dict[k] = _yaml_scalar(v)
            else:
                item_dict[k] = ""

            # Collect child lines for this list item
            i += 1
            while i < end and not lines[i][1].startswith("- "):
                ci, cc = lines[i]
                child_colon = cc.find(":")
                if child_colon >= 0:
                    ck = cc[:child_colon].strip()
                    cv = cc[child_colon + 1:].strip()
                    item_dict[ck] = _yaml_scalar(cv) if cv else ""
                i += 1
            result.append(item_dict)
        else:
            # Simple scalar list item
            result.append(_yaml_scalar(item_text))
            i += 1

    return result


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
# Data types
# ────────────────────────────────────────────────────────────────

@dataclass
class EmailConfig:
    id: str
    delay_hours: int
    subject: str
    template: str  # path to template file


@dataclass
class SendWindowConfig:
    prime_start: str = "09:30"
    prime_end: str = "16:00"
    timezone_name: str = "America/New_York"
    prime_batch: int = 50
    offpeak_batch: int = 20


@dataclass
class SequenceConfig:
    emails: list[EmailConfig] = field(default_factory=list)
    send_window: SendWindowConfig = field(default_factory=SendWindowConfig)
    state_file: str = ".welcome_state.json"


@dataclass
class SendStats:
    sent: int = 0
    skipped: int = 0
    failed: int = 0
    already_sent: int = 0

    def summary(self) -> str:
        return (
            f"Welcome sequence run: "
            f"{self.sent} sent, "
            f"{self.skipped} skipped (not ready), "
            f"{self.already_sent} already sent, "
            f"{self.failed} failed"
        )


# ────────────────────────────────────────────────────────────────
# Abstract email sender interface
# ────────────────────────────────────────────────────────────────

class EmailSender(abc.ABC):
    """Abstract interface for sending emails."""

    @abc.abstractmethod
    def send(self, to: str, subject: str, body: str) -> bool:
        """Send an email. Returns True on success, False on failure."""
        ...


# ────────────────────────────────────────────────────────────────
# DummyProvider -- logs sends
# ────────────────────────────────────────────────────────────────

class DummyProvider(EmailSender):
    """Logs email sends to console. For testing."""

    def __init__(self) -> None:
        self.sent_log: list[dict] = []

    def send(self, to: str, subject: str, body: str) -> bool:
        self.sent_log.append({"to": to, "subject": subject})
        print(f"  [DUMMY] SEND: to={to} subject=\"{subject}\"")
        return True


# ────────────────────────────────────────────────────────────────
# ConsoleProvider -- prints full emails
# ────────────────────────────────────────────────────────────────

class ConsoleProvider(EmailSender):
    """Prints full email content to stdout."""

    def send(self, to: str, subject: str, body: str) -> bool:
        print("=" * 60)
        print(f"TO:      {to}")
        print(f"SUBJECT: {subject}")
        print("-" * 60)
        print(body)
        print("=" * 60)
        print()
        return True


# ────────────────────────────────────────────────────────────────
# Provider registry
# ────────────────────────────────────────────────────────────────

SENDER_PROVIDERS: dict[str, type[EmailSender]] = {
    "dummy": DummyProvider,
    "console": ConsoleProvider,
}


# ────────────────────────────────────────────────────────────────
# State management (prevents double-sends)
# ────────────────────────────────────────────────────────────────

class SendState:
    """
    Tracks which (email, sequence_id) pairs have already been sent.
    Persists to a JSON file.
    """

    def __init__(self, state_file: str) -> None:
        self.state_file = state_file
        self._sent: dict[str, dict[str, str]] = {}  # email -> {seq_id: timestamp}
        self._load()

    def _load(self) -> None:
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, encoding="utf-8") as fh:
                    self._sent = json.load(fh)
            except (json.JSONDecodeError, OSError):
                self._sent = {}

    def _save(self) -> None:
        with open(self.state_file, "w", encoding="utf-8") as fh:
            json.dump(self._sent, fh, indent=2)

    def was_sent(self, email: str, sequence_id: str) -> bool:
        return sequence_id in self._sent.get(email.lower(), {})

    def mark_sent(self, email: str, sequence_id: str) -> None:
        email = email.lower()
        if email not in self._sent:
            self._sent[email] = {}
        self._sent[email][sequence_id] = datetime.utcnow().isoformat()
        self._save()

    def get_subscriber_sent_at(self, email: str, sequence_id: str) -> Optional[str]:
        """Return the ISO timestamp when this sequence step was sent, or None."""
        return self._sent.get(email.lower(), {}).get(sequence_id)


# ────────────────────────────────────────────────────────────────
# Config loader
# ────────────────────────────────────────────────────────────────

def load_sequence_config(config_path: str) -> SequenceConfig:
    """Load sequence configuration from a YAML file."""
    with open(config_path, encoding="utf-8") as fh:
        raw = _parse_yaml(fh.read())

    emails_raw = raw.get("emails", [])
    emails: list[EmailConfig] = []
    for item in emails_raw:
        if isinstance(item, dict):
            emails.append(EmailConfig(
                id=str(item.get("id", "")),
                delay_hours=int(item.get("delay_hours", 0)),
                subject=str(item.get("subject", "")),
                template=str(item.get("template", "")),
            ))

    sw_raw = raw.get("send_window", {})
    send_window = SendWindowConfig(
        prime_start=str(sw_raw.get("prime_start", "09:30")),
        prime_end=str(sw_raw.get("prime_end", "16:00")),
        timezone_name=str(sw_raw.get("timezone", "America/New_York")),
        prime_batch=int(sw_raw.get("prime_batch", 50)),
        offpeak_batch=int(sw_raw.get("offpeak_batch", 20)),
    )

    state_file = str(raw.get("state_file", ".welcome_state.json"))

    return SequenceConfig(
        emails=emails,
        send_window=send_window,
        state_file=state_file,
    )


# ────────────────────────────────────────────────────────────────
# Template loading
# ────────────────────────────────────────────────────────────────

def load_template(template_path: str, config_dir: str) -> str:
    """Load an email template file, resolving relative to config dir."""
    if not os.path.isabs(template_path):
        template_path = os.path.join(config_dir, template_path)

    if not os.path.exists(template_path):
        return f"[Template not found: {template_path}]"

    with open(template_path, encoding="utf-8") as fh:
        return fh.read()


def render_template(template: str, subscriber: dict) -> str:
    """Replace merge variables in a template."""
    result = template
    result = result.replace("{{first_name}}", subscriber.get("first_name", ""))
    result = result.replace("{{last_name}}", subscriber.get("last_name", ""))
    result = result.replace("{{company}}", subscriber.get("company", ""))
    result = result.replace("{{email}}", subscriber.get("email", ""))
    result = result.replace("{{name}}", subscriber.get("name", subscriber.get("first_name", "")))
    return result


# ────────────────────────────────────────────────────────────────
# Send-time optimization
# ────────────────────────────────────────────────────────────────

def _parse_time(time_str: str) -> tuple[int, int]:
    """Parse HH:MM into (hour, minute)."""
    parts = time_str.strip().split(":")
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0


def is_prime_window(send_window: SendWindowConfig, now: Optional[datetime] = None) -> bool:
    """
    Check if the current time is within the prime send window.

    NOTE: Uses UTC offset estimation for the configured timezone.
    stdlib-only: we approximate common US timezones without pytz/zoneinfo.
    """
    if now is None:
        now = datetime.utcnow()

    # Approximate UTC offsets for common timezones (stdlib-only)
    tz_offsets: dict[str, int] = {
        "America/New_York": -4,    # EDT (summer) / -5 EST
        "America/Chicago": -5,     # CDT / -6 CST
        "America/Denver": -6,      # MDT / -7 MST
        "America/Los_Angeles": -7, # PDT / -8 PST
        "America/Phoenix": -7,     # no DST
        "UTC": 0,
        "Europe/London": 1,        # BST / 0 GMT
        "Europe/Berlin": 2,        # CEST / 1 CET
    }

    offset_hours = tz_offsets.get(send_window.timezone_name, -4)  # default EDT
    local_hour = (now.hour + offset_hours) % 24
    local_minute = now.minute

    prime_h, prime_m = _parse_time(send_window.prime_start)
    end_h, end_m = _parse_time(send_window.prime_end)

    local_minutes = local_hour * 60 + local_minute
    prime_start_min = prime_h * 60 + prime_m
    prime_end_min = end_h * 60 + end_m

    return prime_start_min <= local_minutes <= prime_end_min


def get_batch_size(send_window: SendWindowConfig, now: Optional[datetime] = None) -> int:
    """Return the appropriate batch size based on current time."""
    if is_prime_window(send_window, now):
        return send_window.prime_batch
    return send_window.offpeak_batch


# ────────────────────────────────────────────────────────────────
# Subscriber reader
# ────────────────────────────────────────────────────────────────

def _detect_column(headers: list[str], candidates: list[str]) -> Optional[str]:
    norm_map = {h.lower().strip().replace("_", "").replace(" ", ""): h for h in headers}
    for c in candidates:
        key = c.lower().replace("_", "").replace(" ", "")
        if key in norm_map:
            return norm_map[key]
    return None


def read_subscribers(csv_path: str) -> list[dict]:
    """Read subscribers from CSV, returning list of dicts."""
    subscribers: list[dict] = []
    with open(csv_path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []

        email_col = _detect_column(headers, ["email", "emailaddress", "mail"])
        name_col = _detect_column(headers, ["name", "fullname", "full_name"])
        first_col = _detect_column(headers, ["firstname", "first_name", "first"])
        last_col = _detect_column(headers, ["lastname", "last_name", "last"])
        company_col = _detect_column(headers, ["company", "companyname", "company_name", "organization"])
        subscribed_col = _detect_column(headers, [
            "subscribed_at", "subscribedat", "created_at", "createdat", "signup_date",
        ])

        if email_col is None:
            print("ERROR: Could not detect email column.", file=sys.stderr)
            sys.exit(1)

        for row in reader:
            email = (row.get(email_col) or "").strip()
            if not email:
                continue

            first_name = (row.get(first_col) or "").strip() if first_col else ""
            last_name = (row.get(last_col) or "").strip() if last_col else ""

            if name_col and not first_name:
                full = (row.get(name_col) or "").strip()
                parts = full.split(None, 1)
                if parts:
                    first_name = parts[0]
                    last_name = parts[1] if len(parts) > 1 else ""

            company = (row.get(company_col) or "").strip() if company_col else ""
            subscribed_at = (row.get(subscribed_col) or "").strip() if subscribed_col else ""

            subscribers.append({
                "email": email,
                "first_name": first_name,
                "last_name": last_name,
                "name": f"{first_name} {last_name}".strip(),
                "company": company,
                "subscribed_at": subscribed_at,
            })

    return subscribers


# ────────────────────────────────────────────────────────────────
# Sequence runner
# ────────────────────────────────────────────────────────────────

def run_sequence(
    config: SequenceConfig,
    subscribers: list[dict],
    sender: EmailSender,
    config_dir: str,
    now: Optional[datetime] = None,
) -> SendStats:
    """
    Execute the welcome sequence for all subscribers.

    For each subscriber and each email in the sequence:
      1. Check if already sent (state file)
      2. Check if enough time has passed since subscription
      3. Load template, render, send
      4. Mark as sent in state file
      5. Respect batch size limits and spread sends evenly
    """
    if now is None:
        now = datetime.utcnow()

    stats = SendStats()
    state = SendState(config.state_file)
    batch_size = get_batch_size(config.send_window, now)

    sends_this_run = 0

    # Compute inter-send delay to spread across a 10-minute window
    # (avoids burst-sending the entire batch at once)
    spread_window_seconds = 600  # 10 minutes
    inter_send_delay = spread_window_seconds / max(batch_size, 1)

    for sub in subscribers:
        email = sub["email"]

        for email_cfg in config.emails:
            # Already sent?
            if state.was_sent(email, email_cfg.id):
                stats.already_sent += 1
                continue

            # Check delay: for the first email in sequence, always ready.
            # For subsequent emails, check time since previous step was sent.
            if email_cfg.delay_hours > 0:
                # Find the previous step
                prev_step = None
                for ec in config.emails:
                    if ec.id == email_cfg.id:
                        break
                    prev_step = ec

                if prev_step is not None:
                    prev_sent_at = state.get_subscriber_sent_at(email, prev_step.id)
                    if prev_sent_at is None:
                        # Previous step hasn't been sent yet -- skip this one
                        stats.skipped += 1
                        continue
                    try:
                        prev_dt = datetime.fromisoformat(prev_sent_at)
                    except ValueError:
                        stats.skipped += 1
                        continue
                    elapsed_hours = (now - prev_dt).total_seconds() / 3600
                    if elapsed_hours < email_cfg.delay_hours:
                        stats.skipped += 1
                        continue

            # Batch limit check
            if sends_this_run >= batch_size:
                stats.skipped += 1
                continue

            # Load and render template
            template_raw = load_template(email_cfg.template, config_dir)
            body = render_template(template_raw, sub)
            subject = render_template(email_cfg.subject, sub)

            # Send
            try:
                success = sender.send(to=email, subject=subject, body=body)
                if success:
                    state.mark_sent(email, email_cfg.id)
                    stats.sent += 1
                    sends_this_run += 1

                    # Spread sends: small delay between each
                    if inter_send_delay > 0 and sends_this_run < batch_size:
                        time.sleep(min(inter_send_delay, 2.0))  # cap at 2s per send
                else:
                    stats.failed += 1
            except Exception as e:
                stats.failed += 1
                print(f"  ERROR sending to {email}: {e}", file=sys.stderr)

    return stats


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Run the welcome email sequence for new subscribers."
    )
    parser.add_argument("--config", required=True, help="Path to sequence.yaml config file")
    parser.add_argument("--subscribers", required=True, help="CSV file with new subscribers")
    parser.add_argument(
        "--sender", default="dummy",
        choices=list(SENDER_PROVIDERS),
        help="Email sender provider (default: dummy)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview what would be sent without sending")
    args = parser.parse_args(argv)

    config = load_sequence_config(args.config)
    subscribers = read_subscribers(args.subscribers)
    config_dir = os.path.dirname(os.path.abspath(args.config))

    if args.dry_run:
        sender: EmailSender = ConsoleProvider()
    else:
        sender_cls = SENDER_PROVIDERS.get(args.sender)
        if sender_cls is None:
            print(f"Unknown sender: {args.sender}", file=sys.stderr)
            sys.exit(1)
        sender = sender_cls()

    if not subscribers:
        print("No subscribers found in input file.")
        return

    if not config.emails:
        print("No emails configured in sequence config.")
        return

    print(f"Loaded {len(subscribers)} subscribers, {len(config.emails)} email steps")
    prime = is_prime_window(config.send_window)
    batch = get_batch_size(config.send_window)
    print(f"Window: {'PRIME' if prime else 'OFF-PEAK'}, batch size: {batch}")

    stats = run_sequence(
        config=config,
        subscribers=subscribers,
        sender=sender,
        config_dir=config_dir,
    )
    print(stats.summary())


if __name__ == "__main__":
    main()
