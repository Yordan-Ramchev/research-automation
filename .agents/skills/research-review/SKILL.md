---
name: research-review
description: Review the local betting research ledger, evaluate decision quality and calibration, and append evidence-based policy corrections. Use after results settle or when the user asks for a self-correction review.
---

# Research Review

1. Run `python3 "${KIMI_SKILL_DIR}/../../../research.py" summary`. Use `--data-dir data/live` only when the user asks to review the live ledger.
2. Evaluate the process separately from the outcome. A win can follow a bad decision and a loss can follow a good decision.
3. Check sample size, ROI, Brier score, closing-line value, stake fractions, and the mode/sport/market breakdown. Treat segments below 30 non-void settlements as insufficient evidence.
4. Identify data or reasoning errors first: mismatched events, stale prices, wrong market rules, missing fees, unsupported probability estimates, or results entered incorrectly.
5. Propose at most one measurable policy change for the next review cycle. Do not increase stakes to recover losses. If evidence is insufficient, continue paper logging without a policy change.
6. Append the review with `python3 "${KIMI_SKILL_DIR}/../../../research.py" review --notes "<findings>" --policy-change "<change or omit flag>"`.
7. Never edit or delete prior decisions, results, or reviews. Corrections are new appended records.
8. Do not place bets, make payments, use the Machina storefront, or access account credentials as part of a review.
