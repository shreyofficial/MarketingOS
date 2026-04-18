#!/usr/bin/env python3
"""
normalize_csv.py — Universal B2B lead CSV normalizer.

Takes any lead CSV (from LinkedIn, Apollo, Instantly, Phantombuster, custom exports,
etc.) and outputs a clean, standardized CSV with consistent column names.

How it works:
  1. Detects encoding and handles BOM automatically
  2. Sniffs CSV dialect (delimiter, quoting)
  3. Maps input columns to standard fields via two-pass detection:
     Pass 1: exact header match (priority-ordered)
     Pass 2: fuzzy keyword match for remaining unmapped columns
  4. Normalizes data: LinkedIn URLs, names, headlines, etc.
  5. Writes a clean CSV with only the standard columns

Usage:
  python3 normalize_csv.py input.csv                       # writes input_normalized.csv
  python3 normalize_csv.py input.csv -o clean.csv          # custom output path
  python3 normalize_csv.py input.csv --preview             # show mapping, don't write
  python3 normalize_csv.py input.csv --source "Apollo"     # tag all rows with source
  python3 normalize_csv.py input.csv --config my_map.yaml  # custom column map file

Built by Sendora AI — sendora.ai
"""

import argparse
import csv
import io
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

# ---------------------------------------------------------------------------
# Standard output schema
# ---------------------------------------------------------------------------

STANDARD_FIELDS: List[str] = [
    "linkedin_url",
    "email",
    "first_name",
    "last_name",
    "full_name",
    "headline",
    "job_title",
    "company_name",
    "location",
    "phone",
    "website",
    "source",
    "notes",
]

# ---------------------------------------------------------------------------
# Built-in column map (used when no external YAML is loaded)
# ---------------------------------------------------------------------------

BUILTIN_COLUMN_MAP: Dict[str, Dict[str, Any]] = {
    "linkedin_url": {
        "exact": [
            "linkedin url", "linkedin_url", "linkedin profile url",
            "linkedin profile", "profile url", "profile_url",
            "author profile url", "person linkedin url",
            "linkedin member url", "linkedin link", "li url", "li_url",
            "linkedin_profile_url", "prospect linkedin",
            "contact linkedin url", "linkedin address",
        ],
        "keywords": [
            ["linkedin", "url"], ["linkedin", "profile"],
            ["linkedin", "link"], ["li", "url"], ["profile", "url"],
        ],
    },
    "email": {
        "exact": [
            "email", "email address", "email_address", "e-mail", "e_mail",
            "work email", "work_email", "business email", "personal email",
            "contact email", "primary email", "emailaddress",
            "prospect email", "person email", "lead email",
        ],
        "keywords": [
            ["email"], ["e-mail"], ["mail", "address"],
        ],
    },
    "first_name": {
        "exact": [
            "first name", "first_name", "firstname", "given name",
            "given_name", "givenname", "fname", "first",
            "person first name", "contact first name",
            "prospect first name", "lead first name",
        ],
        "keywords": [
            ["first", "name"], ["given", "name"],
        ],
    },
    "last_name": {
        "exact": [
            "last name", "last_name", "lastname", "surname",
            "family name", "family_name", "familyname", "lname", "last",
            "person last name", "contact last name",
            "prospect last name", "lead last name",
        ],
        "keywords": [
            ["last", "name"], ["family", "name"], ["sur", "name"],
        ],
    },
    "full_name": {
        "exact": [
            "full name", "full_name", "fullname", "name", "display name",
            "display_name", "displayname", "author", "person name",
            "contact name", "prospect name", "lead name",
            "person full name",
        ],
        "keywords": [
            ["full", "name"], ["display", "name"],
        ],
    },
    "headline": {
        "exact": [
            "headline", "linkedin headline", "linkedin_headline",
            "profile headline", "tagline", "bio", "title headline",
            "person headline", "professional headline",
            "summary headline", "about", "description",
        ],
        "keywords": [
            ["headline"], ["tagline"], ["professional", "headline"],
        ],
    },
    "job_title": {
        "exact": [
            "job title", "job_title", "jobtitle", "title", "position",
            "role", "designation", "occupation", "person title",
            "contact title", "current title", "current position",
            "work title", "professional title",
        ],
        "keywords": [
            ["job", "title"], ["position"], ["role"], ["designation"],
        ],
    },
    "company_name": {
        "exact": [
            "company name", "company_name", "companyname", "company",
            "organization", "organisation", "org", "employer",
            "current company", "current_company", "person company",
            "work company", "business name", "account name", "firm",
        ],
        "keywords": [
            ["company", "name"], ["company"], ["organization"],
            ["employer"], ["account", "name"],
        ],
    },
    "location": {
        "exact": [
            "location", "city", "region", "geography", "geo", "address",
            "country", "state", "person location", "prospect location",
            "contact location", "city state", "city_state", "metro area",
        ],
        "keywords": [
            ["location"], ["city"], ["geography"], ["metro"],
        ],
    },
    "phone": {
        "exact": [
            "phone", "phone number", "phone_number", "phonenumber",
            "mobile", "mobile number", "cell", "cell phone", "telephone",
            "tel", "work phone", "direct phone", "contact phone",
            "business phone",
        ],
        "keywords": [
            ["phone"], ["mobile"], ["telephone"], ["cell"],
        ],
    },
    "website": {
        "exact": [
            "website", "website url", "website_url", "web", "url", "site",
            "company website", "company_website", "company url", "domain",
            "web address", "homepage", "company domain", "business website",
        ],
        "keywords": [
            ["website"], ["web", "url"], ["company", "url"],
            ["homepage"], ["domain"],
        ],
    },
    "source": {
        "exact": [
            "source", "lead source", "lead_source", "origin", "channel",
            "acquisition source", "campaign source", "utm_source",
            "data source", "list name", "list_name", "import source",
        ],
        "keywords": [
            ["source"], ["origin"], ["lead", "source"],
        ],
    },
    "notes": {
        "exact": [
            "notes", "note", "comments", "comment", "description", "memo",
            "additional info", "additional_info", "remarks", "extra",
            "context", "custom notes",
        ],
        "keywords": [
            ["notes"], ["comment"], ["remarks"], ["memo"],
        ],
    },
}

