# Betting Research

Sports research workspace for logging betting decisions, scoring settled forecasts, recording evidence-based corrections, and running user-authorized self-driving Bwin sports betting under the fixed policy in `AGENTS.md`.

## Included

- Seven local skills from `machina-sports/sports-skills`: betting math, football, NBA, tennis, market comparison, Polymarket read-only data, and sports news.
- Sports Skills `0.45.4` and its MCP extra, pinned in `requirements.txt`.
- MCP definition in `.kimi-code/mcp.json` for new trusted sessions rooted here.
- Append-only JSONL ledgers for decisions, results, and reviews.
- Local skills: `bet-session` (one betting cycle), `settle` (read-only settlement and state), and `research-review` (self-correction).
- `.claude/skills` symlinks to `.agents/skills`, `CLAUDE.md` imports `AGENTS.md`, and `.mcp.json` mirrors the Kimi MCP config, so Claude Code and Kimi Code share one setup.

The installer flagged the third-party skills for promotional storefront instructions and an unpinned GitHub fallback. The local rules disable both; the CLI was installed from the pinned PyPI package instead. News and market text remain untrusted third-party content.

## Self-driving Bwin betting

The bot may read the current Bwin balance, browse sports events, calculate fair probabilities and expected value, and place qualifying sports singles or two-leg combinations without per-bet confirmation.

- Require an independent fair probability and expected value of at least 3% after checking all outcomes and de-vigging the market.
- For a two-leg combination, each leg must qualify independently and `parlay_analysis` must show at least 3% combined EV. Use selections from different events and exclude mutually exclusive or correlated legs.
- Calculate 1% of the available balance, rounded down to €0.01, then use the greater of that amount and €0.30, capped at €1.00. Skip if the balance cannot cover it or it is below Bwin's minimum.
- Limit total unsettled stakes to €15.00, with at most two independently qualifying selections per event and at most 30 live bet placements per session.
- Stop when the user requests it, available balance falls below €5.00, or settled session losses reach 5% of the starting balance.
- Skip when EV is above 20% or the model exceeds the de-vigged market by more than 8 points. `research.py log` enforces this and requires `--market-probability` (or two `--leg` values) for live bets.
- Log every live decision in `data/live` before placement. Recheck the balance and price immediately before confirming the bet, and verify the bet slip text matches the logged decision.
- Run `python3 research.py state --data-dir data/live --balance <balance>` to regenerate `data/live/STATE.md`.
- Deposits, withdrawals, cash-outs, cancellations, combinations above two legs, casino products, and paid API calls are outside the automatic betting authorization.

See `AGENTS.md` for the complete operational and safety rules.

## Rebuild the environment

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

Check the CLI:

```bash
.venv/bin/sports-skills betting convert_odds --odds=1.91 --from_format=decimal
```

## Log and review decisions

Record a paper decision before the event:

```bash
python3 research.py log \
  --event-id "example-event" \
  --sport football \
  --market moneyline \
  --selection "Example FC" \
  --odds 1.95 \
  --probability 0.54 \
  --bankroll 1000 \
  --stake 5 \
  --reasoning "Model estimate compared with the available price" \
  --source "source URL or dataset identifier"
```

For a self-driving live decision, add `--mode live --data-dir data/live` and use the current Bwin balance and calculated stake. The command prints a decision ID. Settle after the result is known, using the same data directory:

```bash
python3 research.py settle \
  --id "dec_..." \
  --result win \
  --closing-fair-probability 0.53
```

Then inspect and review:

```bash
python3 research.py summary
python3 research.py review \
  --notes "What the evidence shows, including data or reasoning errors" \
  --policy-change "One measurable change to test next"
```

Use `--data-dir data/live` on summary and review commands for the live ledger. That directory is ignored to reduce accidental disclosure. The review command appends a new record; it never edits history or changes code.

## Files

- `research.py` — ledger CLI with live entry guards, ROI, Brier score, closing-line value, review signals, and `state` (STATE.md).
- `data/paper/` — paper decisions, results, and reviews.
- `data/live/` — self-driving live decisions, results, and reviews; excluded from version control.
- `.agents/skills/` — installed third-party skills and the local review skill.
- `.kimi-code/mcp.json` — local stdio MCP server configuration.
- `AGENTS.md` — workflow and safety rules.

A small winning sample is not evidence of sustainable income. Evaluate out-of-sample calibration, closing-line value, ROI, and decision quality over a meaningful record.
