#!/usr/bin/env python3
"""
YouTube Video Production Package Generator

Given a topic, key insight, and target audience, generates a complete
video production package: script, resource list, and recording guide.

With an LLM API key: generates a full script and detailed package.
Without an API key: generates a structured outline template.

Usage:
    python3 generate_package.py --topic "How to build an AI lead pipeline" \\
        --insight "Headlines save 50% on enrichment costs" \\
        --audience "B2B founders"

    python3 generate_package.py --topic "Cold email is dead" \\
        --insight "Reply rates dropped 60% in 2 years" \\
        --audience "Sales leaders" \\
        --api-key sk-...

Environment variables (alternative to flags):
    OPENAI_API_KEY      OpenAI API key
    ANTHROPIC_API_KEY   Anthropic API key
    REPURPOSE_PROVIDER  "openai" or "anthropic" (default: openai)
"""

import argparse
import json
import os
import sys
import textwrap
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError


def build_outline(topic: str, insight: str, audience: str) -> str:
    """Generate a structured outline template without an API."""
    lines = []
    lines.append(f"# Video Production Package: {topic}")
    lines.append("")
    lines.append(f"**Audience:** {audience}")
    lines.append(f"**Key Insight:** {insight}")
    lines.append(f"**Generated:** outline mode (no API key)")
    lines.append("")

    # Topic brief
    lines.append("---")
    lines.append("")
    lines.append("## Topic Brief")
    lines.append("")
    lines.append(f"TOPIC: {topic}")
    lines.append(f"ANGLE: [Fill in: what makes this take different from existing videos]")
    lines.append(f"AUDIENCE: {audience}")
    lines.append(f"OUTCOME: [Fill in: what the viewer can do after watching]")
    lines.append(f"FORMAT: [tutorial / breakdown / case study / opinion]")
    lines.append("")

    # Script outline
    lines.append("---")
    lines.append("")
    lines.append("## Script Outline")
    lines.append("")

    lines.append("### HOOK (0:00-0:30)")
    lines.append("")
    lines.append(f"Core claim to open with: {insight}")
    lines.append("")
    lines.append("Options:")
    lines.append(f"- Lead with result: \"[Specific outcome related to: {insight}]\"")
    lines.append(f"- Lead with problem: \"[Common mistake that {audience} make related to {topic}]\"")
    lines.append(f"- Lead with contrarian take: \"[Conventional wisdom about {topic} that is wrong]\"")
    lines.append("")
    lines.append("[Choose one. Write the exact opening line.]")
    lines.append("")

    lines.append("### CONTEXT (0:30-2:00)")
    lines.append("")
    lines.append("Talking points:")
    lines.append(f"- Who this applies to: {audience}")
    lines.append(f"- What most people currently do: [the conventional approach to {topic}]")
    lines.append("- Why that approach is failing: [specific reason or data point]")
    lines.append(f"- Preview of the alternative: [tease the insight: {insight}]")
    lines.append("")

    lines.append("### BUILD (2:00-8:00)")
    lines.append("")
    lines.append("Break the core content into 3-5 discrete steps or segments:")
    lines.append("")
    lines.append("**Step 1: [Title]**")
    lines.append("- What to show on screen: [describe]")
    lines.append("- Key points: [list]")
    lines.append("")
    lines.append("**Step 2: [Title]**")
    lines.append("- What to show on screen: [describe]")
    lines.append("- Key points: [list]")
    lines.append("")
    lines.append("**Step 3: [Title]**")
    lines.append("- What to show on screen: [describe]")
    lines.append("- Key points: [list]")
    lines.append("")
    lines.append("[Add more steps as needed. One concept per step.]")
    lines.append("")

    lines.append("### RESULT (8:00-9:00)")
    lines.append("")
    lines.append(f"Key result to present: {insight}")
    lines.append("- Before state: [what it looked like without this approach]")
    lines.append("- After state: [what it looked like with this approach]")
    lines.append("- Specific numbers: [fill in]")
    lines.append("- Time frame: [fill in]")
    lines.append("- Caveats: [any conditions or limitations]")
    lines.append("")

    lines.append("### CTA (9:00-9:30)")
    lines.append("")
    lines.append("Pick ONE:")
    lines.append("- Subscribe (if building a series)")
    lines.append("- Watch next video (if part of a sequence)")
    lines.append("- Download resource (if there is a lead magnet)")
    lines.append("- Comment with a question (if optimizing for engagement)")
    lines.append("")
    lines.append("[Write the exact CTA line.]")
    lines.append("")

    # Resource list
    lines.append("---")
    lines.append("")
    lines.append("## Resource Checklist")
    lines.append("")
    lines.append(f"VIDEO: {topic}")
    lines.append("DATE: [recording date]")
    lines.append("")
    lines.append("TOOLS SHOWN:")
    lines.append("- [tool name] v[version] -- [URL]")
    lines.append("")
    lines.append("SCREEN RECORDINGS NEEDED:")
    lines.append("- [description of each screen recording segment]")
    lines.append("")
    lines.append("DATA POINTS:")
    lines.append(f"- {insight} -- [source] -- [date verified]")
    lines.append("- [additional stats] -- [source]")
    lines.append("")
    lines.append("CODE/CONFIGS:")
    lines.append("- [description] -- [file path]")
    lines.append("")
    lines.append("LINKS FOR DESCRIPTION:")
    lines.append("- [anchor text] -- [URL]")
    lines.append("")

    # Recording guide
    lines.append("---")
    lines.append("")
    lines.append("## Recording Guide")
    lines.append("")
    lines.append("### Pre-Record Checklist")
    lines.append("")
    lines.append("```")
    lines.append("ENVIRONMENT:")
    lines.append("[ ] Quiet room, no background noise")
    lines.append("[ ] Lighting consistent")
    lines.append("[ ] Camera at eye level")
    lines.append("")
    lines.append("TECHNICAL:")
    lines.append("[ ] Screen recording software running")
    lines.append("[ ] Microphone tested")
    lines.append("[ ] All notifications silenced")
    lines.append("[ ] Only necessary browser tabs open")
    lines.append("[ ] All demos tested in last 24 hours")
    lines.append("[ ] Script open on second screen")
    lines.append("")
    lines.append("ENERGY:")
    lines.append("[ ] Water nearby")
    lines.append("[ ] Voice warmed up (read hook 3x)")
    lines.append("```")
    lines.append("")
    lines.append("### Section-by-Section")
    lines.append("")
    lines.append("**HOOK:** Deliver word-for-word. Record 2-3 takes. Pick best energy.")
    lines.append("**CONTEXT:** Conversational from talking points. Under 90 seconds.")
    lines.append("**BUILD:** One take per step. Narrate while showing. Pause between steps.")
    lines.append("**RESULT:** Numbers with confidence. Data on screen.")
    lines.append("**CTA:** Under 20 seconds. One action. Be specific.")
    lines.append("")

    # Distribution chain
    lines.append("---")
    lines.append("")
    lines.append("## Distribution Chain (Post-Production)")
    lines.append("")
    lines.append("After publishing, create these 4 derivative pieces:")
    lines.append("")
    lines.append(f"1. **LinkedIn Post:** Reframe the core insight ({insight}) using HOOK > GAP > SHIFT > BUILD > CLOSE structure. Link to video in first comment.")
    lines.append("2. **Newsletter Section:** 150-300 words. Most actionable insight from the video. One proof point.")
    lines.append("3. **Short-Form Reel:** Identify the best 30-60 second segment. Add hook text overlay and CTA overlay.")
    lines.append("4. **Community Post:** 3-5 sentences. Ask a discussion question. Include video link.")
    lines.append("")

    return "\n".join(lines)


