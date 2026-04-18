# Stage 3: Engage

Multi-channel outreach that gets replies. Copy rules and cadence design, not templates.

## Modules

### copy/
- `anti_ai_checker.py` — detect AI writing patterns in outreach copy (14 checks)
- `copy_rules.md` — 10 rules for outreach that reads as human
- `sequence_builder.py` — generate multi-touch email sequences

```bash
python3 engage/copy/anti_ai_checker.py email.txt
echo "your copy here" | python3 engage/copy/anti_ai_checker.py --stdin
python3 engage/copy/sequence_builder.py --proof "4 clients in 6 weeks" --icp "B2B SaaS" --offer "AI audit" --touchpoints 5
```

### touchpoints/
The bundled touchpoint model: Call + Email + SMS together, not sequential.

- `bundled_model.md` — the philosophy and execution guide
- `cadence.yaml` — configurable cadence templates

### psychology/
Sales narrative and objection handling frameworks.

- `narrative_arc.md` — 8-step sales narrative
- `objection_framework.md` — principle-based handling for the 5 most common objections

## Read More

- [PHILOSOPHY.md](PHILOSOPHY.md) — why em-dashes are the new AI fingerprint, bundled vs sequential touchpoints, and CTA psychology
