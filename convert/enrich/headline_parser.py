#!/usr/bin/env python3
"""
LinkedIn headline parser.

Extracts structured data (job title, company, raw parts) from messy LinkedIn
headlines. Handles 10+ separator patterns, strips emoji clusters, removes
credential suffixes from names.

Usage:
    python3 headline_parser.py "CEO @ Acme Corp || Investor"

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from typing import Dict, List, Optional, Sequence

# ────────────────────────────────────────────────────────────────
# Unicode / emoji helpers
# ────────────────────────────────────────────────────────────────

# Regex covering most emoji ranges (supplemental symbols, emoticons, dingbats,
# variation selectors, ZWJ, skin-tone modifiers, regional indicators, etc.)
_EMOJI_RE = re.compile(
    "["
    "\U0001F600-\U0001F64F"  # emoticons
    "\U0001F300-\U0001F5FF"  # misc symbols & pictographs
    "\U0001F680-\U0001F6FF"  # transport & map
    "\U0001F1E0-\U0001F1FF"  # flags (regional indicators)
    "\U00002702-\U000027B0"  # dingbats
    "\U000024C2-\U0001F251"  # enclosed chars
    "\U0001F900-\U0001F9FF"  # supplemental symbols
    "\U0001FA00-\U0001FA6F"  # chess symbols
    "\U0001FA70-\U0001FAFF"  # symbols extended-A
    "\U00002600-\U000026FF"  # misc symbols
    "\U0000FE00-\U0000FE0F"  # variation selectors
    "\U0000200D"             # ZWJ
    "\U00002B50"             # star
    "\U00002B55"             # circle
    "\U000023F0-\U000023FA"  # clocks
    "\U0000203C-\U00003299"  # misc
    "]+",
    flags=re.UNICODE,
)

# Unicode math styled letters (bold, italic, script, fraktur, etc.)
# These live in blocks U+1D400..U+1D7FF and U+1D800..U+1DFFF
_MATH_STYLED_RE = re.compile(r"[\U0001D400-\U0001D7FF]+")

# Common professional credentials to strip from names
_CREDENTIALS = (
    r"\b(?:PhD|Ph\.?D\.?|DBA|EdD|MD|JD|MBA|MPA|MPH|MSc|BSc|"
    r"CPA|CFA|CFP|CMA|CISSP|PMP|SHRM-CP|SHRM-SCP|"
    r"SPHR|PHR|CSM|CSPO|AWS|CCNA|CCNP|CCIE|"
    r"PE|RA|AIA|LEED|FAIA|Esq\.?|RN|BSN|"
    r"CDMP|CDP|CIPP|CIPM|CIPT|FRM|"
    r"Jr\.?|Sr\.?|III|IV|II)\b"
)
_CREDENTIALS_RE = re.compile(_CREDENTIALS, re.IGNORECASE)

# ────────────────────────────────────────────────────────────────
# Separator patterns (ordered by specificity)
# ────────────────────────────────────────────────────────────────

# We split on these in priority order. Each entry is (pattern, is_company_after).
_SEPARATORS: List[re.Pattern] = [
    re.compile(r"\s*\|\|\s*"),       # ||
    re.compile(r"\s*//\s*"),         # //
    re.compile(r"\s*\|\s*"),         # |
    re.compile(r"\s+@\s*|@(?=\S)"), # " @ " or "@" glued to next word
    re.compile(r"\s+at\s+", re.IGNORECASE),  # " at "
    re.compile(r"\s*\u2014\s*"),     # em dash
    re.compile(r"\s*\u2013\s*"),     # en dash
    re.compile(r"\s+-\s+"),          # spaced hyphen (not inside words)
    re.compile(r"\s*/\s+|\s+/\s*"), # spaced slash
]

# Patterns that strongly signal "title @ company"
_AT_PATTERN = re.compile(r"^(.+?)(?:\s+@\s*|@(?=\S))(.+)$")
_AT_WORD_PATTERN = re.compile(r"^(.+?)\s+at\s+(.+)$", re.IGNORECASE)

# ────────────────────────────────────────────────────────────────
# Core functions
# ────────────────────────────────────────────────────────────────

def strip_decorators(text: str) -> str:
    """Remove emoji clusters, math styled letters, and excessive symbols."""
    text = _EMOJI_RE.sub(" ", text)
    text = _MATH_STYLED_RE.sub("", text)
    # Remove stray unicode decorators (stars, arrows, bullets)
    text = re.sub(r"[^\S\n]*[\u2605\u2606\u2022\u25CF\u25CB\u279C\u27A4\u2192]+[^\S\n]*", " ", text)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_name(name: str) -> str:
    """
    Strip emoji, credentials, excess whitespace from a person's name.

    Examples:
        "John Smith, MBA, PMP"  -> "John Smith"
        "Dr. Jane Doe PhD"      -> "Dr. Jane Doe"
    """
    name = strip_decorators(name)
    # Remove credentials
    name = _CREDENTIALS_RE.sub("", name)
    # Remove trailing commas/dots/pipes left over
    name = re.sub(r"[,|.]+\s*$", "", name)
    name = re.sub(r"^\s*[,|.]+", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def _split_headline(headline: str) -> List[str]:
    """
    Split a headline into semantic parts using separator priority.

    Returns a list of stripped, non-empty parts.
    """
    # Try separators in order; use the first one that produces a split
    for sep_re in _SEPARATORS:
        parts = sep_re.split(headline)
        parts = [p.strip() for p in parts if p.strip()]
        if len(parts) > 1:
            return parts
    # Comma can separate title from company if there are exactly 2 parts
    # and neither part looks like a list
    comma_parts = [p.strip() for p in headline.split(",") if p.strip()]
    if len(comma_parts) == 2:
        return comma_parts
    return [headline.strip()] if headline.strip() else []


def _looks_like_company(text: str) -> bool:
    """Heuristic: does this text look more like a company than a title?"""
    company_signals = (
        r"\b(?:Inc|LLC|Ltd|Corp|Co|Group|Partners|Capital|Ventures|Labs|"
        r"Studio|Studios|Agency|Consulting|Solutions|Technologies|Tech|"
        r"Media|Health|AI|Software|Global|International)\b"
    )
    return bool(re.search(company_signals, text, re.IGNORECASE))


def _looks_like_title(text: str) -> bool:
    """Heuristic: does this text look like a job title?"""
    title_signals = (
        r"\b(?:CEO|CTO|COO|CFO|CMO|CPO|CRO|CIO|CHRO|VP|SVP|EVP|"
        r"President|Director|Manager|Lead|Head|Chief|Founder|"
        r"Co-Founder|Partner|Principal|Engineer|Developer|Designer|"
        r"Analyst|Consultant|Advisor|Strategist|Specialist|"
        r"Associate|Coordinator|Executive|Officer)\b"
    )
    return bool(re.search(title_signals, text, re.IGNORECASE))


def parse_headline(headline: str) -> Dict[str, Optional[str]]:
    """
    Parse a LinkedIn headline into structured components.

    Returns:
        {
            "job_title": str or None,
            "company": str or None,
            "raw_parts": list of str,
        }
    """
    if not headline:
        return {"job_title": None, "company": None, "raw_parts": []}

    cleaned = strip_decorators(headline)

    # Try explicit @ or "at" patterns first — these are unambiguous
    m = _AT_PATTERN.match(cleaned)
    if m:
        title = m.group(1).strip()
        company = m.group(2).strip()
        # Company part might have further separators (e.g. "Acme || Investor")
        company_parts = _split_headline(company)
        return {
            "job_title": title or None,
            "company": company_parts[0] if company_parts else company or None,
            "raw_parts": [title] + company_parts,
        }

    m = _AT_WORD_PATTERN.match(cleaned)
    if m:
        title = m.group(1).strip()
        company = m.group(2).strip()
        company_parts = _split_headline(company)
        return {
            "job_title": title or None,
            "company": company_parts[0] if company_parts else company or None,
            "raw_parts": [title] + company_parts,
        }

    # General split
    parts = _split_headline(cleaned)
    if not parts:
        return {"job_title": None, "company": None, "raw_parts": []}

    if len(parts) == 1:
        # Single chunk — try to determine if it's a title or company
        text = parts[0]
        if _looks_like_title(text):
            return {"job_title": text, "company": None, "raw_parts": parts}
        if _looks_like_company(text):
            return {"job_title": None, "company": text, "raw_parts": parts}
        return {"job_title": text, "company": None, "raw_parts": parts}

    # Two or more parts: first is likely title, determine which is company
    title = parts[0]
    company: Optional[str] = None

    for part in parts[1:]:
        if _looks_like_company(part) and company is None:
            company = part
            break

    # If no company signal found, assume second part is company
    if company is None:
        company = parts[1]

    return {
        "job_title": title or None,
        "company": company or None,
        "raw_parts": parts,
    }


def extract_company(headline: str) -> Optional[str]:
    """Extract just the company name from a headline."""
    return parse_headline(headline).get("company")


def extract_title(headline: str) -> Optional[str]:
    """Extract just the job title from a headline."""
    return parse_headline(headline).get("job_title")


# ────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────

def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Parse a LinkedIn headline into structured fields."
    )
    parser.add_argument(
        "headline",
        nargs="?",
        default=None,
        help="Headline string to parse.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output as JSON.",
    )
    args = parser.parse_args(argv)

    if args.headline is None:
        # Interactive mode: read from stdin
        print("Enter headlines (one per line, Ctrl-D to stop):")
        import sys
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            result = parse_headline(line)
            if args.json:
                print(json.dumps(result, ensure_ascii=False))
            else:
                print(f"  Input:    {line}")
                print(f"  Title:    {result['job_title']}")
                print(f"  Company:  {result['company']}")
                print(f"  Parts:    {result['raw_parts']}")
                print()
    else:
        result = parse_headline(args.headline)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"Input:    {args.headline}")
            print(f"Title:    {result['job_title']}")
            print(f"Company:  {result['company']}")
            print(f"Parts:    {result['raw_parts']}")

    # Also demo clean_name if headline looks like a name
    if args.headline and ("," in args.headline or _CREDENTIALS_RE.search(args.headline)):
        print(f"\nclean_name: {clean_name(args.headline)}")


if __name__ == "__main__":
    main()
