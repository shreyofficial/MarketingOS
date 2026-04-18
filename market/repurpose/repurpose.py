#!/usr/bin/env python3
"""
Content Repurposing Engine

Takes long-form content (blog post, transcript, newsletter) and generates
platform-native derivatives for LinkedIn, Twitter/X, newsletter, and Instagram.

With an LLM API key: generates actual content via API.
Without an API key: outputs structured outlines and transformation notes.

Usage:
    python3 repurpose.py content.txt --platforms linkedin,twitter,newsletter
    python3 repurpose.py content.txt --platforms all
    python3 repurpose.py content.txt --platforms linkedin --api-key sk-...
    python3 repurpose.py content.txt --platforms twitter --provider anthropic --api-key sk-ant-...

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


SCRIPT_DIR = Path(__file__).parent
TEMPLATE_DIR = SCRIPT_DIR / "templates"

PLATFORMS = ["linkedin", "twitter", "newsletter", "instagram"]

PLATFORM_LABELS = {
    "linkedin": "LinkedIn Post",
    "twitter": "Twitter/X Thread",
    "newsletter": "Newsletter Section",
    "instagram": "Instagram Caption",
}

TEMPLATE_FILES = {
    "linkedin": "linkedin_post.md",
    "twitter": "twitter_thread.md",
    "newsletter": "newsletter_section.md",
    "instagram": "instagram_caption.md",
}


def load_source(path: str) -> str:
    """Read source content from a file."""
    file_path = Path(path)
    if not file_path.exists():
        print(f"Error: file not found: {path}", file=sys.stderr)
        sys.exit(1)
    text = file_path.read_text(encoding="utf-8").strip()
    if not text:
        print(f"Error: file is empty: {path}", file=sys.stderr)
        sys.exit(1)
    return text


def load_template(platform: str) -> str:
    """Load the template for a given platform."""
    template_file = TEMPLATE_DIR / TEMPLATE_FILES[platform]
    if not template_file.exists():
        return ""
    return template_file.read_text(encoding="utf-8").strip()


def extract_key_elements(source: str) -> dict:
    """Extract structural elements from source content for outlining."""
    lines = source.split("\n")
    non_empty = [line.strip() for line in lines if line.strip()]

    # Rough heuristics for extracting structure
    word_count = len(source.split())
    first_paragraph = ""
    paragraphs = []
    current = []
    for line in lines:
        if line.strip():
            current.append(line.strip())
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))

    if paragraphs:
        first_paragraph = paragraphs[0]

    # Find lines that look like key points (contain numbers, colons, or strong statements)
    key_points = []
    for line in non_empty:
        stripped = line.lstrip("- *#0123456789.)")
        if stripped and (
            any(char.isdigit() for char in line[:5])
            or line.startswith("- ")
            or line.startswith("* ")
            or ": " in line[:60]
        ):
            key_points.append(stripped.strip())

    # Find lines with data (numbers, percentages, dollar amounts)
    data_points = []
    for line in non_empty:
        if any(
            indicator in line
            for indicator in ["%", "$", " x ", " X ", "meetings", "revenue", "cost"]
        ):
            data_points.append(line)

    return {
        "word_count": word_count,
        "paragraph_count": len(paragraphs),
        "first_paragraph": first_paragraph[:300],
        "key_points": key_points[:10],
        "data_points": data_points[:8],
        "paragraphs": paragraphs,
    }


def generate_outline(source: str, platform: str) -> str:
    """Generate a structured outline for a platform without using an API."""
    elements = extract_key_elements(source)
    template = load_template(platform)

    sections = []
    sections.append(f"# {PLATFORM_LABELS[platform]} -- Repurpose Outline")
    sections.append("")
    sections.append(f"Source: {elements['word_count']} words, {elements['paragraph_count']} paragraphs")
    sections.append("")

    if template:
        sections.append("## Template Reference")
        sections.append("")
        sections.append(template)
        sections.append("")

    sections.append("## Extracted Key Points")
    sections.append("")
    if elements["key_points"]:
        for point in elements["key_points"]:
            sections.append(f"- {point}")
    else:
        sections.append("- (No structured key points detected. Read source and extract manually.)")
    sections.append("")

    sections.append("## Data Points to Include")
    sections.append("")
    if elements["data_points"]:
        for dp in elements["data_points"]:
            sections.append(f"- {dp}")
    else:
        sections.append("- (No data points detected. Add specific numbers from the source.)")
    sections.append("")

    if platform == "linkedin":
        sections.append("## Transformation Notes")
        sections.append("")
        sections.append("1. HOOK: Extract the single most surprising or contrarian claim from the source.")
        sections.append("   Candidate from first paragraph:")
        sections.append(f"   > {elements['first_paragraph'][:200]}...")
        sections.append("")
        sections.append("2. GAP: Identify the common assumption the source contradicts.")
        sections.append("3. SHIFT: Find the 'aha' moment where the source reveals the real answer.")
        sections.append("4. BUILD: Use 1-2 data points with context (comparison or implication).")
        sections.append("5. CLOSE: Write a punchy, quotable final line. No CTA unless genuine question.")
        sections.append("6. FORMAT: Max 2-3 lines per paragraph. No emojis. No hashtags inline.")
        sections.append("")
        sections.append("Target length: 800-1200 characters.")

    elif platform == "twitter":
        sections.append("## Transformation Notes")
        sections.append("")
        sections.append("1. THREAD HOOK (Tweet 1): Must be self-contained and compelling alone.")
        sections.append("   Best candidate insight:")
        if elements["data_points"]:
            sections.append(f"   > {elements['data_points'][0]}")
        else:
            sections.append(f"   > {elements['first_paragraph'][:200]}...")
        sections.append("")
        sections.append("2. Break into 4-8 tweets. Each tweet = one idea.")
        sections.append("3. Use data points as standalone tweets (they get the most retweets).")
        sections.append("4. Final tweet: Summary + subtle CTA (follow, repost, bookmark).")
        sections.append("5. Each tweet under 280 characters. Leave room for quote-retweet context.")
        sections.append("")
        sections.append("Target: 5-8 tweets.")

    elif platform == "newsletter":
        sections.append("## Transformation Notes")
        sections.append("")
        sections.append("1. SECTION HEADER: Clear, benefit-oriented. Not clever, not vague.")
        sections.append("2. OPENING LINE: Connects to the reader's situation directly.")
        sections.append("3. BODY: 150-300 words. One core insight, supported by one example.")
        sections.append("4. Use the strongest data point from the source as the proof.")
        sections.append("5. TRANSITION: End with a sentence that connects to the next section or the overall edition theme.")
        sections.append("6. No emojis. Short paragraphs. Mobile-optimized.")
        sections.append("")
        sections.append("Target: 150-300 words.")

    elif platform == "instagram":
        sections.append("## Transformation Notes")
        sections.append("")
        sections.append("1. HOOK (first line): Must work as the preview text under the image.")
        sections.append("   Under 125 characters (Instagram truncates the rest).")
        sections.append("2. BODY: 3-5 short paragraphs. Conversational. Direct.")
        sections.append("3. One key insight from the source. Do not try to cover everything.")
        sections.append("4. End with a question or conversation starter (Instagram rewards comments).")
        sections.append("5. Hashtags: 5-15, in a separate block below a line break.")
        sections.append("6. Total: under 2,200 characters (Instagram hard limit).")
        sections.append("")
        sections.append("Target: 400-800 characters before hashtags.")

    return "\n".join(sections)


def build_api_prompt(source: str, platform: str) -> str:
    """Build the prompt for LLM content generation."""
    template = load_template(platform)

    prompt_parts = []
    prompt_parts.append(
        "You are a B2B content repurposing specialist. You take long-form source content "
        "and transform it into platform-native content that follows strict rules."
    )
    prompt_parts.append("")
    prompt_parts.append("RULES:")
    prompt_parts.append("- Never use emojis")
    prompt_parts.append("- Never use em-dashes")
    prompt_parts.append("- Write in personal, direct voice (not corporate)")
    prompt_parts.append("- Every piece must work standalone (reader has no other context)")
    prompt_parts.append("- Lead with specific results and numbers, not features or generalities")
    prompt_parts.append("- Make numbers feel real by adding context or comparison")
    prompt_parts.append("")

    if platform == "linkedin":
        prompt_parts.append("PLATFORM: LinkedIn")
        prompt_parts.append("FORMAT: Single post, 800-1200 characters")
        prompt_parts.append("STRUCTURE: HOOK (bold claim) > GAP (wrong assumption) > SHIFT (aha moment) > BUILD (evidence) > CLOSE (punchy line)")
        prompt_parts.append("- Max 2-3 lines per paragraph")
        prompt_parts.append("- No hashtags inline. Add 3-5 at the very end if desired.")
        prompt_parts.append("- No CTA unless it is a genuine question about the reader's situation")
        prompt_parts.append("- First 2 lines must stop the scroll independently")

    elif platform == "twitter":
        prompt_parts.append("PLATFORM: Twitter/X")
        prompt_parts.append("FORMAT: Thread of 5-8 tweets, each under 280 characters")
        prompt_parts.append("- Tweet 1 must be compelling standalone (it appears in feeds without the thread)")
        prompt_parts.append("- One idea per tweet")
        prompt_parts.append("- Data points get their own tweets")
        prompt_parts.append("- Final tweet: summary + soft CTA (follow/bookmark/repost)")
        prompt_parts.append("- Number tweets: 1/, 2/, etc.")

    elif platform == "newsletter":
        prompt_parts.append("PLATFORM: Newsletter section")
        prompt_parts.append("FORMAT: 150-300 words, meant to be embedded in a larger edition")
        prompt_parts.append("- Clear section header")
        prompt_parts.append("- Opening line connects to reader's reality")
        prompt_parts.append("- One core insight, one supporting example")
        prompt_parts.append("- Transition sentence at the end")
        prompt_parts.append("- Short paragraphs, mobile-optimized")

    elif platform == "instagram":
        prompt_parts.append("PLATFORM: Instagram")
        prompt_parts.append("FORMAT: Caption, 400-800 characters + hashtag block")
        prompt_parts.append("- First line under 125 characters (preview truncation)")
        prompt_parts.append("- Conversational, direct")
        prompt_parts.append("- One key insight only")
        prompt_parts.append("- End with a question or conversation starter")
        prompt_parts.append("- 5-15 hashtags in a separate block after a line break")
        prompt_parts.append("- Total under 2,200 characters")

    if template:
        prompt_parts.append("")
        prompt_parts.append("TEMPLATE REFERENCE:")
        prompt_parts.append(template)

    prompt_parts.append("")
    prompt_parts.append("SOURCE CONTENT:")
    prompt_parts.append(source)
    prompt_parts.append("")
    prompt_parts.append(
        f"Generate the {PLATFORM_LABELS[platform]} now. Output ONLY the final content, "
        "no commentary or explanation."
    )

    return "\n".join(prompt_parts)


def call_openai(prompt: str, api_key: str) -> str:
    """Call OpenAI API using stdlib only."""
    url = "https://api.openai.com/v1/chat/completions"
    payload = json.dumps({
        "model": "gpt-4o",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": 2000,
    }).encode("utf-8")

    req = Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {api_key}")

    try:
        with urlopen(req, timeout=60) as resp:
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
    """Call Anthropic API using stdlib only."""
    url = "https://api.anthropic.com/v1/messages"
    payload = json.dumps({
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 2000,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")

    req = Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("x-api-key", api_key)
    req.add_header("anthropic-version", "2023-06-01")

    try:
        with urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["content"][0]["text"].strip()
    except HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        print(f"Anthropic API error ({e.code}): {body}", file=sys.stderr)
        sys.exit(1)
    except URLError as e:
        print(f"Network error: {e.reason}", file=sys.stderr)
        sys.exit(1)


def generate_with_api(source: str, platform: str, provider: str, api_key: str) -> str:
    """Generate content using an LLM API."""
    prompt = build_api_prompt(source, platform)

    if provider == "openai":
        return call_openai(prompt, api_key)
    elif provider == "anthropic":
        return call_anthropic(prompt, api_key)
    else:
        print(f"Unknown provider: {provider}. Use 'openai' or 'anthropic'.", file=sys.stderr)
        sys.exit(1)


def resolve_platforms(platform_arg: str) -> list:
    """Parse the --platforms argument into a list of platform names."""
    if platform_arg.lower() == "all":
        return PLATFORMS[:]

    requested = [p.strip().lower() for p in platform_arg.split(",")]
    invalid = [p for p in requested if p not in PLATFORMS]
    if invalid:
        print(
            f"Unknown platform(s): {', '.join(invalid)}. "
            f"Valid options: {', '.join(PLATFORMS)}, all",
            file=sys.stderr,
        )
        sys.exit(1)
    return requested


def main():
    parser = argparse.ArgumentParser(
        description="Repurpose long-form content into platform-native derivatives.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples:
              python3 repurpose.py blog_post.txt --platforms linkedin,twitter
              python3 repurpose.py transcript.txt --platforms all
              python3 repurpose.py newsletter.txt --platforms linkedin --api-key sk-...
              python3 repurpose.py article.txt --platforms twitter --provider anthropic

            Without an API key, outputs structured outlines.
            With an API key, generates actual content via LLM.
        """),
    )
    parser.add_argument("source", help="Path to source content file (text, markdown, transcript)")
    parser.add_argument(
        "--platforms",
        required=True,
        help="Comma-separated platforms: linkedin, twitter, newsletter, instagram, or 'all'",
    )
    parser.add_argument("--api-key", default=None, help="LLM API key (or set OPENAI_API_KEY / ANTHROPIC_API_KEY)")
    parser.add_argument(
        "--provider",
        default=None,
        choices=["openai", "anthropic"],
        help="API provider (default: openai, or set REPURPOSE_PROVIDER)",
    )
    parser.add_argument("--output-dir", default=None, help="Directory to write output files (default: print to stdout)")

    args = parser.parse_args()

    # Resolve API key and provider
    api_key = args.api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    provider = args.provider or os.environ.get("REPURPOSE_PROVIDER", "openai")

    if not args.api_key and not args.provider:
        # Auto-detect provider from available env vars
        if os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
            provider = "anthropic"
            api_key = os.environ["ANTHROPIC_API_KEY"]
        elif os.environ.get("OPENAI_API_KEY"):
            provider = "openai"
            api_key = os.environ["OPENAI_API_KEY"]

    use_api = api_key is not None
    platforms = resolve_platforms(args.platforms)
    source = load_source(args.source)

    if args.output_dir:
        out_dir = Path(args.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

    mode_label = f"API ({provider})" if use_api else "outline"
    print(f"Repurposing: {args.source}", file=sys.stderr)
    print(f"Mode: {mode_label}", file=sys.stderr)
    print(f"Platforms: {', '.join(platforms)}", file=sys.stderr)
    print("", file=sys.stderr)

    for platform in platforms:
        print(f"--- Generating: {PLATFORM_LABELS[platform]} ---", file=sys.stderr)

        if use_api:
            content = generate_with_api(source, platform, provider, api_key)
        else:
            content = generate_outline(source, platform)

        if args.output_dir:
            ext = "md" if not use_api else "txt"
            out_file = Path(args.output_dir) / f"{platform}.{ext}"
            out_file.write_text(content + "\n", encoding="utf-8")
            print(f"  Written to: {out_file}", file=sys.stderr)
        else:
            separator = "=" * 60
            print(f"\n{separator}")
            print(f"  {PLATFORM_LABELS[platform]}")
            print(f"{separator}\n")
            print(content)
            print()

    print("Done.", file=sys.stderr)


if __name__ == "__main__":
    main()
