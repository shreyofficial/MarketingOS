#!/usr/bin/env python3
"""
Sequence Builder -- Multi-touch B2B email sequence generator.

Generates cold outreach email sequences following Sendora's copy rules.
With an LLM API key, generates full copy. Without one, outputs structured
templates/outlines ready for manual writing.

Usage:
    python3 sequence_builder.py \\
        --proof "4 clients in 6 weeks" \\
        --icp "B2B SaaS founders, 50-200 employees" \\
        --offer "AI pipeline audit" \\
        --touchpoints 5

    python3 sequence_builder.py \\
        --proof "12 meetings in 2 weeks" \\
        --icp "fintech CTOs" \\
        --offer "outbound-as-a-service" \\
        --touchpoints 3 \\
        --provider openai \\
        --api-key sk-...

    python3 sequence_builder.py \\
        --proof "cut SDR cost by 60%" \\
        --icp "Series A startups" \\
        --offer "pipeline audit" \\
        --touchpoints 4 \\
        --output sequence.md

Built by Sendora AI -- sendora.ai
"""

import argparse
import json
import os
import sys
import textwrap
from datetime import datetime
from typing import List, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


# ---------------------------------------------------------------------------
# Copy rules (embedded so this script is self-contained)
# ---------------------------------------------------------------------------

COPY_RULES = """\
1. Never use em-dashes. Replace with periods, commas, or remove.
2. Lead with cost/outcome metrics, not features or automation claims.
3. Each channel works standalone. Never reference another channel.
4. CTAs ask about interest, not time: "is this relevant?" not "got 15 min?"
5. First sentence = the entire pitch. One sentence, full value.
6. No "we help companies." Show a specific result for a specific type of company.
7. Subject lines: 3-5 words, lowercase, look like a reply or internal forward.
8. Social proof = one number + one timeframe. "4 clients in 6 weeks."
9. Follow-ups blame yourself, not the prospect: "probably buried this."
10. SMS: casual, line breaks, 60-80 words for contextual, one-liner for nudges.\
"""

# ---------------------------------------------------------------------------
# Touchpoint archetypes
# ---------------------------------------------------------------------------

TOUCHPOINT_ARCHETYPES = [
    {
        "name": "The Opener",
        "angle": "Lead with the proof point. One metric, one result. First sentence IS the pitch.",
        "subject_style": "short, lowercase, looks like an internal forward",
        "cta_style": "Ask about relevance, not time",
        "tone": "direct, specific, no preamble",
        "spacing": "Day 1",
    },
    {
        "name": "The Proof Stack",
        "angle": "Different angle on the same proof point. Add a second data point or a contrast (what their current state probably looks like vs. the result).",
        "subject_style": "2-3 word reply-style",
        "cta_style": "Yes/no question about their current situation",
        "tone": "conversational, slightly more detail",
        "spacing": "Day 4-5",
    },
    {
        "name": "The Self-Blame Follow-up",
        "angle": "Acknowledge they didn't reply. Blame yourself (too long, bad timing, buried). Restate the pitch in one sentence.",
        "subject_style": "re: original subject",
        "cta_style": "Bad timing or wrong person?",
        "tone": "casual, self-deprecating, short",
        "spacing": "Day 8-10",
    },
    {
        "name": "The Case Study",
        "angle": "Tell a 3-sentence story about a specific client result. Name the company type, the problem, the outcome. No fluff.",
        "subject_style": "the [company type] story",
        "cta_style": "Dealing with something similar?",
        "tone": "narrative, grounded in specifics",
        "spacing": "Day 14-16",
    },
    {
        "name": "The Breakup",
        "angle": "Last touch. Short. Acknowledge you've sent a few messages. No guilt. Leave the door open.",
        "subject_style": "closing the loop",
        "cta_style": "No pressure, just closing this thread",
        "tone": "brief, respectful, zero desperation",
        "spacing": "Day 21-25",
    },
    {
        "name": "The Cost of Inaction",
        "angle": "Frame the problem as a cost they're paying right now by not solving it. Use math if possible.",
        "subject_style": "quick math",
        "cta_style": "Worth a conversation or not the right time?",
        "tone": "analytical, not pushy",
        "spacing": "Day 10-12",
    },
    {
        "name": "The Pattern Interrupt",
        "angle": "Break the expected format. Ask a genuine question about their business. Show you looked them up.",
        "subject_style": "saw [something specific]",
        "cta_style": "Genuine curiosity question",
        "tone": "casual, curious, human",
        "spacing": "Day 6-8",
    },
    {
        "name": "The Peer Comparison",
        "angle": "Reference what similar companies in their space are doing. Not name-dropping, just showing awareness of their market.",
        "subject_style": "[industry] trend",
        "cta_style": "Seeing the same thing on your end?",
        "tone": "informed, peer-level",
        "spacing": "Day 12-14",
    },
]