def build_api_prompt(topic: str, insight: str, audience: str) -> str:
    """Build the LLM prompt for full package generation."""
    prompt = textwrap.dedent(f"""\
        You are a B2B video production specialist. Generate a complete YouTube video
        production package for the following:

        TOPIC: {topic}
        KEY INSIGHT: {insight}
        TARGET AUDIENCE: {audience}

        Generate ALL of the following sections:

        1. TOPIC BRIEF (topic, angle, audience, outcome, format)

        2. FULL SCRIPT following this structure:
           - HOOK (0:00-0:30): Bold opening claim or result. Word-for-word script.
           - CONTEXT (0:30-2:00): Talking points for why this matters now.
           - BUILD (2:00-8:00): 3-5 steps/segments. For each: what to show on screen + key talking points.
           - RESULT (8:00-9:00): Specific numbers, before/after, timeframe.
           - CTA (9:00-9:30): One action, word-for-word.

        3. RESOURCE CHECKLIST: Tools, screen recordings needed, data points with sources, links for description.

        4. RECORDING GUIDE: Pre-record checklist + section-by-section recording notes.

        5. DISTRIBUTION CHAIN: Brief for each of the 4 derivative pieces:
           - LinkedIn post draft (using HOOK > GAP > SHIFT > BUILD > CLOSE)
           - Newsletter section (150-300 words)
           - Reel brief (timestamp, hook overlay, CTA overlay)
           - Community post (3-5 sentences + discussion question)

        RULES:
        - No emojis
        - No em-dashes
        - Personal voice, not corporate
        - All numbers must include context or comparison
        - Be specific. No placeholder language like "significant results" or "improved outcomes."
        - Write the script as if the creator will read it on recording day with no additional prep.
    """)
    return prompt


