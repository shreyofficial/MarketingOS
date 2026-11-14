#!/usr/bin/env python3
"""
Anti-AI Checker -- Detects AI-generated patterns in B2B outreach copy.

Scans text for the telltale signals that make prospects instantly pattern-match
your outreach as AI-generated. Returns a score, per-pattern breakdown with line
numbers, and a pass/fail verdict.

Usage:
    python3 anti_ai_checker.py email.txt
    python3 anti_ai_checker.py email1.txt email2.txt
    echo "text" | python3 anti_ai_checker.py --stdin
    python3 anti_ai_checker.py email.txt --no-color
    python3 anti_ai_checker.py email.txt --json

Built by OsmoSync -- osmosync.com
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Hit:
    """A single detected AI pattern occurrence."""
    pattern_name: str
    penalty: int
    line_number: int
    matched_text: str
    suggestion: str


@dataclass
class CheckResult:
    """Full result for one piece of text."""
    total_score: int = 0
    hits: List[Hit] = field(default_factory=list)
    verdict: str = ""
    label: str = ""

    def add(self, hit: Hit) -> None:
        self.hits.append(hit)
        self.total_score += hit.penalty

    def finalize(self) -> None:
        self.total_score = min(self.total_score, 100)
        if self.total_score <= 15:
            self.verdict = "PASS"
            self.label = "Clean"
        elif self.total_score <= 30:
            self.verdict = "WARN"
            self.label = "Mild AI signals"
        elif self.total_score <= 50:
            self.verdict = "FAIL"
            self.label = "Likely AI-generated"
        else:
            self.verdict = "FAIL"
            self.label = "Obviously AI"


# ---------------------------------------------------------------------------
# Pattern definitions
# ---------------------------------------------------------------------------

# (pattern_name, penalty, compiled_regex_or_None, word_list_or_None, suggestion)
# When regex is provided it is used directly. When word_list is provided we
# build the match logic in the checker function.

EM_DASH_RE = re.compile(r"\u2014")  # —
DOUBLE_DASH_RE = re.compile(r" -- ")
CORPORATE_HEDGING_RE = re.compile(
    r"(?:it might be worth considering"
    r"|you may want to think about"
    r"|it could be beneficial"
    r"|it would be worth exploring"
    r"|you might consider"
    r"|it may be helpful)",
    re.IGNORECASE,
)
FILLER_OPENINGS_RE = re.compile(
    r"(?:I hope this (?:email |message )?finds you well"
    r"|I wanted to reach out"
    r"|I(?:'m| am) writing to"
    r"|I just wanted to"
    r"|I hope you(?:'re| are) (?:doing )?well)",
    re.IGNORECASE,
)
OVERQUALIFICATION_WORDS = [
    "leverage", "synergize", "optimize", "streamline", "utilize",
    "spearhead", "revolutionize", "empower", "facilitate",
]
OVERQUALIFICATION_RE = re.compile(
    r"\b(?:" + "|".join(OVERQUALIFICATION_WORDS) + r")\b",
    re.IGNORECASE,
)
GENERIC_CTA_RE = re.compile(
    r"(?:would love to connect"
    r"|let(?:'s| us) schedule a call"
    r"|happy to discuss"
    r"|would love to chat"
    r"|let(?:'s| us) hop on a call"
    r"|let me know if you(?:'d| would) like to connect"
    r"|i(?:'d| would) love to show you)",
    re.IGNORECASE,
)
ADVERB_STUFFING_WORDS = [
    "significantly", "dramatically", "incredibly", "absolutely",
    "essentially", "fundamentally", "remarkably", "tremendously",
    "substantially", "profoundly",
]
ADVERB_STUFFING_RE = re.compile(
    r"\b(?:" + "|".join(ADVERB_STUFFING_WORDS) + r")\b",
    re.IGNORECASE,
)
TRANSITION_OVERUSE_RE = re.compile(
    r"\b(?:Furthermore|Moreover|Additionally|In conclusion"
    r"|Consequently|Nevertheless|In addition|That being said"
    r"|With that in mind)\b",
)
COLON_BEFORE_LIST_RE = re.compile(
    r"(?:Here(?:'s| is) what we (?:can|will) do"
    r"|Consider the following"
    r"|Here(?:'s| is) (?:how|why|what)"
    r"|(?:The |Our )?(?:benefits|features|results) (?:include|are))"
    r"\s*:",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Checker
# ---------------------------------------------------------------------------

def check_text(text: str) -> CheckResult:
    """Run all 14 pattern checks against *text* and return a CheckResult."""
    result = CheckResult()
    lines = text.split("\n")
    total_words = len(text.split())

    # Helper: scan every line with a regex, emit hits
    def scan_re(
        pattern_name: str,
        penalty: int,
        regex: "re.Pattern[str]",
        suggestion: str,
    ) -> None:
        for idx, line in enumerate(lines, start=1):
            for m in regex.finditer(line):
                result.add(Hit(
                    pattern_name=pattern_name,
                    penalty=penalty,
                    line_number=idx,
                    matched_text=m.group(),
                    suggestion=suggestion,
                ))

    # 1. Em-dash (penalty 8)
    scan_re(
        "Em-dash usage",
        8,
        EM_DASH_RE,
        "Replace with a period + new sentence, a comma, or remove entirely.",
    )

    # 2. Corporate hedging (penalty 6)
    scan_re(
        "Corporate hedging",
        6,
        CORPORATE_HEDGING_RE,
        "Make a direct statement instead. Say what you mean.",
    )

    # 3. Filler openings (penalty 5)
    scan_re(
        "Filler opening",
        5,
        FILLER_OPENINGS_RE,
        "Delete it. Start with the actual point.",
    )

    # 4. Over-qualification words (penalty 4)
    scan_re(
        "Over-qualification",
        4,
        OVERQUALIFICATION_RE,
        "Use a plain verb: 'use', 'improve', 'simplify', 'combine'.",
    )

    # 5. Generic CTAs (penalty 5)
    scan_re(
        "Generic CTA",
        5,
        GENERIC_CTA_RE,
        "Ask about interest, not time: 'is this relevant to you right now?'",
    )

    # 6. Exclamation overuse (penalty 3)
    excl_count = 0
    excl_lines: List[Tuple[int, str]] = []
    for idx, line in enumerate(lines, start=1):
        count = line.count("!")
        if count > 0:
            excl_count += count
            excl_lines.append((idx, line.strip()))
    if excl_count >= 2:
        for ln, txt in excl_lines:
            result.add(Hit(
                pattern_name="Exclamation overuse",
                penalty=3,
                line_number=ln,
                matched_text=txt[:80] + ("..." if len(txt) > 80 else ""),
                suggestion="Remove exclamation marks. Calm confidence > excitement.",
            ))

    # 7. Parenthetical over-explanation (penalty 4)
    paren_hits: List[Tuple[int, str]] = []
    paren_re = re.compile(r"\([^)]{4,}\)")
    for idx, line in enumerate(lines, start=1):
        for m in paren_re.finditer(line):
            paren_hits.append((idx, m.group()))
    if len(paren_hits) > 2:
        for ln, txt in paren_hits:
            result.add(Hit(
                pattern_name="Parenthetical over-explanation",
                penalty=4,
                line_number=ln,
                matched_text=txt[:80],
                suggestion="Remove the parenthetical. If it matters, make it its own sentence.",
            ))

    # 8. Semicolon overuse (penalty 3)
    semicolons = []
    for idx, line in enumerate(lines, start=1):
        for m in re.finditer(r";", line):
            semicolons.append((idx, line.strip()))
    if total_words > 0:
        ratio = len(semicolons) / max(total_words / 100, 1)
        if ratio > 1:
            for ln, txt in semicolons:
                result.add(Hit(
                    pattern_name="Semicolon overuse",
                    penalty=3,
                    line_number=ln,
                    matched_text=txt[:80],
                    suggestion="Use a period instead. Semicolons read as overly formal.",
                ))

    # 9. List-heavy structure (penalty 4)
    list_re = re.compile(r"^\s*(?:[-*]|\d+[.)]) ")
    list_groups = 0
    in_list = False
    for line in lines:
        if list_re.match(line):
            if not in_list:
                list_groups += 1
                in_list = True
        else:
            in_list = False
    if list_groups > 2:
        # Find first list line for the hit
        for idx, line in enumerate(lines, start=1):
            if list_re.match(line):
                result.add(Hit(
                    pattern_name="List-heavy structure",
                    penalty=4,
                    line_number=idx,
                    matched_text=f"{list_groups} bullet/numbered lists detected",
                    suggestion="Outreach should read like a message, not a slide deck. Convert lists to prose.",
                ))
                break

    # 10. Adverb stuffing (penalty 5)
    scan_re(
        "Adverb stuffing",
        5,
        ADVERB_STUFFING_RE,
        "Delete the adverb. Let the verb do the work.",
    )

    # 11. Perfect grammar / zero contractions (penalty 4)
    if total_words >= 100:
        contraction_re = re.compile(
            r"\b(?:\w+'(?:t|re|ve|ll|d|s|m))\b", re.IGNORECASE
        )
        if not contraction_re.search(text):
            result.add(Hit(
                pattern_name="Zero contractions (stiff tone)",
                penalty=4,
                line_number=1,
                matched_text="(entire text -- no contractions found in 100+ words)",
                suggestion="Use contractions: 'don't', 'we're', 'it's'. Sounds human.",
            ))

    # 12. Transition word overuse (penalty 6)
    scan_re(
        "Transition word overuse",
        6,
        TRANSITION_OVERUSE_RE,
        "Delete the transition word. Start the sentence with the actual point.",
    )

    # 13. Colon-before-list (penalty 5)
    scan_re(
        "Colon-before-list pattern",
        5,
        COLON_BEFORE_LIST_RE,
        "Just say the thing. Don't announce it with a colon.",
    )

    # 14. Double-dash parenthetical (penalty 4)
    scan_re(
        "Double-dash parenthetical",
        4,
        DOUBLE_DASH_RE,
        "Replace with a comma or period. Same AI signal as em-dash.",
    )

    result.finalize()
    return result


# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------

class Colors:
    """ANSI color codes. Disabled when --no-color is set."""
    ENABLED = True

    @classmethod
    def _wrap(cls, code: str, text: str) -> str:
        if not cls.ENABLED:
            return text
        return f"\033[{code}m{text}\033[0m"

    @classmethod
    def red(cls, t: str) -> str:
        return cls._wrap("1;31", t)

    @classmethod
    def yellow(cls, t: str) -> str:
        return cls._wrap("1;33", t)

    @classmethod
    def green(cls, t: str) -> str:
        return cls._wrap("1;32", t)

    @classmethod
    def cyan(cls, t: str) -> str:
        return cls._wrap("1;36", t)

    @classmethod
    def bold(cls, t: str) -> str:
        return cls._wrap("1", t)

    @classmethod
    def dim(cls, t: str) -> str:
        return cls._wrap("2", t)


def format_result(result: CheckResult, source_label: str = "") -> str:
    """Format a CheckResult for terminal display."""
    out: List[str] = []
    divider = "-" * 60

    if source_label:
        out.append(Colors.bold(f"\n  {source_label}"))
    out.append(divider)

    if not result.hits:
        out.append(Colors.green("  No AI patterns detected. Copy looks human."))
    else:
        # Group hits by pattern name for cleaner output
        grouped: dict = {}
        for hit in result.hits:
            key = hit.pattern_name
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(hit)

        for pattern_name, hits in grouped.items():
            total_penalty = sum(h.penalty for h in hits)
            color_fn = Colors.red if total_penalty >= 8 else Colors.yellow
            count = len(hits)
            suffix = "s" if count != 1 else ""
            detail = "(+{} penalty, {} occurrence{})".format(total_penalty, count, suffix)
            out.append(
                "  {} {}".format(color_fn(pattern_name), Colors.dim(detail))
            )
            for hit in hits:
                out.append(
                    f"    Line {hit.line_number}: "
                    f"{Colors.dim(repr(hit.matched_text))}"
                )
            out.append(f"    {Colors.cyan('Fix:')} {hits[0].suggestion}")
            out.append("")

    out.append(divider)

    # Verdict
    score_str = f"Score: {result.total_score}/100"
    if result.verdict == "PASS":
        verdict_str = Colors.green(f"  {score_str}  [{result.label}]  PASS")
    elif result.verdict == "WARN":
        verdict_str = Colors.yellow(f"  {score_str}  [{result.label}]  WARNING")
    else:
        verdict_str = Colors.red(f"  {score_str}  [{result.label}]  FAIL")

    out.append(verdict_str)
    out.append("")
    return "\n".join(out)


def format_result_json(result: CheckResult, source_label: str = "") -> dict:
    """Return a JSON-serializable dict."""
    return {
        "source": source_label,
        "total_score": result.total_score,
        "verdict": result.verdict,
        "label": result.label,
        "hits": [
            {
                "pattern": h.pattern_name,
                "penalty": h.penalty,
                "line": h.line_number,
                "matched_text": h.matched_text,
                "suggestion": h.suggestion,
            }
            for h in result.hits
        ],
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Detect AI-generated patterns in B2B outreach copy.",
        epilog="Built by OsmoSync -- osmosync.com",
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="Text files to check.",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read text from stdin instead of files.",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable colorized output.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output results as JSON.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.no_color:
        Colors.ENABLED = False

    if not args.stdin and not args.files:
        parser.print_help()
        sys.exit(1)

    results = []

    if args.stdin:
        text = sys.stdin.read()
        r = check_text(text)
        results.append(("stdin", r))
    else:
        for filepath in args.files:
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    text = f.read()
            except FileNotFoundError:
                print(f"Error: file not found: {filepath}", file=sys.stderr)
                sys.exit(1)
            except IOError as e:
                print(f"Error reading {filepath}: {e}", file=sys.stderr)
                sys.exit(1)
            r = check_text(text)
            results.append((filepath, r))

    if args.json_output:
        json_out = [format_result_json(r, label) for label, r in results]
        print(json.dumps(json_out if len(json_out) > 1 else json_out[0], indent=2))
    else:
        for label, r in results:
            print(format_result(r, source_label=label))

    # Exit with non-zero if any result is FAIL
    if any(r.verdict == "FAIL" for _, r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
