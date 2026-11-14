"""
geo.py — Geographic filtering module for ICP qualification.

Resolves country codes, maps full country names to ISO 3166-1 alpha-2,
classifies countries into regions, and checks against an allowlist.

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

from typing import Optional, Set

# ---------------------------------------------------------------------------
# ISO 3166-1 alpha-2 → human-readable country names
# Comprehensive list covering all major business markets
# ---------------------------------------------------------------------------
COUNTRY_NAMES: dict[str, str] = {
    # North America
    "US": "United States",
    "CA": "Canada",
    "MX": "Mexico",
    # Europe — Western
    "GB": "United Kingdom",
    "DE": "Germany",
    "FR": "France",
    "ES": "Spain",
    "NL": "Netherlands",
    "IT": "Italy",
    "PT": "Portugal",
    "BE": "Belgium",
    "LU": "Luxembourg",
    "CH": "Switzerland",
    "AT": "Austria",
    "IE": "Ireland",
    # Europe — Nordic
    "SE": "Sweden",
    "DK": "Denmark",
    "NO": "Norway",
    "FI": "Finland",
    "IS": "Iceland",
    # Europe — Central & Eastern
    "PL": "Poland",
    "CZ": "Czech Republic",
    "SK": "Slovakia",
    "HU": "Hungary",
    "RO": "Romania",
    "BG": "Bulgaria",
    "HR": "Croatia",
    "SI": "Slovenia",
    "RS": "Serbia",
    "BA": "Bosnia and Herzegovina",
    "ME": "Montenegro",
    "MK": "North Macedonia",
    "AL": "Albania",
    "UA": "Ukraine",
    "MD": "Moldova",
    # Europe — Baltic
    "EE": "Estonia",
    "LT": "Lithuania",
    "LV": "Latvia",
    # Europe — Mediterranean
    "GR": "Greece",
    "CY": "Cyprus",
    "MT": "Malta",
    "TR": "Turkey",
    # Middle East
    "AE": "United Arab Emirates",
    "SA": "Saudi Arabia",
    "QA": "Qatar",
    "KW": "Kuwait",
    "BH": "Bahrain",
    "OM": "Oman",
    "IL": "Israel",
    "JO": "Jordan",
    "LB": "Lebanon",
    # Asia Pacific
    "AU": "Australia",
    "NZ": "New Zealand",
    "JP": "Japan",
    "KR": "South Korea",
    "SG": "Singapore",
    "HK": "Hong Kong",
    "TW": "Taiwan",
    "CN": "China",
    "IN": "India",
    "TH": "Thailand",
    "MY": "Malaysia",
    "PH": "Philippines",
    "ID": "Indonesia",
    "VN": "Vietnam",
    # Latin America
    "BR": "Brazil",
    "AR": "Argentina",
    "CL": "Chile",
    "CO": "Colombia",
    "PE": "Peru",
    "UY": "Uruguay",
    "CR": "Costa Rica",
    "PA": "Panama",
    # Africa
    "ZA": "South Africa",
    "NG": "Nigeria",
    "KE": "Kenya",
    "EG": "Egypt",
    "GH": "Ghana",
    "MA": "Morocco",
    "TN": "Tunisia",
}

# ---------------------------------------------------------------------------
# Reverse lookup: full country name (lowercase) → ISO alpha-2 code
# Built once at module load for O(1) lookups
# ---------------------------------------------------------------------------
_NAME_TO_CODE: dict[str, str] = {}
for _code, _name in COUNTRY_NAMES.items():
    _NAME_TO_CODE[_name.lower()] = _code

# Common aliases and alternate spellings
_NAME_TO_CODE.update({
    "united states of america": "US",
    "usa": "US",
    "u.s.": "US",
    "u.s.a.": "US",
    "america": "US",
    "uk": "GB",
    "u.k.": "GB",
    "england": "GB",
    "great britain": "GB",
    "scotland": "GB",
    "wales": "GB",
    "northern ireland": "GB",
    "uae": "AE",
    "u.a.e.": "AE",
    "emirates": "AE",
    "dubai": "AE",
    "abu dhabi": "AE",
    "holland": "NL",
    "the netherlands": "NL",
    "korea": "KR",
    "republic of korea": "KR",
    "south korea": "KR",
    "czechia": "CZ",
    "czech republic": "CZ",
    "bosnia": "BA",
    "north macedonia": "MK",
    "macedonia": "MK",
})

# ---------------------------------------------------------------------------
# Region classification
# ---------------------------------------------------------------------------
_REGION_MAP: dict[str, str] = {
    # North America
    "US": "north_america", "CA": "north_america", "MX": "north_america",
    # Europe — Western
    "GB": "europe", "DE": "europe", "FR": "europe", "ES": "europe",
    "NL": "europe", "IT": "europe", "PT": "europe", "BE": "europe",
    "LU": "europe", "CH": "europe", "AT": "europe", "IE": "europe",
    # Europe — Nordic
    "SE": "europe", "DK": "europe", "NO": "europe", "FI": "europe",
    "IS": "europe",
    # Europe — Central & Eastern
    "PL": "europe", "CZ": "europe", "SK": "europe", "HU": "europe",
    "RO": "europe", "BG": "europe", "HR": "europe", "SI": "europe",
    "RS": "europe", "BA": "europe", "ME": "europe", "MK": "europe",
    "AL": "europe", "UA": "europe", "MD": "europe",
    # Europe — Baltic
    "EE": "europe", "LT": "europe", "LV": "europe",
    # Europe — Mediterranean
    "GR": "europe", "CY": "europe", "MT": "europe", "TR": "europe",
    # Middle East
    "AE": "middle_east", "SA": "middle_east", "QA": "middle_east",
    "KW": "middle_east", "BH": "middle_east", "OM": "middle_east",
    "IL": "middle_east", "JO": "middle_east", "LB": "middle_east",
    # Asia Pacific
    "AU": "asia_pacific", "NZ": "asia_pacific", "JP": "asia_pacific",
    "KR": "asia_pacific", "SG": "asia_pacific", "HK": "asia_pacific",
    "TW": "asia_pacific", "CN": "asia_pacific", "IN": "asia_pacific",
    "TH": "asia_pacific", "MY": "asia_pacific", "PH": "asia_pacific",
    "ID": "asia_pacific", "VN": "asia_pacific",
    # Latin America
    "BR": "latin_america", "AR": "latin_america", "CL": "latin_america",
    "CO": "latin_america", "PE": "latin_america", "UY": "latin_america",
    "CR": "latin_america", "PA": "latin_america",
    # Africa
    "ZA": "africa", "NG": "africa", "KE": "africa", "EG": "africa",
    "GH": "africa", "MA": "africa", "TN": "africa",
}

# Which country codes belong to each region (for region-based allowlists)
REGION_COUNTRIES: dict[str, set[str]] = {}
for _cc, _region in _REGION_MAP.items():
    REGION_COUNTRIES.setdefault(_region, set()).add(_cc)


def resolve_country_code(raw_input: str) -> Optional[str]:
    """
    Convert a raw country identifier to an ISO 3166-1 alpha-2 code.

    Handles:
      - Already a 2-letter code: "US" -> "US"
      - Full country name:       "United States" -> "US"
      - Common aliases:          "UK" -> "GB", "Dubai" -> "AE"

    Returns None if the input cannot be resolved.
    """
    if not raw_input or not raw_input.strip():
        return None

    cleaned = raw_input.strip()

    # If it looks like a 2-letter ISO code
    if len(cleaned) <= 3 and cleaned.upper() in COUNTRY_NAMES:
        return cleaned.upper()

    # Try alias/name lookup (case-insensitive)
    lower = cleaned.lower()
    if lower in _NAME_TO_CODE:
        return _NAME_TO_CODE[lower]

    # Check if the input itself is already a valid uppercase code not in our dict
    # (handle edge cases like less common countries)
    upper = cleaned.upper()
    if len(upper) == 2 and upper.isalpha():
        return upper

    return None


def get_region(country_code: str) -> str:
    """
    Classify a country code into a broad region.

    Returns one of: "north_america", "europe", "middle_east",
    "asia_pacific", "latin_america", "africa", "unknown".
    """
    if not country_code:
        return "unknown"
    normalized = country_code.strip().upper()
    return _REGION_MAP.get(normalized, "unknown")


def get_country_display_name(country_code: str) -> str:
    """
    Get a human-readable name for a country code.
    Falls back to the code itself if not found.
    """
    if not country_code:
        return "Unknown"
    normalized = country_code.strip().upper()
    return COUNTRY_NAMES.get(normalized, normalized)


def is_allowed_geo(country_code: str, allowed: Set[str]) -> bool:
    """
    Check whether a country code passes the geographic filter.

    Args:
        country_code: ISO 3166-1 alpha-2 code (case-insensitive).
        allowed: Set of uppercase allowed country codes.

    Returns:
        True if the country is in the allowed set.
    """
    if not country_code or not country_code.strip():
        return False
    return country_code.strip().upper() in allowed


def expand_regions_to_codes(regions: list[str]) -> set[str]:
    """
    Given a list of region names, return the union of all country codes
    that belong to those regions.

    Valid region names: north_america, europe, middle_east, asia_pacific,
                        latin_america, africa.
    """
    codes: set[str] = set()
    for region in regions:
        region_key = region.strip().lower()
        if region_key in REGION_COUNTRIES:
            codes |= REGION_COUNTRIES[region_key]
    return codes
