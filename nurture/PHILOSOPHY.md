# Philosophy: Nurture

The non-obvious decisions behind subscriber management and engagement.

---

## Binary Subscribed/Unsubscribed Leaves Money on the Table

Most newsletter systems know two states: subscribed and unsubscribed. You're either in or you're out.

This misses the entire spectrum of engagement. A subscriber who opens every email, clicks every link, and replies to your questions is fundamentally different from a subscriber who hasn't opened an email in 90 days. Treating them the same wastes your best relationships and fails to re-engage your coldest ones.

Five tiers capture the full spectrum:

| Tier | Criteria | Strategy |
|------|----------|----------|
| Super fan | 70%+ open rate, 10%+ click rate | Send first, ask for referrals, beta test offers |
| Active | Engaged in last 30 days or 40%+ open rate | Standard cadence, full content |
| Cooling | Last engaged 31-60 days ago | Re-engagement sequence, ask what changed |
| Inactive | Last engaged 60+ days ago | Win-back series, then sunset |
| Ghost | Subscribed but never opened | Verify email, try different subject line style, then remove |

Super fans are your force multiplier. They share your content, respond to your asks, and refer people from their network. Knowing who they are lets you treat them accordingly.

---

## Welcome Sequences Should Not Burst-Send

Your welcome sequence has 3 emails. A new subscriber signs up. Do you send all 3 immediately? Obviously not. But what about when 200 people sign up in the same hour?

Most systems either send all 200 emails at once (burst) or wait for a global cron to process them (delayed). Both are wrong.

Burst-sending 200 emails at the same second from a warm-but-not-huge domain triggers deliverability filters. Your emails land in spam.

Waiting for a daily cron means someone who signed up at 9 AM doesn't get their welcome email until the next morning. They've already forgotten who you are.

The solution: spread sends evenly across a time window. If your cron runs every 30 minutes and you have 50 subscribers to email, space them 36 seconds apart. The subscriber gets their email within 30 minutes of signing up. Your domain never sends more than 2 emails per minute.

Prime window (9:30 AM - 4 PM): larger batches, because open rates are higher and email providers expect more volume.

Off-peak: smaller batches, because a burst of sends at 2 AM looks suspicious to spam filters.

---

## Bidirectional Sync Is Not Optional

Your newsletter platform (Beehiiv, ConvertKit, Mailchimp) knows engagement data: opens, clicks, when someone last interacted. Your database knows lead data: company, job title, ICP status, which campaign they came from.

If these two systems don't talk to each other, you can't answer basic questions:
- "Which ICP-qualified leads are also newsletter super fans?"
- "Are leads from our LinkedIn campaigns more engaged than leads from our website?"
- "Which companies have multiple subscribers?"

Bidirectional sync means:
- **Pull**: engagement stats from newsletter platform into your database
- **Push**: enrichment data from your database into the newsletter platform (so you can segment by job title, company, ICP status)

The sync should run on a schedule (daily is fine for most businesses). It should be idempotent (safe to run twice). And it should handle the messy reality of email normalization (john.smith@gmail.com and johnsmith@gmail.com are the same person).

---

## Your Newsletter Pool Is Not Your Outreach List

A common mistake: using the same list for cold outreach and newsletter nurture.

Your outreach list gets 5-6 touches over 3-4 weeks. It's aggressive. It has a specific ask. Some people will be annoyed.

Your newsletter list receives ongoing value. It builds trust over months. It has no specific ask beyond "keep reading."

If someone enters your outreach sequence and simultaneously starts getting your newsletter, the touchpoints collide. They get 3 emails in a week from different systems about different things. It feels chaotic.

The pipeline in this repo routes leads to one destination or the other based on qualification:
- ICP-qualified with verified email → outreach
- Everyone else → newsletter pool (tiered by qualification signals)

After an outreach sequence completes (regardless of outcome), the lead can graduate to the newsletter pool. But never both at the same time.
