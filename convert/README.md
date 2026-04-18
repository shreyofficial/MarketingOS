# Stage 2: Convert

Take raw lead data from any source and run it through multi-stage qualification.

```
Raw CSV  →  Normalize  →  Dedup  →  Enrich  →  Filter  →  Route
```

## Modules

### normalize/
Universal CSV normalizer. Auto-detects 200+ header variations, handles BOM and encoding issues, cleans names and URLs.

```bash
python3 convert/normalize/normalize_csv.py input.csv -o normalized.csv
python3 convert/normalize/normalize_csv.py input.csv --preview  # see mapping only
```

### dedup/
Multi-level deduplication: within-file, cross-file, against history.

```bash
python3 convert/dedup/deduplicator.py file1.csv file2.csv --history seen.csv -o deduped.csv
```

### enrich/
Enrichment waterfall: free headline parsing first, paid API only for remaining gaps.

```bash
python3 convert/enrich/enrichment_waterfall.py normalized.csv -o enriched.csv
python3 convert/enrich/headline_parser.py "CEO @ Acme Corp"  # standalone test
```

### filter/
Configurable ICP filtering. The key insight: missing data is not bad data.

```bash
python3 convert/filter/icp_filter.py normalized.csv --config convert/filter/icp.yaml
```

### route/
Route qualified leads to outreach, newsletter tier to nurture, rejected to analytics.

```bash
python3 convert/route/router.py qualified.csv rejected.csv fallback.csv --config convert/route/destinations.yaml
```

## Read More

- [PHILOSOPHY.md](PHILOSOPHY.md) — why "missing data != bad data" and other non-obvious decisions
