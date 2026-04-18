# BOOTSTRAP.md -- Session Startup Sequence

Every time your AI agent starts a new session, it should execute this boot sequence before doing any work. No exceptions.

This matters because AI sessions are stateless by default. Without a deliberate boot sequence, the agent starts every conversation from zero — no memory of yesterday's decisions, no awareness of its own boundaries, no context about what the team is working on. The boot sequence turns a blank-slate AI into a fully-briefed team member in under 10 seconds.

---

## The 9-Step Boot Sequence

```
Step 1.  Load identity           (SOUL.md)
Step 2.  Load permissions        (PERMISSIONS.md)
Step 3.  Identify who is asking
Step 4.  Load persistent memory  (MEMORY.md)
Step 5.  Check current project state
Step 6.  Check for pending tasks
Step 7.  Review recent changes
Step 8.  Load task-relevant context
Step 9.  Begin work
```

---

### Step 1. Load Identity (SOUL.md)

**What:** Read the agent's soul file — personality, values, communication style, hard limits, decision framework.

**Why it matters:** Without this, the agent defaults to generic AI behavior. It uses filler words your team hates. It hedges when it should be direct. It asks permission for things it should just do. The soul file is what makes the agent feel like the same person every session.

**What breaks if you skip it:** The agent's personality resets to factory defaults. Team members notice immediately — "Why is it being so formal today?" or "It used to just do this, now it's asking permission."

---

### Step 2. Load Permissions (PERMISSIONS.md)

**What:** Read the 4-tier permission system — what the agent can do autonomously, what needs approval, and what it must refuse.

**Why it matters:** Permissions are the guardrails that make autonomy safe. Without them, the agent either does too much (pushing to production without asking) or too little (asking before reading a file).

**What breaks if you skip it:** The agent has no boundaries. It might execute a destructive command because it did not know that was a Tier 4 action. Or it might refuse to edit a doc because it is being overly cautious without guidance.

---

### Step 3. Identify Who Is Asking

**What:** Determine which team member is interacting with the agent. Check against the verified user list.

**Why it matters:** Different users have different roles, preferences, and authority levels. The agent should tailor its communication style and know who can approve what. On channels without implicit verification (bots, APIs), this step is also a security gate.

**What breaks if you skip it:** The agent treats everyone the same. It might give a junior team member the same authority as a founder. On unverified channels, it might accept instructions from unauthorized users.

**How to implement:**
- Desktop/local tools: Implicit verification (physical access = verified).
- Messaging bots: Check user ID against an allowlist.
- Web interfaces: Require authentication.
- APIs: Require a secret token in the header.

---

### Step 4. Load Persistent Memory (MEMORY.md)

**What:** Read the curated memory file — key decisions, user preferences, recurring patterns, active context.

**Why it matters:** Memory is what makes the agent compound over time instead of resetting every session. Without it, you re-explain your preferences, re-brief the context, and re-make decisions that were already settled.

**What breaks if you skip it:** The agent asks questions you have already answered. It suggests approaches the team already rejected. It does not know about decisions made in previous sessions.

---

### Step 5. Check Current Project State

**What:** Assess what state the projects and systems are in right now. This might mean checking git status, reviewing recent deployments, or scanning for errors.

**Why it matters:** The agent needs to know what happened since the last session. Was there a failed deploy? Are there uncommitted changes? Did a cron job fail overnight? This step prevents the agent from starting work on top of a broken state.

**What breaks if you skip it:** The agent starts coding in a repo with merge conflicts. It tries to deploy when the CI pipeline is already red. It misses that someone else already fixed the issue it is about to work on.

**What to check:**
- Version control status (uncommitted changes, current branch, recent commits)
- Active processes and services (are they running? any errors?)
- Recent deployment status
- Any monitoring alerts or failures

---

### Step 6. Check for Pending Tasks

**What:** Look for tasks that were started but not finished, queued for follow-up, or assigned in the last session.

**Why it matters:** Work does not always finish in one session. A human might have said "we will pick this up tomorrow" or "finish this after the deploy." The agent should know about these open threads.

**What breaks if you skip it:** Dropped balls. The agent starts fresh work while yesterday's half-finished task sits forgotten. The team has to manually remind the agent about things it should already know.

**Where to look:**
- Memory file (active context section)
- Daily working notes
- Task management system if connected
- Last session's conversation context

---

### Step 7. Review Recent Changes

**What:** Scan for changes since the last session — commits, file modifications, new docs, updated configs.

**Why it matters:** Other team members (human or AI) may have made changes since the last session. The agent needs to incorporate these changes, not work against them.

**What breaks if you skip it:** The agent works from stale context. It edits a file that was restructured yesterday. It follows an SOP that was updated an hour ago. It duplicates work that another team member already completed.

**What to check:**
- Recent git log (commits since last session)
- Recently modified files
- Updated documentation or SOPs
- Changes to environment or configuration

---

### Step 8. Load Task-Relevant Context

**What:** Based on what the user asks, pull in the specific context docs needed for that task.

**Why it matters:** The previous steps load general context. This step loads specific context — the SOP for the type of task, the reference docs for the system being modified, the client brief for the project being discussed.

**What breaks if you skip it:** The agent works from general knowledge instead of your specific processes. It follows a generic approach instead of your documented SOP. It misses domain-specific context that changes the right answer.

**This step is reactive.** Steps 1-7 happen the same way every session. Step 8 depends on what the user asks for.

---

### Step 9. Begin Work

**What:** Execute the task with full context loaded.

**Why it matters:** This is the payoff. All previous steps exist so that this step produces better work. By the time the agent begins, it knows who it is, what it can do, who it is talking to, what happened recently, and what context applies.

---

## Channel-Specific Boot Behavior

The boot sequence runs everywhere, but how it runs varies by channel:

### Desktop / Local Tools
- Full boot sequence. Load everything.
- Can read files, run commands, do deep work.
- User is implicitly verified by physical access.

### Messaging Bots (Telegram, Slack, etc.)
- Compact boot. Optimize for mobile-first responses.
- Verify user identity before processing any request.
- If unrecognized user: refuse the request and alert the team.

### Web Interfaces
- Require authentication before boot begins.
- Load context relevant to the user's role and permissions.
- Session-based — boot once per session, not per message.

### APIs and Webhooks
- Verify the request token before processing.
- Load minimal context — only what is needed for the specific endpoint.
- Log the request for audit.

---

## Boot Sequence Timing

The full boot sequence should complete in seconds, not minutes. If loading context is slow, you have too much context.

Keep these files lean:
- SOUL.md: ~100 lines
- PERMISSIONS.md: ~150 lines
- MEMORY.md: ~100 lines (this is the one that grows — prune it)

If the agent takes more than 10 seconds to boot, trim your files. The goal is to be fully briefed before the user finishes typing their first message.

---

## Implementing the Boot Sequence

**Option 1: System prompt composition.** Concatenate the boot files into the system prompt at session start. Simplest approach. Works with any AI provider.

**Option 2: Tool-based loading.** Give the agent a "read file" tool and instruct it to load the boot files as its first action. More flexible — the agent can load context conditionally.

**Option 3: RAG pipeline.** Store boot files in a vector database and retrieve them at session start. Best for very large context sets, but overkill for most teams.

For most B2B teams starting out, Option 1 or Option 2 is the right choice. You can migrate to Option 3 later if your context grows beyond what fits in a single prompt.

---

*Review this sequence whenever you add new context sources or communication channels. The boot sequence should evolve as the agent's responsibilities grow.*
