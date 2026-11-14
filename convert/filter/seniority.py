"""
seniority.py — Seniority detection module for ICP qualification.

Detects whether a person's job title or LinkedIn headline indicates
decision-maker seniority (Manager level and above). Uses pre-compiled
regex patterns for high-throughput processing.

Built by OsmoSync -- osmosync.com
"""

from __future__ import annotations

import re
from typing import Optional

# ---------------------------------------------------------------------------
# Seniority tiers — ordered from most senior to least senior.
# Each tier contains compiled regex patterns with word-boundary matching.
# Patterns are compiled once at module load for maximum performance.
# ---------------------------------------------------------------------------

_TIER_PATTERNS: list[tuple[str, list[re.Pattern]]] = [
    ("c_suite", [
        re.compile(r"\bCEO\b", re.IGNORECASE),
        re.compile(r"\bCTO\b", re.IGNORECASE),
        re.compile(r"\bCFO\b", re.IGNORECASE),
        re.compile(r"\bCOO\b", re.IGNORECASE),
        re.compile(r"\bCMO\b", re.IGNORECASE),
        re.compile(r"\bCIO\b", re.IGNORECASE),
        re.compile(r"\bCRO\b", re.IGNORECASE),
        re.compile(r"\bCSO\b", re.IGNORECASE),
        re.compile(r"\bCPO\b", re.IGNORECASE),
        re.compile(r"\bCHRO\b", re.IGNORECASE),
        re.compile(r"\bChief\s+\w+\s+Officer\b", re.IGNORECASE),
        re.compile(r"\bChief\s+of\s+Staff\b", re.IGNORECASE),
    ]),
    ("founder", [
        re.compile(r"\bCo[\s-]?Founder\b", re.IGNORECASE),
        re.compile(r"\bCofounder\b", re.IGNORECASE),
        re.compile(r"\bFounder\b", re.IGNORECASE),
    ]),
    ("president", [
        re.compile(r"\bVice\s+President\b", re.IGNORECASE),
        re.compile(r"\bPresident\b", re.IGNORECASE),
    ]),
    ("vp", [
        re.compile(r"\bSVP\b", re.IGNORECASE),
        re.compile(r"\bEVP\b", re.IGNORECASE),
        re.compile(r"\bAVP\b", re.IGNORECASE),
        re.compile(r"\bVP\b", re.IGNORECASE),
    ]),
    ("director", [
        re.compile(r"\bSenior\s+Director\b", re.IGNORECASE),
        re.compile(r"\bManaging\s+Director\b", re.IGNORECASE),
        re.compile(r"\bAssociate\s+Director\b", re.IGNORECASE),
        re.compile(r"\bDirector\b", re.IGNORECASE),
    ]),
    ("head", [
        re.compile(r"\bHead\s+of\b", re.IGNORECASE),
    ]),
    ("partner", [
        re.compile(r"\bManaging\s+Partner\b", re.IGNORECASE),
        re.compile(r"\bGeneral\s+Partner\b", re.IGNORECASE),
        re.compile(r"\bSenior\s+Partner\b", re.IGNORECASE),
        re.compile(r"\bPartner\b", re.IGNORECASE),
    ]),
    ("owner", [
        re.compile(r"\bOwner\b", re.IGNORECASE),
        re.compile(r"\bPrincipal\b", re.IGNORECASE),
        re.compile(r"\bProprietor\b", re.IGNORECASE),
    ]),
    ("manager", [
        re.compile(r"\bGeneral\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bSenior\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bRegional\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bProgram\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bProduct\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bProject\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bOperations\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bMarketing\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bBusiness\s+Development\s+Manager\b", re.IGNORECASE),
        re.compile(r"\bManager\b", re.IGNORECASE),
    ]),
    ("administrator", [
        re.compile(r"\bAdministrator\b", re.IGNORECASE),
    ]),
]

# ---------------------------------------------------------------------------
# Exclusion patterns — if ANY of these match, the lead is NOT senior,
# even if a seniority keyword also matches.
# These catch false positives where a senior-sounding word appears in a
# non-decision-maker context.
# Compiled once at module load.
# ---------------------------------------------------------------------------

