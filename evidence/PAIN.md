# PAIN - usage and quota accounting is not trustworthy

Five public issues across four distinct repositories describe the same failure:
the number a user is shown does not reconcile with what was actually consumed,
and the errors that follow can burn the quota they are trying to protect.

## 1. anthropics/claude-code #16157 - "[BUG] Instantly hitting usage limits with Max subscription"
- URL: https://github.com/anthropics/claude-code/issues/16157
- Created: 2026-01-03 | Comments: 1504 | State: open
- Reporter's own words: "Did not use Claude Code for three days. Never hit usage limits in the last three months. Now hitting usage limits after 2 hours of continous usage."

## 2. anthropics/claude-code #38335 - "[BUG] Claude Max plan session limits exhausted abnormally fast since March 23, 2026 (CLI usage)"
- URL: https://github.com/anthropics/claude-code/issues/38335
- Created: 2026-03-24 | Comments: 888 | State: open
- "the 5-hour session window on Claude Max plan is being exhausted abnormally fast when using Claude via the CLI (Claude Code)."
- "the usage limit is now hit within 1-2 hours instead of the usual full 5-hour window."

## 3. openai/codex #41220 - "[Meta] Abnormal Codex usage/quota depletion and usage-accounting inconsistencies — cross-report tracker"
- URL: https://github.com/openai/codex/issues/41220
- Created: 2026-08-27 | Comments: 125 | State: open
- "Codex subscription quota or purchased credits are depleted materially faster than the user's prior baseline or local/token evidence would predict"
- "usage records that do not reconcile with the meter"

## 4. NousResearch/hermes-agent #58226 - "[Bug]: Anthropic OAuth usage renders low-usage windows as 100% used (utilization ≤1 wrongly scaled ×100)"
- URL: https://github.com/NousResearch/hermes-agent/issues/58226
- Created: 2026-07-04 | Comments: 25 | State: open
- "`/usage` ... shows an almost-unused Anthropic OAuth account as **100% used / 0% remaining** when the real utilization is in the 0–1% range."
- "The bug only triggers in the very-low-usage range, so heavily-used accounts never surface it"

## 5. langchain-ai/langchain #42389 - "ModelRateLimitError treats exhausted-quota 429s as retryable, and ModelRetryMiddleware ignores Retry-After"
- URL: https://github.com/langchain-ai/langchain/issues/42389
- Created: 2026-12-10 | Comments: 1 | State: open
- "ModelRateLimitError treats exhausted-quota 429s as retryable, and ModelRetryMiddleware ignores Retry-After"

## The pain, in one sentence

Usage and quota numbers cannot be trusted: a limit can be hit "after 2 hours"
after three days of no use, consumption can be "depleted materially faster than
the user's prior baseline or local/token evidence would predict", low usage can
be rendered as "100% used / 0% remaining", and an exhausted-quota 429 is
"retried" and burns the allowance.

## Why this repo exists and what it is not

Each upstream project needs its own fix (a unit heuristic, a retry predicate, a
meter). This repo does not patch them. It gives a caller an offline way to
reconcile what was consumed against what was reported, to refuse to guess a
unit, and to classify a 429 so an exhausted quota is never retried.