# Stage 4: Nurture

Automated subscriber management with engagement scoring and welcome sequences.

## Modules

### import/
Bulk subscriber import with batching and parallel tagging.

```bash
python3 nurture/import/bulk_import.py subscribers.csv --provider csv --tags "source:website"
python3 nurture/import/verify_subscribers.py subscribers.csv --provider regex
```

### sync/
Bidirectional sync between your database and newsletter platform. Pull engagement, push enrichment.

```bash
python3 nurture/sync/bidirectional_sync.py --db subscribers.csv --provider dummy --direction both
python3 nurture/sync/engagement_scorer.py subscribers.csv -o scored.csv
```

### welcome/
Time-optimized welcome email sequence with send-window logic.

```bash
python3 nurture/welcome/welcome_sequence.py --config nurture/welcome/sequence.yaml --subscribers new.csv
```

### segment/
Tier leads by qualification signals for targeted campaigns.

```bash
python3 nurture/segment/segmenter.py all_leads.csv --output-dir ./segments/
```

## Read More

- [PHILOSOPHY.md](PHILOSOPHY.md) — why binary subscribed/unsubscribed is wrong, send-time optimization, and bidirectional sync
