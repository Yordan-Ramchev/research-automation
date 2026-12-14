---
name: settle
description: Settle finished Bwin bets in the live ledger, capture closing odds for CLV, and refresh STATE.md. Use at the start of every betting cycle, on a schedule, or when the user asks for results or current state. Never places bets.
---

# Settle

Read-only on Bwin. Never place, cash out, or cancel.

1. List open bets: `python3 research.py state --data-dir data/live` and read `data/live/STATE.md`.
2. Open Bwin My Bets > Settled. For each open decision, match by event, selection, odds, and stake.
3. For each match, settle once:
   ```bash
   python3 research.py settle --data-dir data/live --id dec_... --result win|loss|void \
     --closing-fair-probability P --notes "Bwin settled tab: <result text>"
   ```
   `P` is the de-vigged closing price of the selection from the last odds seen before kickoff. Omit it if it was not captured; do not guess.
4. Ambiguous matches (two bets with the same selection) get no settlement. Note them in a review instead.
5. Refresh state: `python3 research.py state --data-dir data/live --balance BALANCE`.
6. If any settlement happened, run `python3 research.py summary --data-dir data/live`. If 10 or more new non-void settlements exist since the last review, run the `research-review` skill.
