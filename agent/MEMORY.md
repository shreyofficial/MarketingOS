# MEMORY.md -- Persistent Memory Architecture

An AI agent without memory is a contractor who forgets everything between shifts. You brief them Monday, re-brief them Tuesday, and by Friday you are spending more time explaining context than getting work done.

Memory fixes this. But only if you get the architecture right.

---

## The Core Problem: Raw Notes Rot, Distilled Patterns Compound

Most teams that try to give AI memory do it wrong. They dump every conversation into a file and tell the AI to "remember this." Within a month, the memory file is 10,000 lines of raw notes — half of it outdated, a quarter contradictory, and all of it too long for the agent to process effectively.

Raw notes are useful for about a week. After that, they are noise.

What compounds is distilled knowledge: "The team prefers X over Y." "We decided Z on this date for this reason." "This pattern keeps recurring." These are the entries that make the agent smarter in month three than it was in month one.

The memory architecture below separates raw capture from curated persistence. Raw notes go in daily files. The good parts get distilled into the permanent memory file. The rest gets pruned.

---

## Memory Types

### 1. Decisions

What was decided, when, by whom, and why. Decisions are the highest-value memory type because they prevent re-litigation.

Without decision memory, the team has the same debate every few weeks:
- "Should we use Tool A or Tool B?" (Decided 3 weeks ago. Tool A. Because of pricing.)
- "What's our policy on X?" (Defined last month. Here's the doc.)
- "Did we already try this?" (Yes. It did not work. Here's why.)

**Format:**

| Date | Decision | Decided By | Context |
|------|----------|-----------|---------|
| 2025-03-15 | Use Beehiiv for newsletter, not ConvertKit | Sarah | Better API, native analytics, cost |
| 2025-03-22 | ICP filter: US/CA/EU only, Manager+ seniority | Mike | Pipeline was pulling too many unqualified leads |
| 2025-04-01 | Deploy cadence: staging first, production after 24h soak | Team | After the April incident |

---

### 2. Preferences

How team members like things done. These are learned over time through interactions — not declared upfront.

Preferences eliminate the "that's not how I wanted it" cycle. The agent learns that one person wants bullet points, another wants prose. One person wants the bottom line first, another wants the full analysis.

**Format:**

| User | Preference | Source |
|------|-----------|--------|
| Sarah | Prefers mobile-first responses (reads on phone) | Observed |
| Mike | Wants code examples, not just descriptions | Conversation |
| Sarah | Lead with cost metrics in outreach, not automation benefits | Correction |
| Mike | Never use em dashes in written content | Correction |

---

### 3. Patterns

Recurring workflows, common sequences, and "how things actually work here" knowledge. Patterns are the agent's institutional memory.

**Format:**

```
- When creating a new client campaign: brief first, get approval, then build.
- When deploying: always run the test suite, then staging, then production.
- When the email verification API returns a timeout, retry once then skip.
- Client calls happen on Tuesdays and Thursdays — avoid scheduling deploys on those days.
- The CRM webhook fires twice sometimes — always deduplicate on email.
```

---

### 4. Active Context

What is happening right now. Current projects, open threads, blockers, and priorities. This is the most volatile section — it changes frequently and should be updated at the end of every significant session.

**Format:**

```
- Building: new onboarding flow for enterprise clients (target: end of month)
- Blocked: waiting on API access from vendor X (Sarah following up)
- Priority: close 3 pipeline deals this week (Mike leading)
- Next: migrate email templates to new system after the onboarding launch
```

---

## How Memory Gets Updated

Memory updates follow a propose-approve-write cycle:

1. **The agent notices** something worth remembering — a preference, a decision, a pattern.
2. **The agent proposes** the addition: "Should I save to memory that you prefer X over Y?"
3. **The team member approves** (or modifies the wording).
4. **The agent writes** the entry to MEMORY.md.

This cycle prevents two problems:
- The agent saving things the team does not want persisted (e.g., a temporary workaround misremembered as a permanent decision).
- The agent missing things the team does want persisted (the human can also say "save this to memory").

**Exception:** Daily working notes (raw notes) do not require approval. The agent writes these freely. Only the distillation into MEMORY.md requires approval.

---

## The Distillation Cycle

Raw notes accumulate in daily files. Weekly, they get distilled into the persistent memory file.

### Daily: Capture

During every session, the agent writes raw working notes — what was discussed, what was decided, what was done. These go in a daily file (e.g., `memory/2025-04-11.md`), not in MEMORY.md.

Daily notes are informal. They capture context, not conclusions. They are the "source material" for distillation.

### Weekly: Distill

Once a week, review the daily notes from the past 7 days and ask:

- **What decisions were made?** Add to the Decisions table.
- **What preferences were learned?** Add to the Preferences table.
- **What patterns emerged?** Add to the Patterns section.
- **What changed in active context?** Update the Active Context section.
- **What is now outdated in MEMORY.md?** Remove or update it.

The distillation should result in MEMORY.md gaining a few high-value entries and losing any that are no longer accurate.

### Monthly: Prune

Once a month, review the entire MEMORY.md:

- **Are any decisions superseded?** Mark them as superseded with the new decision, or remove.
- **Are any preferences outdated?** People change their minds. Remove stale entries.
- **Are any patterns no longer true?** Workflows change. Update or remove.
- **Is active context still active?** Move completed items to a "completed" archive or remove.

The goal is to keep MEMORY.md under 150 lines. If it grows beyond that, you are not pruning aggressively enough.

---

## Handling Contradictions

When new information contradicts existing memory:

1. **Do not silently overwrite.** Flag the contradiction: "Memory says we use Tool A, but you just said Tool B. Which is current?"
2. **Get explicit confirmation** before updating.
3. **Log the change** with the date and reason: "Superseded on 2025-04-11: switched from Tool A to Tool B because of [reason]."
4. **Remove the old entry** or mark it as superseded. Do not keep both — that creates ambiguity.

Contradictions left unresolved in memory propagate into contradictory agent behavior. Resolve them immediately.

---

## What to Keep vs. What to Prune

**Keep:**
- Decisions that are still in effect
- Preferences that have been consistent across multiple sessions
- Patterns that recur regularly
- Active context that is still active

**Prune:**
- One-time decisions that were already executed and have no ongoing relevance
- Preferences that were corrected or changed (keep only the latest)
- Patterns that no longer apply (workflow changed, tool changed, etc.)
- Active context that is completed or abandoned
- Anything that duplicates information in a dedicated doc (point to the doc instead)

---

## Template: MEMORY.md Structure

```markdown
# MEMORY.md -- Persistent Context

Curated patterns, preferences, and decisions that compound across sessions.

*Last updated: YYYY-MM-DD*

---

## Key Decisions

| Date | Decision | Decided By | Context |
|------|----------|-----------|---------|
| | | | |

## User Preferences

| User | Preference | Source |
|------|-----------|--------|
| | | |

## Recurring Patterns

- [pattern 1]
- [pattern 2]

## Active Context

- [current project or priority 1]
- [current project or priority 2]
- [current blocker]
```

---

## Implementation Notes

**File format:** Plain Markdown. No database, no vector store, no specialized tooling. Markdown files are readable by any AI, editable by any human, and versionable in git. This is deliberate.

**Storage location:** Keep MEMORY.md alongside the other agent files (SOUL.md, PERMISSIONS.md, BOOTSTRAP.md). Keep daily notes in a `memory/` subdirectory.

**Size discipline:** MEMORY.md should stay under 150 lines. Daily notes can be any length but are disposable after distillation. If your memory file is growing past 150 lines, you are capturing too much low-value information.

**Version control:** Commit MEMORY.md changes. The git history becomes your audit trail — you can always see what the agent "knew" at any point in time.

**Multi-agent memory:** If you run multiple specialized agents, they can share a single MEMORY.md (for company-wide context) or have their own (for role-specific context). A hybrid approach works well: shared memory for decisions and patterns, agent-specific memory for preferences and active context.

---

*This file defines the memory architecture. The actual memory entries live in a separate MEMORY.md file that the agent maintains over time.*