def call_openai(prompt: str, api_key: str) -> str:
    """Call OpenAI API."""
    url = "https://api.openai.com/v1/chat/completions"
    payload = json.dumps({
        "model": "gpt-4o",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": 4000,
    }).encode("utf-8")

    req = Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {api_key}")

    try:
        with urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"].strip()
    except HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        print(f"OpenAI API error ({e.code}): {body}", file=sys.stderr)
        sys.exit(1)
    except URLError as e:
        print(f"Network error: {e.reason}", file=sys.stderr)
        sys.exit(1)


def call_anthropic(prompt: str, api_key: str) -> str:
    """Call Anthropic API."""
    url = "https://api.anthropic.com/v1/messages"
    payload = json.dumps({
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 4000,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")

    req = Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("x-api-key", api_key)
    req.add_header("anthropic-version", "2023-06-01")

    try:
        with urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["content"][0]["text"].strip()
    except HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        print(f"Anthropic API error ({e.code}): {body}", file=sys.stderr)
        sys.exit(1)
    except URLError as e:
        print(f"Network error: {e.reason}", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Generate a YouTube video production package.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples:
              python3 generate_package.py --topic "How to build an AI lead pipeline" \\
                  --insight "Headlines save 50% on enrichment costs" \\
                  --audience "B2B founders"

              python3 generate_package.py --topic "Cold email is dead" \\
                  --insight "Reply rates dropped 60% in 2 years" \\
                  --audience "Sales leaders" --api-key sk-...

            Without an API key, outputs a structured outline template.
            With an API key, generates a full production package via LLM.
        """),
    )
    parser.add_argument("--topic", required=True, help="Video topic or working title")
    parser.add_argument("--insight", required=True, help="The key insight or data point the video is built around")
    parser.add_argument("--audience", required=True, help="Target audience (e.g., 'B2B founders', 'Sales leaders')")
    parser.add_argument("--api-key", default=None, help="LLM API key (or set OPENAI_API_KEY / ANTHROPIC_API_KEY)")
    parser.add_argument(
        "--provider",
        default=None,
        choices=["openai", "anthropic"],
        help="API provider (default: openai)",
    )
    parser.add_argument("--output", default=None, help="Output file path (default: print to stdout)")

    args = parser.parse_args()

    # Resolve API key and provider
    api_key = args.api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    provider = args.provider or os.environ.get("REPURPOSE_PROVIDER", "openai")

    if not args.api_key and not args.provider:
        if os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
            provider = "anthropic"
            api_key = os.environ["ANTHROPIC_API_KEY"]
        elif os.environ.get("OPENAI_API_KEY"):
            provider = "openai"
            api_key = os.environ["OPENAI_API_KEY"]

    use_api = api_key is not None

    mode_label = f"API ({provider})" if use_api else "outline"
    print(f"Topic: {args.topic}", file=sys.stderr)
    print(f"Insight: {args.insight}", file=sys.stderr)
    print(f"Audience: {args.audience}", file=sys.stderr)
    print(f"Mode: {mode_label}", file=sys.stderr)
    print("", file=sys.stderr)

    if use_api:
        prompt = build_api_prompt(args.topic, args.insight, args.audience)
        if provider == "openai":
            content = call_openai(prompt, api_key)
        elif provider == "anthropic":
            content = call_anthropic(prompt, api_key)
        else:
            print(f"Unknown provider: {provider}", file=sys.stderr)
            sys.exit(1)
    else:
        content = build_outline(args.topic, args.insight, args.audience)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content + "\n", encoding="utf-8")
        print(f"Written to: {args.output}", file=sys.stderr)
    else:
        print(content)

    print("Done.", file=sys.stderr)


if __name__ == "__main__":
    main()
