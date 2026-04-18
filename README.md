# MarketingOS

The open-source pipeline that turns strangers into customers.

Built and battle-tested at [Sendora AI](https://sendora.ai), where we generated **4M+ impressions** and **20,000+ leads** in the last few months using this exact system.

| Stage | What it does | Modules |
|---|---|---|
| **Market** | Content frameworks built from 20,000+ posts of data. Stop posting and praying, start pulling real inbound. | `linkedin` · `repurpose` · `youtube` · `seo` |
| **Convert** | Raw lead dumps in. Ranked, ICP-qualified pipeline out. Sales only calls the 5% worth their time. | `normalize` · `dedup` · `enrich` · `filter` · `route` |
| **Engage** | Outreach that doesn't read like ChatGPT. Call + Email + SMS fired as one coordinated touchpoint. | `copy` · `touchpoints` · `psychology` |
| **Nurture** | Catches the buyer who doesn't convert today. Welcome sequences, engagement scoring, newsletter sync. | `import` · `sync` · `welcome` · `segment` |
| **Agent** | Identity layer for your AI. Soul, permissions, memory. Makes it a consistent employee, not a random tool. | `SOUL` · `PERMISSIONS` · `BOOTSTRAP` · `MEMORY` |

---

This is not a collection of AI prompts. This is the actual marketing pipeline we generalized and open-sourced. Four stages. Real code. Connected systems.

```
  MARKET           CONVERT           ENGAGE           NURTURE
  ------           -------           ------           -------
  [content]   -->  [pipeline]   -->  [outreach]  -->  [newsletter]
  stories          normalize         email            welcome seq
  algorithm        filter            copy rules       engagement
  repurpose        enrich            cadence          scoring
                   dedup
                   route
```

Each stage feeds the next. Every module works standalone, but they connect into a full pipeline when you need it.

---

## Get Running in 5 Minutes

**Zero API keys required.** The core pipeline runs on local CSV data.

```bash
# Clone
git clone https://github.com/shreyofficial/MarketingOS.git
cd MarketingOS

# Normalize messy lead data (works on ANY CSV format)
make normalize

# Filter by your ICP
make filter

# Check your outreach copy for AI patterns
make check-copy
```

That's it. The normalizer auto-detects column headers, handles encoding issues, and outputs clean data.

---

## What's Inside

### Stage 1: Market — Content Production Engine

Write content that actually drives inbound. Not prompts. Frameworks built from 1.8M posts of algorithm data.

- `market/linkedin/` — Writing principles, algorithm rules (YAML), anti-patterns
- `market/repurpose/` — Turn 1 piece of content into platform-native derivatives
- `market/youtube/` — Video production pipeline (1 video into 4+ content pieces)
- `market/seo/` — SEO ops: keyword research, on-page optimization, content briefs for search intent

[Read the writing principles](market/linkedin/writing-principles.md) | [Algorithm data](market/linkedin/algorithm-rules.yaml)

### Stage 2: Convert — Lead Pipeline

Take raw lead data from any source and run it through multi-stage qualification.

- `convert/normalize/` — Universal CSV normalizer (handles 200+ header variations)
- `convert/filter/` — Configurable ICP filtering with the "missing vs. bad data" distinction
- `convert/enrich/` — Free headline parsing before paid API calls (saves 50%+ on enrichment)
- `convert/dedup/` — Multi-level deduplication (within-batch, cross-file, against history)
- `convert/route/` — Route qualified leads to outreach, newsletter tier to nurture, rejected to analytics

[Read why "missing data != bad data"](convert/PHILOSOPHY.md)

### Stage 3: Engage — Outreach System

Multi-channel outreach that gets replies. Real copy rules, not templates.

- `engage/copy/` — Anti-AI pattern checker, copy rules, sequence builder
- `engage/touchpoints/` — Bundled touchpoint model (Call + Email + SMS together)
- `engage/psychology/` — Sales narrative arc, objection handling framework

[Try the anti-AI checker](engage/copy/anti_ai_checker.py) | [Read the copy rules](engage/copy/copy_rules.md)

### Stage 4: Nurture — Newsletter and Engagement

Automated subscriber management with engagement scoring and welcome sequences.

- `nurture/import/` — Bulk import with parallel tagging
- `nurture/sync/` — Bidirectional sync between DB and newsletter platform
- `nurture/welcome/` — Time-optimized welcome sequence with send-window logic
- `nurture/segment/` — Tier leads by qualification signals for targeted campaigns

### Agent — AI Employee Framework

Give your AI agent a persistent identity, permissions, and memory. Not a system prompt. A soul.

- `agent/SOUL.example.md` — Identity template
- `agent/PERMISSIONS.md` — 4-tier escalation system
- `agent/BOOTSTRAP.md` — Session startup sequence
- `agent/MEMORY.md` — Persistent memory architecture

[Read "Why Your AI Needs a Soul"](agent/README.md)

---

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for how the four stages connect and data flows between them.

---

## Configuration

One file. Not fifteen `.env` files.

```bash
cp config.example.yaml config.yaml
```

Edit `config.yaml` with your company name and ICP. Everything else defaults to zero-API-key mode.

```yaml
company:
  name: "Your Company"
  icp:
    geo: [US, CA, GB, DE, FR]
    seniority_min: "manager"
```

See [config.example.yaml](config.example.yaml) for the full reference.

---

## Requirements

- Python 3.9+
- Zero external dependencies for core modules (stdlib only)
- Optional: one LLM API key (OpenAI or Anthropic) for content generation features
- Optional: email verification API key for production email validation

---

## License

MIT

---

Built by [Sendora AI](https://sendora.ai)