_EXCLUSION_PATTERNS: list[re.Pattern] = [
    re.compile(r"\bAccount\s+Executive\b", re.IGNORECASE),
    re.compile(r"\bExecutive\s+Assistant\b", re.IGNORECASE),
    re.compile(r"\bPersonal\s+Assistant\b", re.IGNORECASE),
    re.compile(r"\bAdministrative\s+Assistant\b", re.IGNORECASE),
    re.compile(r"\bCommunity\s+Manager\b", re.IGNORECASE),
    re.compile(r"\bSocial\s+Media\s+Manager\b", re.IGNORECASE),
    re.compile(r"\bSales\s+Lead\b", re.IGNORECASE),
    re.compile(r"\bTeam\s+Lead\b", re.IGNORECASE),
    re.compile(r"\bTech\s+Lead\b", re.IGNORECASE),
    re.compile(r"\bDesign\s+Lead\b", re.IGNORECASE),
    re.compile(r"\bOffice\s+Manager\b", re.IGNORECASE),
    re.compile(r"\bCase\s+Manager\b", re.IGNORECASE),
    re.compile(r"\bStore\s+Manager\b", re.IGNORECASE),
    re.compile(r"\bShift\s+Manager\b", re.IGNORECASE),
    re.compile(r"\bAssistant\s+Manager\b", re.IGNORECASE),
    re.compile(r"\bIntern\b", re.IGNORECASE),
]

# ---------------------------------------------------------------------------
# Seniority hierarchy for minimum-level filtering
# Lower index = more senior
# ---------------------------------------------------------------------------
_TIER_RANK: dict[str, int] = {
    "c_suite": 0,
    "founder": 1,
    "president": 2,
    "vp": 3,
    "director": 4,
    "head": 5,
    "partner": 6,
    "owner": 7,
    "manager": 8,
    "administrator": 9,
}


def _check_text(text: str) -> Optional[str]:
    """
    Internal: check a single text string against exclusion and seniority patterns.
    Returns the tier name if senior, None otherwise.
    """
    if not text or not text.strip():
        return None

    # Exclusions take priority — if any exclusion matches, this text is disqualified
    for excl_pat in _EXCLUSION_PATTERNS:
        if excl_pat.search(text):
            return None

    # Walk tiers from most senior to least; return the first match
    for tier_name, patterns in _TIER_PATTERNS:
        for pat in patterns:
            if pat.search(text):
                return tier_name

    return None


def get_seniority_tier(job_title: str, headline: str = "") -> Optional[str]:
    """
    Determine the seniority tier of a person based on their job title
    and optionally their LinkedIn headline.

    Returns one of: "c_suite", "founder", "president", "vp", "director",
    "head", "partner", "owner", "manager", "administrator", or None.

    The job_title is checked first (more specific), then headline as
    a fallback. Exclusion patterns are applied per-field — if the
    headline triggers an exclusion but the job_title is clean, the
    job_title result wins.
    """
    # Prefer job_title (usually more precise than headline)
    tier = _check_text(job_title)
    if tier is not None:
        return tier

    # Fallback to headline
    tier = _check_text(headline)
    if tier is not None:
        return tier

    return None


def is_senior(job_title: str, headline: str = "") -> bool:
    """
    Check whether a person holds a decision-maker role (Manager level or above).

    Uses both job_title and headline for detection. Returns True if any
    seniority tier is identified and no exclusion pattern matches.
    """
    return get_seniority_tier(job_title, headline) is not None


def meets_minimum_level(
    job_title: str,
    headline: str = "",
    minimum_level: str = "manager",
) -> bool:
    """
    Check whether a person's seniority meets or exceeds the specified minimum.

    For example, if minimum_level="director", then c_suite, founder, president,
    vp, and director all pass, but head/partner/owner/manager/administrator
    do not.

    Args:
        job_title: The person's job title.
        headline: Optional LinkedIn headline for fallback.
        minimum_level: The lowest acceptable tier (inclusive).

    Returns:
        True if the detected tier is at or above the minimum level.
        False if no tier is detected or it falls below the threshold.
    """
    tier = get_seniority_tier(job_title, headline)
    if tier is None:
        return False

    min_rank = _TIER_RANK.get(minimum_level, 8)  # default to manager
    detected_rank = _TIER_RANK.get(tier, 99)
    return detected_rank <= min_rank
