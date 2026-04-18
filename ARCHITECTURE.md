# Architecture

How the four stages connect and data flows between them.

---

## The Pipeline

```
                    ┌─────────────┐
                    │  Raw Leads  │
                    │  (any CSV)  │
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │  NORMALIZE  │  convert/normalize/
                    │  detect     │  auto-detect columns
                    │  clean      │  clean names, URLs
                    │  standardize│  standard output format
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │   DEDUP     │  convert/dedup/
                    │  within     │  within-file
                    │  cross      │  cross-file
                    │  history    │  against past leads
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │   ENRICH    │  convert/enrich/
                    │  headlines  │  free: parse titles
                    │  cross-ref  │  free: match known leads
                    │  api        │  paid: only if needed
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │   FILTER    │  convert/filter/
                    │  geo        │  country allowlist
                    │  seniority  │  title matching
                    │  fallback   │  missing != bad
                    └──────┬──────┘
                           │
              ┌────────────┼────────────┐
              │            │            │
       ┌──────▼─────┐ ┌───▼───┐ ┌─────▼──────┐
       │ QUALIFIED   │ │FALLBK │ │  REJECTED  │
       │             │ │       │ │            │
       └──────┬──────┘ └───┬───┘ └─────┬──────┘
              │            │            │
       ┌──────▼──────┐     │     ┌─────▼──────┐
       │   ROUTE     │     │     │  ANALYTICS │
       │  outreach   │◄────┘     │  rejection │
       │  newsletter │           │  reasons   │
       └──────┬──────┘           └────────────┘
              │
    ┌─────────┼─────────┐
    │                    │
┌───▼────┐        ┌─────▼─────┐
│ ENGAGE │        │  NURTURE  │
│ email  │        │ newsletter│
│ copy   │        │ welcome   │
│ cadence│        │ scoring   │
└────────┘        └───────────┘
```

---

## Data Flow

### Input

Any CSV of leads. The normalizer handles 200+ header variations automatically.

Common sources:
- LinkedIn scraper exports (Phantombuster, Apify, etc.)
- CRM exports (HubSpot, Salesforce, etc.)
- Spreadsheets from sales teams
- Event attendee lists
- Website form submissions

### Between Stages

All data passes as CSV files with standardized columns:

```
linkedin_url, email, first_name, last_name, full_name,
headline, job_title, company_name, location, phone,
website, source, notes
```

The filter stage adds:
```
icp_status, icp_pass_reason, rejection_reason,
icp_geo_pass, icp_seniority_pass
```

The router adds:
```
route_destination, newsletter_tier
```

### Output

| Destination | What goes there | Module |
|-------------|-----------------|--------|
| Outreach platform | ICP-qualified leads with verified emails | engage/ |
| Newsletter pool | Tiered segments for email nurture | nurture/ |
| Analytics archive | Rejected leads with reasons | convert/route/ |
| Manual review | Fallback leads (missing data, has company) | convert/route/ |

---

## Module Independence

Each module can run standalone:

```bash
# Just normalize
python3 convert/normalize/normalize_csv.py raw.csv

# Just filter (on already-normalized data)
python3 convert/filter/icp_filter.py normalized.csv

# Just check copy
python3 engage/copy/anti_ai_checker.py email.txt

# Just score engagement
python3 nurture/sync/engagement_scorer.py subscribers.csv
```

Or chain them:

```bash
python3 convert/normalize/normalize_csv.py raw.csv -o /tmp/norm.csv && \
python3 convert/dedup/deduplicator.py /tmp/norm.csv -o /tmp/deduped.csv && \
python3 convert/filter/icp_filter.py /tmp/deduped.csv --output-dir /tmp/filtered/ && \
python3 convert/route/router.py /tmp/filtered/qualified.csv /tmp/filtered/rejected.csv /tmp/filtered/fallback.csv
```

---

## The Key Insight: Missing Data != Bad Data

The ICP filter distinguishes between:

- **Missing data** — no location or seniority info available. Benefit of the doubt.
- **Known bad data** — country code present but not in allowlist. Definitive rejection.

This single distinction saves 15-25% of leads that would otherwise be incorrectly rejected. Read the full reasoning in [convert/PHILOSOPHY.md](convert/PHILOSOPHY.md).

---

## Configuration

One YAML file controls everything:

```yaml
company:
  name: "Your Company"
  icp:
    geo: [US, CA, GB, DE, FR]
    seniority_min: "manager"

convert:
  enrichment:
    provider: "none"
  email_verification:
    provider: "none"

engage:
  outreach:
    provider: "none"

nurture:
  newsletter:
    provider: "none"
```

Set `provider: "none"` and the pipeline runs on local data with zero API calls. Add keys as needed.