# ---------------------------------------------------------------------------
# YAML loader (stdlib-only, minimal subset parser)
# ---------------------------------------------------------------------------


def load_yaml_column_map(filepath: Path) -> Dict[str, Dict[str, Any]]:
    """Load column_map.yaml using a minimal stdlib YAML parser.

    Supports only the subset we need: top-level 'fields' key containing
    field names, each with 'exact' and 'keywords' lists.  Keywords entries
    can be flat lists or lists-of-lists (for keyword groups).
    """
    text = filepath.read_text(encoding="utf-8")
    result: Dict[str, Dict[str, Any]] = {}

    current_field: Optional[str] = None
    current_section: Optional[str] = None  # "exact" or "keywords"
    inside_keyword_group: bool = False
    keyword_group_items: List[str] = []

    for raw_line in text.splitlines():
        # Strip comments (but not inside quoted strings — good enough for our format)
        comment_pos = raw_line.find("#")
        if comment_pos >= 0:
            raw_line = raw_line[:comment_pos]
        stripped = raw_line.rstrip()
        if not stripped or stripped.isspace():
            continue

        indent = len(stripped) - len(stripped.lstrip())

        # Top-level key (fields:)
        if indent == 0 and stripped.strip().startswith("fields"):
            continue

        # Field name (e.g., "  linkedin_url:")
        if indent == 2 and stripped.strip().endswith(":"):
            # Close any open keyword group
            if inside_keyword_group and keyword_group_items and current_field:
                result[current_field]["keywords"].append(keyword_group_items[:])
                keyword_group_items.clear()
                inside_keyword_group = False
            field_name = stripped.strip().rstrip(":")
            current_field = field_name
            result[field_name] = {"exact": [], "keywords": []}
            current_section = None
            continue

        # Section key (e.g., "    exact:" or "    keywords:")
        if indent == 4 and stripped.strip().endswith(":") and current_field:
            if inside_keyword_group and keyword_group_items:
                result[current_field]["keywords"].append(keyword_group_items[:])
                keyword_group_items.clear()
                inside_keyword_group = False
            section_name = stripped.strip().rstrip(":")
            if section_name in ("exact", "keywords"):
                current_section = section_name
            continue

        # List item
        if current_field and current_section:
            content = stripped.strip()

            # Inline list: - [keyword1, keyword2]
            if content.startswith("- [") and content.endswith("]"):
                inner = content[3:-1]  # strip "- [" and "]"
                items = [s.strip().strip("'\"") for s in inner.split(",") if s.strip()]
                if current_section == "keywords":
                    result[current_field]["keywords"].append(items)
                else:
                    result[current_field]["exact"].extend(items)
                continue

            # Plain list item: - value
            if content.startswith("- "):
                value = content[2:].strip().strip("'\"")
                if current_section == "exact":
                    result[current_field]["exact"].append(value)
                elif current_section == "keywords":
                    # Single keyword as a list of one
                    result[current_field]["keywords"].append([value])
                continue

    # Close any trailing keyword group
    if inside_keyword_group and keyword_group_items and current_field:
        result[current_field]["keywords"].append(keyword_group_items[:])

    return result


