# Philosophy: Content

The non-obvious decisions behind content that drives inbound.

---

## Stories Beat Frameworks

LinkedIn is flooded with "5 steps to X" and "The framework for Y" posts. They get moderate engagement from people who save them and never read them again.

Stories get shared. Stories get comments. Stories drive profile visits and DMs.

The difference is narrative tension. A framework post presents information in parallel (step 1, step 2, step 3). A story presents information in sequence with a problem that gets worse before it gets better.

```
FRAMEWORK (moderate):
  "3 things I learned about AI outreach:
   1. Personalization matters
   2. Volume isn't everything
   3. Test your channels"

STORY (strong):
  "I turned off an AI system sending 2,000 emails a week.
   4,000 emails. 6 meetings. 0.15% conversion.
   Then we discovered the real problem wasn't the emails..."
```

The framework version could've been written by anyone. The story version could only come from someone who lived it. That's what makes people follow you instead of just liking the post.

---

## The Consecutive Format Penalty

Posting a carousel on Monday, Tuesday, and Wednesday costs you -20% reach on the Wednesday post.

LinkedIn's algorithm penalizes posting the same format three or more times in a row. This is backed by data from 1.8 million posts analyzed by van der Blom in 2025.

The fix: rotate formats. Text Monday, carousel Tuesday, video Wednesday, image Thursday. The algorithm rewards variety because it keeps the feed interesting for viewers.

This also means your best-performing format (probably carousels, which get 7% engagement) should be used strategically 2-3 times per week, not every day.

---

## AI Content Gets Detected and Suppressed

LinkedIn actively detects and penalizes AI-generated content. The data:
- -30% reach compared to human-written content
- -55% engagement compared to human-written content

This isn't speculation. It's measured across millions of posts. LinkedIn's algorithm scores content for originality, and AI-generated text has detectable patterns: em-dashes, semicolons in casual contexts, zero contractions, transition words, perfectly parallel sentence structures.

The solution isn't to stop using AI for drafting. It's to rewrite AI output in your own voice before posting. The writing principles in this repo are designed to help with that transformation: start with a story, use personal voice, avoid the patterns that trigger detection.

---

## Content Repurposing Fails When Derivatives Aren't Native

Taking a LinkedIn post and tweeting it as a thread doesn't work. Taking a blog post and pasting it as a newsletter doesn't work. Each platform has native expectations:

- **LinkedIn**: Story-driven, personal, 1-3 minute reads, hook above the fold
- **Twitter/X**: Contrarian, punchy, information-dense, threads build on each tweet
- **Newsletter**: Deep-dive, written (not summarized), rewards the subscriber for opening
- **Instagram**: Visual-first, caption supports the image, shorter than LinkedIn

"Repurposing" means extracting the core insight and rebuilding it in the native format of each platform. Not reformatting. Rebuilding.

The repurpose script in this repo does this by extracting the narrative tension, key insight, proof points, and quotable lines from source content, then applying platform-specific transformation rules to each output.

---

## The First Hour Determines Everything

70% of a LinkedIn post's total reach is determined in the first 60 minutes.

LinkedIn shows your post to a small test audience first. If they engage (especially long comments, saves, and shares), the algorithm expands distribution. If they don't, the post stalls.

This has practical implications:
- Post when your audience is online (not when it's convenient for you)
- Have 2-3 people ready to leave genuine, long (15+ word) comments in the first 30 minutes
- Don't edit your post in the first hour (edits can reset distribution)
- Your hook matters more than your conclusion because most people decide in the first 2 lines whether to engage

This is also why you can't mass-test content on LinkedIn the way you can on Twitter. Each post lives for 48-72 hours and competes with your next post. On Twitter, tweets die in hours and don't cannibalize each other.
