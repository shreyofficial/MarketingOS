# Stage 1: Market

Write content that drives inbound. Frameworks built from algorithm data, not guesses.

## Modules

### linkedin/
- `writing-principles.md` — 8 principles for posts that perform
- `algorithm-rules.yaml` — machine-readable posting rules from 1.8M post analysis
- `anti-patterns.md` — what kills engagement (data-backed)

### repurpose/
Turn one piece of content into platform-native derivatives.

```bash
python3 market/repurpose/repurpose.py content.txt --platforms linkedin,twitter,newsletter
```

Works without an API key (outputs structured outlines). Add an OpenAI or Anthropic key for generated content.

### youtube/
Video production pipeline: topic to script to recording guide to distribution.

```bash
python3 market/youtube/generate_package.py --topic "Your topic" --insight "Key insight" --audience "Target audience"
```

## Read More

- [PHILOSOPHY.md](PHILOSOPHY.md) — why stories beat frameworks, the consecutive format penalty, and AI content detection