def resolve_column_map(config_path: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """Resolve the column map: explicit config path > adjacent YAML > built-in."""
    if config_path:
        p = Path(config_path)
        if p.is_file():
            return load_yaml_column_map(p)
        print(f"[warn] Config file not found: {config_path} — using built-in map")

    # Check for column_map.yaml next to this script
    adjacent = Path(__file__).parent / "column_map.yaml"
    if adjacent.is_file():
        try:
            loaded = load_yaml_column_map(adjacent)
            if loaded:
                return loaded
        except Exception:
            pass  # Fall back to built-in

    return BUILTIN_COLUMN_MAP


# ---------------------------------------------------------------------------
# Encoding & BOM detection
# ---------------------------------------------------------------------------

BOM_MARKERS = [
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
]


def detect_encoding(raw_bytes: bytes) -> str:
    """Detect encoding from BOM or fall back to utf-8."""
    for marker, enc in BOM_MARKERS:
        if raw_bytes.startswith(marker):
            return enc

    # Try utf-8 first, then latin-1 as a safe fallback
    try:
        raw_bytes.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "latin-1"


# ---------------------------------------------------------------------------
# CSV reading helpers
# ---------------------------------------------------------------------------


def read_csv_rows(filepath: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    """Read a CSV file, handling encoding and dialect detection.

    Returns (headers, rows) where rows are dicts keyed by original headers.
    """
    raw_bytes = filepath.read_bytes()
    encoding = detect_encoding(raw_bytes)
    text = raw_bytes.decode(encoding)

    # Remove BOM character if present after decoding
    if text and text[0] == "\ufeff":
        text = text[1:]

    # Sniff dialect from first chunk
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel  # type: ignore[assignment]

    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = reader.fieldnames or []
    rows = list(reader)
    return headers, rows


# ---------------------------------------------------------------------------
# Two-pass column detection
# ---------------------------------------------------------------------------


def normalize_header(header: str) -> str:
    """Lowercase, strip whitespace, collapse multiple spaces."""
    return re.sub(r"\s+", " ", header.strip().lower())


def detect_column_mapping(
    headers: List[str],
    col_map: Dict[str, Dict[str, Any]],
) -> Dict[str, Optional[str]]:
    """Map standard field names to input CSV headers using two-pass detection.

    Pass 1 — exact match: iterate standard fields in priority order. For each,
    check its exact-match list against the available headers. First match wins.

    Pass 2 — keyword match: for any standard field still unmapped, check if a
    remaining header contains all keywords from any keyword group.

    Returns {standard_field: original_header_or_None}.
    """
    mapping: Dict[str, Optional[str]] = {f: None for f in STANDARD_FIELDS}
    claimed: set = set()  # input headers already assigned

    normalized_lookup: Dict[str, str] = {}
    for h in headers:
        normalized_lookup[normalize_header(h)] = h

    # Pass 1: exact match
    for field in STANDARD_FIELDS:
        if field not in col_map:
            continue
        for candidate in col_map[field].get("exact", []):
            norm_candidate = normalize_header(candidate)
            if norm_candidate in normalized_lookup:
                original = normalized_lookup[norm_candidate]
                if original not in claimed:
                    mapping[field] = original
                    claimed.add(original)
                    break

    # Pass 2: keyword/fuzzy match for remaining unmapped fields
    unclaimed_headers = [h for h in headers if h not in claimed]

    for field in STANDARD_FIELDS:
        if mapping[field] is not None:
            continue
        if field not in col_map:
            continue

        keyword_groups = col_map[field].get("keywords", [])
        best_match: Optional[str] = None
        best_keyword_count = 0

        for header in unclaimed_headers:
            norm_h = normalize_header(header)
            for kw_group in keyword_groups:
                if all(kw.lower() in norm_h for kw in kw_group):
                    # Prefer matches with more keywords (more specific)
                    if len(kw_group) > best_keyword_count:
                        best_keyword_count = len(kw_group)
                        best_match = header

        if best_match:
            mapping[field] = best_match
            claimed.add(best_match)
            unclaimed_headers.remove(best_match)

    return mapping


# ---------------------------------------------------------------------------
# Data normalization functions
# ---------------------------------------------------------------------------

# Regex for emoji ranges (covers most common emoji blocks)
EMOJI_PATTERN = re.compile(
    "["
    "\U0001F600-\U0001F64F"  # emoticons
    "\U0001F300-\U0001F5FF"  # symbols & pictographs
    "\U0001F680-\U0001F6FF"  # transport & map
    "\U0001F1E0-\U0001F1FF"  # flags
    "\U00002702-\U000027B0"  # dingbats
    "\U0001F900-\U0001F9FF"  # supplemental symbols
    "\U0001FA00-\U0001FA6F"  # chess symbols
    "\U0001FA70-\U0001FAFF"  # symbols extended-A
    "\U00002600-\U000026FF"  # misc symbols
    "\U0000FE00-\U0000FE0F"  # variation selectors
    "\U0000200D"             # zero-width joiner
    "]+",
    flags=re.UNICODE,
)

# Credentials to strip from names
CREDENTIAL_SUFFIXES = re.compile(
    r",?\s*\b("
    r"PhD|Ph\.D\.?|MBA|CPA|CFA|CFP|PMP|JD|J\.D\.?|MD|M\.D\.?|"
    r"LCSW|LMFT|RN|BSN|MSN|DNP|DO|DDS|DMD|OD|"
    r"PE|P\.E\.?|RA|AIA|FAIA|AICP|ASLA|LEED\s*AP|"
    r"SPHR|PHR|SHRM-CP|SHRM-SCP|"
    r"CISSP|CISM|CCNA|CCNP|AWS|PMP|CSM|CSPO|SAFe|"
    r"MS|MSc|MA|MPA|MPH|MEd|MFA|LLM|"
    r"BS|BA|BBA|BFA|"
    r"Esq\.?|Jr\.?|Sr\.?|III|IV|II"
    r")\b\.?",
    flags=re.IGNORECASE,
)


def strip_emojis(text: str) -> str:
    """Remove emoji characters from a string and collapse leftover whitespace."""
    cleaned = EMOJI_PATTERN.sub("", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def strip_credentials(name: str) -> str:
    """Remove professional credentials and suffixes from a name."""
    cleaned = CREDENTIAL_SUFFIXES.sub("", name)
    # Remove trailing commas/dots/spaces left behind
    cleaned = re.sub(r"[,.\s]+$", "", cleaned)
    return cleaned.strip()


def split_full_name(full_name: str) -> Tuple[str, str]:
    """Split a full name into (first_name, last_name).

    Handles:
    - "John Smith" -> ("John", "Smith")
    - "John Michael Smith" -> ("John", "Michael Smith") -- first word is first name
    - "Smith" -> ("Smith", "")
    """
    cleaned = strip_emojis(full_name)
    cleaned = strip_credentials(cleaned)
    # Remove extra whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if not cleaned:
        return ("", "")

    parts = cleaned.split(" ", 1)
    if len(parts) == 1:
        return (parts[0], "")
    return (parts[0], parts[1])


def normalize_linkedin_url(raw_url: str) -> str:
    """Extract and normalize a LinkedIn profile URL.

    Extracts the /in/{username} portion, lowercases, removes trailing slashes
    and query parameters. Returns empty string if not a valid LinkedIn profile URL.
    """
    url = raw_url.strip()
    if not url:
        return ""

    # Handle cases where URL might not have scheme
    if url.startswith("linkedin.com") or url.startswith("www.linkedin.com"):
        url = "https://" + url

    try:
        parsed = urlparse(url)
    except Exception:
        return ""

    host = parsed.hostname or ""
    if "linkedin.com" not in host.lower():
        return ""

    path = parsed.path.rstrip("/")

    # Extract /in/{username} pattern
    match = re.search(r"/in/([^/?\s]+)", path)
    if match:
        username = match.group(1).lower()
        return f"https://www.linkedin.com/in/{username}"

    return ""


def extract_post_topic(raw_url: str) -> str:
    """Extract topic/activity ID from a LinkedIn post URL if present."""
    match = re.search(r"/(?:posts|pulse|activity)/([^/?\s]+)", raw_url)
    if match:
        return match.group(1)
    return ""


# Headline separator patterns, ordered by specificity
HEADLINE_SEPARATORS = [
    r"\s*\|\|\s*",   # double pipe
    r"\s+at\s+",     # " at " (word boundary)
    r"\s*@\s*",      # @ sign
    r"\s*\|\s*",     # single pipe
    r"\s*[-\u2013\u2014]\s*",  # dash / en-dash / em-dash
]


def parse_headline(headline: str) -> Tuple[str, str]:
    """Parse a LinkedIn headline into (job_title, company_name).

    Tries common separator patterns: ||, " at ", @, |, -, etc.
    The part before the separator is treated as the title, after as the company.

    Returns ("", "") if no separator found — caller keeps headline as-is.
    """
    text = headline.strip()
    if not text:
        return ("", "")

    for sep_pattern in HEADLINE_SEPARATORS:
        parts = re.split(sep_pattern, text, maxsplit=1)
        if len(parts) == 2:
            title_part = parts[0].strip()
            company_part = parts[1].strip()
            if title_part and company_part:
                return (title_part, company_part)

    return ("", "")


def clean_value(value: str) -> str:
    """General cleanup: strip whitespace, collapse spaces, remove control chars."""
    if not value:
        return ""
    # Remove control characters except newline/tab
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value)
    # Collapse whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


# ---------------------------------------------------------------------------
# Row transformation
# ---------------------------------------------------------------------------


def transform_row(
    input_row: Dict[str, str],
    mapping: Dict[str, Optional[str]],
    source_label: Optional[str],
) -> Dict[str, str]:
    """Transform a single input row into a standardized output row."""
    out: Dict[str, str] = {}

    # Pull raw values through mapping
    raw: Dict[str, str] = {}
    for field, src_col in mapping.items():
        if src_col and src_col in input_row:
            raw[field] = clean_value(input_row[src_col])
        else:
            raw[field] = ""

    # --- LinkedIn URL ---
    out["linkedin_url"] = normalize_linkedin_url(raw.get("linkedin_url", ""))

    # --- Email ---
    email_val = raw.get("email", "").lower().strip()
    # Basic sanity check
    if "@" in email_val and "." in email_val:
        out["email"] = email_val
    else:
        out["email"] = ""

    # --- Names ---
    first = strip_emojis(strip_credentials(raw.get("first_name", "")))
    last = strip_emojis(strip_credentials(raw.get("last_name", "")))
    full = raw.get("full_name", "")

    # If we have full_name but no first/last, split it
    if full and (not first and not last):
        first, last = split_full_name(full)
    # If we have first/last but no full, combine
    if (first or last) and not full:
        full = f"{first} {last}".strip()
    # If we only have full_name, also split
    if full and not first:
        first, last = split_full_name(full)

    out["first_name"] = first.strip()
    out["last_name"] = last.strip()
    out["full_name"] = strip_emojis(strip_credentials(full)).strip()

    # --- Headline, Job Title, Company ---
    headline_raw = raw.get("headline", "")
    title_raw = raw.get("job_title", "")
    company_raw = raw.get("company_name", "")

    # Try to extract title/company from headline if not already provided
    if headline_raw and (not title_raw or not company_raw):
        parsed_title, parsed_company = parse_headline(headline_raw)
        if not title_raw and parsed_title:
            title_raw = parsed_title
        if not company_raw and parsed_company:
            company_raw = parsed_company

    out["headline"] = headline_raw
    out["job_title"] = title_raw
    out["company_name"] = company_raw

    # --- Location ---
    out["location"] = raw.get("location", "")

    # --- Phone ---
    phone_val = raw.get("phone", "")
    # Strip non-phone characters but keep +, digits, spaces, parens, dashes
    if phone_val:
        phone_val = re.sub(r"[^\d+\-\s()\.]", "", phone_val).strip()
    out["phone"] = phone_val

    # --- Website ---
    out["website"] = raw.get("website", "")

    # --- Source ---
    if source_label:
        out["source"] = source_label
    elif raw.get("source"):
        out["source"] = raw["source"]
    else:
        out["source"] = ""

    # --- Notes ---
    out["notes"] = raw.get("notes", "")

    return out


# ---------------------------------------------------------------------------
# CLI display helpers
# ---------------------------------------------------------------------------


def print_mapping_table(
    mapping: Dict[str, Optional[str]],
    headers: List[str],
) -> None:
    """Print the column mapping as a readable table."""
    print("\n  COLUMN MAPPING")
    print("  " + "-" * 56)

    mapped_count = 0
    for field in STANDARD_FIELDS:
        src = mapping.get(field)
        if src:
            mapped_count += 1
            print(f"  {field:<20} <-- {src}")
        else:
            print(f"  {field:<20}     (no match)")

    # Show unmapped input columns
    claimed = {v for v in mapping.values() if v}
    unmapped_inputs = [h for h in headers if h not in claimed]

    print("  " + "-" * 56)
    print(f"  Mapped: {mapped_count}/{len(STANDARD_FIELDS)} fields")

    if unmapped_inputs:
        print(f"\n  UNMAPPED INPUT COLUMNS ({len(unmapped_inputs)}):")
        for h in unmapped_inputs:
            print(f"    - {h}")

    print()


def print_stats(total: int, output_path: str) -> None:
    """Print final processing statistics."""
    print(f"  RESULT")
    print(f"  Rows processed: {total}")
    print(f"  Output: {output_path}")
    print()


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


def run_normalizer(
    input_path: str,
    output_path: Optional[str] = None,
    preview_only: bool = False,
    source_label: Optional[str] = None,
    config_path: Optional[str] = None,
) -> None:
    """Run the full normalization pipeline."""
    filepath = Path(input_path)
    if not filepath.is_file():
        print(f"[error] File not found: {input_path}")
        sys.exit(1)

    # Resolve output path
    if not output_path:
        stem = filepath.stem
        output_path = str(filepath.parent / f"{stem}_normalized.csv")

    # Load column map
    col_map = resolve_column_map(config_path)

    print(f"\n  normalize_csv.py")
    print(f"  Input: {input_path}")

    # Read CSV
    headers, rows = read_csv_rows(filepath)

    if not headers:
        print("[error] No headers found in CSV")
        sys.exit(1)

    print(f"  Headers detected: {len(headers)}")
    print(f"  Rows detected: {len(rows)}")

    # Detect column mapping
    mapping = detect_column_mapping(headers, col_map)

    # Display mapping
    print_mapping_table(mapping, headers)

    # Preview mode: stop here
    if preview_only:
        print("  [preview mode] No output written.")
        print()
        return

    # Transform all rows
    output_rows: List[Dict[str, str]] = []
    for row in rows:
        transformed = transform_row(row, mapping, source_label)
        output_rows.append(transformed)

    # Write output CSV
    out_path = Path(output_path)
    with open(out_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=STANDARD_FIELDS)
        writer.writeheader()
        writer.writerows(output_rows)

    print_stats(len(output_rows), output_path)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        description="Universal B2B lead CSV normalizer. Built by Sendora AI.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 normalize_csv.py leads.csv\n"
            "  python3 normalize_csv.py leads.csv --preview\n"
            "  python3 normalize_csv.py leads.csv -o clean.csv --source Apollo\n"
            "  python3 normalize_csv.py leads.csv --config custom_map.yaml\n"
        ),
    )
    parser.add_argument(
        "input",
        help="Path to the input CSV file",
    )
    parser.add_argument(
        "-o", "--output",
        help="Output file path (default: <input>_normalized.csv)",
        default=None,
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Show column mapping without writing output",
    )
    parser.add_argument(
        "--source",
        help="Label to apply to the 'source' column for all rows",
        default=None,
    )
    parser.add_argument(
        "--config",
        help="Path to a YAML column map file (default: auto-detect column_map.yaml)",
        default=None,
    )
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    run_normalizer(
        input_path=args.input,
        output_path=args.output,
        preview_only=args.preview,
        source_label=args.source,
        config_path=args.config,
    )


if __name__ == "__main__":
    main()
