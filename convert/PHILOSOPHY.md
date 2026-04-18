# Philosophy: Lead Qualification

The non-obvious decisions behind this pipeline. These are things you only learn by running real campaigns and watching leads fall through the cracks.

---

## Missing Data is Not Bad Data

This is the single most important insight in lead qualification.

Most pipelines treat "no location data" the same as "location: India" when your ICP is US/EU. Both get rejected. That's wrong.

**Missing data** means the lead's LinkedIn profile didn't have a location, or the scraper couldn't extract it. You don't know where they are.

**Known bad data** means the scraper returned a country code, and that country is not in your allowlist. You know where they are, and it's wrong.

The correct logic:

```
Lead from India (known country code: IN, not in allowlist)
  → REJECT. Definitive.

Lead with no location at all, but has a company name
  → INCLUDE as fallback. Give the benefit of the doubt.

Lead with no location AND no company name
  → REJECT. Nothing to work with.
```

In our pipeline, this single distinction saved 15-25% of leads that would otherwise be incorrectly rejected. Many of those leads turned out to be US-based founders whose LinkedIn profiles just didn't have location filled in.

We tag these as `company_fallback` and track them separately. Over time, the data shows what percentage of fallback leads convert vs. confirmed-ICP leads. That data informs whether to tighten or loosen the fallback rules.

---

## The Enrichment Waterfall: Free Before Paid

Most lead enrichment workflows call a paid API for every lead. That's expensive and wasteful.

LinkedIn headlines contain job titles and company names in predictable patterns:

```
"CEO @ Acme Corp"               → title: CEO, company: Acme Corp
"VP of Sales | BigCo"           → title: VP of Sales, company: BigCo
"Marketing Director at StartupX" → title: Marketing Director, company: StartupX
```

Our headline parser handles 10+ separator patterns and successfully extracts structured data from roughly 50% of leads. That's 50% of your enrichment budget saved before you make a single API call.

The waterfall:

1. **Parse headlines** (free, instant) — covers ~50% of leads
2. **Cross-reference known leads** (free, instant) — match against form submissions, CRM exports
3. **Call paid enrichment API** (paid, slow) — only for leads still missing data after steps 1-2

The order matters. Steps 1 and 2 cost nothing. Step 3 costs $4-10 per 1,000 leads. By front-loading the free steps, you only pay for the leads you actually need to enrich.

And here's the compounding effect: as your form submissions and CRM data grow, step 2 covers more leads over time. Your per-lead enrichment cost drops every month.

---

## Filter Before You Enrich

A common mistake: enriching every lead, then filtering by ICP.

If 40% of your leads will be rejected by the ICP filter anyway, you just spent money enriching leads you're going to throw away.

Our pipeline runs seniority and geographic filters before the paid enrichment step. The headline parser (free) can confirm seniority for ~50% of leads. Those that fail seniority at the headline level never hit the paid API.

The sequence:
1. Normalize and deduplicate (free)
2. Parse headlines for seniority (free)
3. Filter out leads with confirmed non-ICP signals (free)
4. Enrich remaining leads (paid — smaller batch, lower cost)
5. Apply full ICP filter with enriched data

---

## Multi-Level Deduplication Prevents Real Damage

Sending the same lead two outreach emails from different campaigns doesn't just waste a send. It damages your domain reputation, confuses the prospect, and makes your operation look amateur.

Three levels of dedup catch three different problems:

**Within-batch** — the same person appears twice in your CSV because they commented on two different LinkedIn posts. Without dedup, they'd get two identical emails.

**Cross-file** — you imported leads from Phantombuster last week and Apify this week. Same person, different source. Without cross-file dedup, they'd enter your pipeline twice.

**Against history** — a lead was processed three months ago and is now in your active campaign. A new scrape picks them up again. Without history dedup, they'd restart the sequence from the beginning.

The dedup key matters too. LinkedIn URLs are the strongest key (globally unique), but they need normalization first. `linkedin.com/in/JohnSmith` and `linkedin.com/in/johnsmith/` and `www.linkedin.com/in/johnsmith?trk=whatever` are all the same person.

---

## Rejection Reasons Are Data

Most pipelines silently drop rejected leads. That's a waste.

Every rejected lead gets a specific reason: "geo: IN (India)", "seniority: Sales Representative", "geo+seniority: BD (Bangladesh) / Junior Analyst".

This data answers questions you didn't know to ask:
- "Are we losing good leads from Germany because we forgot to add DE to the allowlist?"
- "What percentage of rejected leads are actually senior but from the wrong geography?"
- "Should we expand to a new market? How many leads are we already seeing from Singapore?"

The rejected leads table is an analytics goldmine. It tells you where your next ICP expansion should be.

---

## Newsletter Tiers Capture Secondary Value

Not every lead belongs in your primary outreach sequence. But that doesn't mean they're worthless.

A lead who's a Director in Brazil isn't your ICP (wrong geography), but they might read your newsletter and refer someone who is. A lead who's an Analyst in New York isn't your ICP (wrong seniority), but they might become a Director in two years.

Five tiers capture this secondary value:

| Tier | Profile | Value |
|------|---------|-------|
| 1 | Full ICP match | Primary outreach |
| 2 | Right geography, wrong seniority | Future decision-maker |
| 3 | Right seniority, wrong geography | Referral potential |
| 4 | Has company name, nothing else confirmed | Speculative |
| Excluded | Both geography and seniority known-bad, no company | Low value |

Only "excluded" gets dropped. Every other tier enters the newsletter pool at an appropriate engagement level. Over time, tier 2 and tier 3 leads generate referrals, expand your reach into new markets, and occasionally convert directly when they change roles or relocate.