def get_archetype_sequence(n: int) -> list:
    """Return the best sequence of archetypes for n touchpoints."""
    if n <= 0:
        return []

    # Canonical orderings based on touchpoint count
    if n == 1:
        indices = [0]
    elif n == 2:
        indices = [0, 2]
    elif n == 3:
        indices = [0, 1, 2]
    elif n == 4:
        indices = [0, 1, 2, 4]
    elif n == 5:
        indices = [0, 1, 2, 3, 4]
    elif n == 6:
        indices = [0, 1, 6, 2, 3, 4]
    elif n == 7:
        indices = [0, 1, 6, 2, 5, 3, 4]
    else:
        # 8+: use all archetypes then repeat from middle
        indices = [0, 1, 6, 7, 2, 5, 3, 4]
        while len(indices) < n:
            indices.insert(-1, indices[len(indices) // 2])

    return [TOUCHPOINT_ARCHETYPES[i] for i in indices[:n]]


# ---------------------------------------------------------------------------
# Template generation (no LLM)
# ---------------------------------------------------------------------------

def generate_template(
    proof: str,
    icp: str,
    offer: str,
    touchpoints: int,
    sender_name: str,
) -> str:
    """Generate a structured template/outline when no LLM key is available."""
    archetypes = get_archetype_sequence(touchpoints)
    now = datetime.now().strftime("%Y-%m-%d")

    lines = [
        f"# Email Sequence: {offer}",
        f"",
        f"**Generated:** {now}",
        f"**ICP:** {icp}",
        f"**Proof point:** {proof}",
        f"**Offer:** {offer}",
        f"**Touchpoints:** {touchpoints}",
        f"**Sender:** {sender_name}",
        f"",
        f"---",
        f"",
        f"## Copy Rules (follow these exactly)",
        f"",
        COPY_RULES,
        f"",
        f"---",
        f"",
    ]

    for i, arch in enumerate(archetypes, start=1):
        lines.extend([
            f"## Touchpoint {i}: {arch['name']}",
            f"",
            f"**Send timing:** {arch['spacing']}",
            f"**Angle:** {arch['angle']}",
            f"**Subject line style:** {arch['subject_style']}",
            f"**CTA style:** {arch['cta_style']}",
            f"**Tone:** {arch['tone']}",
            f"",
            f"### Subject",
            f"",
            f"```",
            f"[write 3-5 words, lowercase, no caps, looks like: {arch['subject_style']}]",
            f"```",
            f"",
            f"### Body",
            f"",
            f"```",
        ])

        # Write a skeleton based on the archetype
        if i == 1:
            lines.extend([
                f"[First sentence: state the proof point for {icp}. This IS the pitch.]",
                f"",
                f"[1-2 sentences: what this means for them specifically]",
                f"",
                f"[CTA: ask about relevance, not time. Example: 'is {{{{offer}}}} relevant to you right now?']",
                f"",
                f"{{{{sender_first_name}}}}",
            ])
        elif "self-blame" in arch["name"].lower() or "follow-up" in arch["name"].lower():
            lines.extend([
                f"[First sentence: blame yourself for no reply. 'probably buried this' / 'my last note was too long']",
                f"",
                f"[One sentence: restate the core pitch using the proof point]",
                f"",
                f"[CTA: 'bad timing, or wrong person?']",
            ])
        elif "breakup" in arch["name"].lower():
            lines.extend([
                f"[1 sentence: acknowledge you've sent a few messages, no guilt]",
                f"",
                f"[1 sentence: restate value in the shortest possible way]",
                f"",
                f"[CTA: 'closing this thread. if timing changes, you know where to find me.']",
            ])
        elif "case study" in arch["name"].lower():
            lines.extend([
                f"[Sentence 1: name the company type and their problem]",
                f"[Sentence 2: what you did]",
                f"[Sentence 3: the specific result, with numbers]",
                f"",
                f"[CTA: 'dealing with something similar?']",
            ])
        else:
            lines.extend([
                f"[First sentence: {arch['angle']}]",
                f"",
                f"[1-2 supporting sentences using proof point: {proof}]",
                f"",
                f"[CTA: {arch['cta_style']}]",
            ])

        lines.extend([
            f"```",
            f"",
            f"---",
            f"",
        ])

    lines.extend([
        f"## Spacing Summary",
        f"",
        f"| Touchpoint | Type | Timing |",
        f"|------------|------|--------|",
    ])
    for i, arch in enumerate(archetypes, start=1):
        lines.append(f"| {i} | {arch['name']} | {arch['spacing']} |")

    lines.extend([
        f"",
        f"---",
        f"",
        f"## Validation Checklist",
        f"",
        f"Before sending, run each email through `anti_ai_checker.py` and verify:",
        f"",
        f"- [ ] Score is 15 or under (Clean)",
        f"- [ ] No em-dashes anywhere",
        f"- [ ] First sentence contains the full pitch",
        f"- [ ] CTA asks about interest, not time",
        f"- [ ] Subject line is 3-5 words, lowercase",
        f"- [ ] Social proof uses one number + one timeframe",
        f"- [ ] Each email works standalone (no cross-referencing)",
        f"",
        f"---",
        f"",
        f"*Built by Sendora AI -- sendora.ai*",
    ])

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# LLM generation
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are a B2B cold email copywriter for Sendora AI. You write outreach sequences \
that sound human, not AI-generated.

RULES (non-negotiable):
{rules}

You will be given a proof point, ICP, offer, and a touchpoint archetype. Write ONE \
email (subject + body) that follows the rules exactly.

Format your response as:
SUBJECT: [subject line here]

[email body here]

Do NOT include any meta-commentary, explanations, or notes. Just the email.\
""".format(rules=COPY_RULES)


def _call_openai(api_key: str, prompt: str) -> str:
    """Call OpenAI chat completions API using stdlib only."""
    body = json.dumps({
        "model": "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.8,
        "max_tokens": 600,
    }).encode("utf-8")

    req = Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def _call_anthropic(api_key: str, prompt: str) -> str:
    """Call Anthropic messages API using stdlib only."""
    body = json.dumps({
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 600,
        "system": SYSTEM_PROMPT,
        "messages": [
            {"role": "user", "content": prompt},
        ],
    }).encode("utf-8")

    req = Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["content"][0]["text"].strip()


def call_llm(provider: str, api_key: str, prompt: str) -> str:
    """Route to the correct LLM provider."""
    if provider == "openai":
        return _call_openai(api_key, prompt)
    elif provider == "anthropic":
        return _call_anthropic(api_key, prompt)
    else:
        raise ValueError(f"Unknown provider: {provider}. Use 'openai' or 'anthropic'.")


def generate_with_llm(
    proof: str,
    icp: str,
    offer: str,
    touchpoints: int,
    sender_name: str,
    provider: str,
    api_key: str,
) -> str:
    """Generate a full sequence using an LLM."""
    archetypes = get_archetype_sequence(touchpoints)
    now = datetime.now().strftime("%Y-%m-%d")

    lines = [
        f"# Email Sequence: {offer}",
        f"",
        f"**Generated:** {now}",
        f"**ICP:** {icp}",
        f"**Proof point:** {proof}",
        f"**Offer:** {offer}",
        f"**Touchpoints:** {touchpoints}",
        f"**Sender:** {sender_name}",
        f"**Generated with:** {provider}",
        f"",
        f"---",
        f"",
    ]

    for i, arch in enumerate(archetypes, start=1):
        prompt = textwrap.dedent(f"""\
            Write touchpoint {i} of a {touchpoints}-email cold outreach sequence.

            PROOF POINT: {proof}
            ICP: {icp}
            OFFER: {offer}
            SENDER NAME: {sender_name}

            TOUCHPOINT TYPE: {arch['name']}
            ANGLE: {arch['angle']}
            SUBJECT LINE STYLE: {arch['subject_style']}
            CTA STYLE: {arch['cta_style']}
            TONE: {arch['tone']}

            Write the subject line and email body. Keep it under 100 words.
            The first sentence of the body must contain the full pitch.
            Do NOT use em-dashes, semicolons, or exclamation marks.
            Do NOT start with "I hope this finds you well" or any filler.
            Use contractions naturally.
        """)

        print(f"  Generating touchpoint {i}/{touchpoints}: {arch['name']}...", file=sys.stderr)

        try:
            response = call_llm(provider, api_key, prompt)
        except (HTTPError, URLError, KeyError, json.JSONDecodeError) as e:
            response = f"[LLM ERROR: {e}. Write this touchpoint manually using the template below.]\n\nAngle: {arch['angle']}\nCTA: {arch['cta_style']}"

        lines.extend([
            f"## Touchpoint {i}: {arch['name']}",
            f"",
            f"**Send timing:** {arch['spacing']}",
            f"",
            f"```",
            response,
            f"```",
            f"",
            f"---",
            f"",
        ])

    lines.extend([
        f"## Spacing Summary",
        f"",
        f"| Touchpoint | Type | Timing |",
        f"|------------|------|--------|",
    ])
    for i, arch in enumerate(archetypes, start=1):
        lines.append(f"| {i} | {arch['name']} | {arch['spacing']} |")

    lines.extend([
        f"",
        f"---",
        f"",
        f"## Post-Generation Checklist",
        f"",
        f"Run each email through `anti_ai_checker.py` before sending.",
        f"Even LLM-generated copy needs a human pass. Check for:",
        f"",
        f"- [ ] Em-dashes (the LLM might sneak them in)",
        f"- [ ] Generic CTAs that ask for time instead of interest",
        f"- [ ] Filler openings",
        f"- [ ] Subject lines that are too long or capitalized",
        f"- [ ] Score above 15 on anti_ai_checker.py",
        f"",
        f"---",
        f"",
        f"*Built by Sendora AI -- sendora.ai*",
    ])

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate multi-touch B2B email sequences following Sendora copy rules.",
        epilog="Built by Sendora AI -- sendora.ai",
    )
    parser.add_argument(
        "--proof",
        required=True,
        help='Proof point / social proof. Example: "4 clients in 6 weeks"',
    )
    parser.add_argument(
        "--icp",
        required=True,
        help='ICP description. Example: "B2B SaaS founders, 50-200 employees"',
    )
    parser.add_argument(
        "--offer",
        required=True,
        help='What you are offering. Example: "AI pipeline audit"',
    )
    parser.add_argument(
        "--touchpoints",
        type=int,
        default=5,
        help="Number of email touchpoints (default: 5)",
    )
    parser.add_argument(
        "--sender",
        default="Shrey",
        help="Sender first name for sign-offs (default: Shrey)",
    )
    parser.add_argument(
        "--provider",
        choices=["openai", "anthropic"],
        default=None,
        help="LLM provider. If not set, checks env vars or outputs templates.",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="LLM API key. Can also be set via OPENAI_API_KEY or ANTHROPIC_API_KEY env vars.",
    )
    parser.add_argument(
        "--output", "-o",
        default=None,
        help="Output file path. If not set, prints to stdout.",
    )
    return parser


def resolve_llm_config(args) -> tuple:
    """Determine provider and API key from args and env vars. Returns (provider, key) or (None, None)."""
    provider = args.provider
    api_key = args.api_key

    # If provider explicitly set, find the key
    if provider and api_key:
        return provider, api_key

    if provider == "openai":
        api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if api_key:
            return "openai", api_key
    elif provider == "anthropic":
        api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if api_key:
            return "anthropic", api_key

    # Auto-detect from env vars
    if not provider and not api_key:
        openai_key = os.environ.get("OPENAI_API_KEY")
        anthropic_key = os.environ.get("ANTHROPIC_API_KEY")

        if openai_key:
            return "openai", openai_key
        if anthropic_key:
            return "anthropic", anthropic_key

    return None, None


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.touchpoints < 1 or args.touchpoints > 12:
        print("Error: touchpoints must be between 1 and 12.", file=sys.stderr)
        sys.exit(1)

    provider, api_key = resolve_llm_config(args)

    if provider and api_key:
        print(f"Using {provider} for copy generation...", file=sys.stderr)
        result = generate_with_llm(
            proof=args.proof,
            icp=args.icp,
            offer=args.offer,
            touchpoints=args.touchpoints,
            sender_name=args.sender,
            provider=provider,
            api_key=api_key,
        )
    else:
        print(
            "No LLM API key found. Generating structured templates.\n"
            "Set OPENAI_API_KEY or ANTHROPIC_API_KEY, or pass --provider and --api-key to generate full copy.",
            file=sys.stderr,
        )
        result = generate_template(
            proof=args.proof,
            icp=args.icp,
            offer=args.offer,
            touchpoints=args.touchpoints,
            sender_name=args.sender,
        )

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(result)
        print(f"\nSequence written to: {args.output}", file=sys.stderr)
    else:
        print(result)


if __name__ == "__main__":
    main()
