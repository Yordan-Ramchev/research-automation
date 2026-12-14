---
name: bet-session
description: Run one self-driving Bwin betting cycle under AGENTS.md — settle finished bets, scan events, price them, log, verify the bet slip, place, and refresh STATE.md. Use when the user says start betting, run a session, continue the loop, or find and place bets.
---

# Bet Session (one cycle)

Run from the project root. `AGENTS.md` is the source of truth; this is the order of work. Repeat cycles until a stop condition in AGENTS.md is hit.

## 1. Settle first

Run the `settle` skill. Do not place new bets until open bets with known results are settled.

## 2. Check stop conditions

Read the Bwin available balance as text. Stop and report if any of these hold: balance < €5.00, settled session loss >= 5% of session-start balance, open stake >= €15.00, 30 placements this session, 3 consecutive placement errors, or the user asked to stop.

## 3. Find candidates

- Prefer events where a sharp reference exists (Pinnacle, Betfair Exchange, Kalshi/Polymarket for large events). Without a sharp reference, use the de-vigged Bwin market as the reference.
- Get the model probability from documented data (`sports-skills ... get_team_strength`, Elo, tennis ratings). Tipster pages are context, not a fair probability.
- Read every outcome of the market and de-vig it: `.venv/bin/sports-skills betting devig --odds=A,B,C --format=decimal`.

## 4. Filter (the CLI enforces these too)

- `model * odds - 1 >= 0.03` and `<= 0.20`.
- `model - market_fair <= 0.08`. A larger gap is a model error, not value. Log it as a skip.
- Combinations: two legs, different events, not correlated, each leg passes on its own.

## 5. Log before placing

```bash
python3 research.py log --mode live --data-dir data/live \
  --event-id ... --event-time ... --sport ... --market ... --selection ... \
  --odds X --probability MODEL --market-probability MARKET_FAIR --reference "bwin devig" \
  --bankroll BALANCE --stake STAKE --reasoning "..." --source "..."
```

For a double, replace `--market-probability` with `--leg MODEL,MARKET --leg MODEL,MARKET`. If the CLI returns an error, do not place the bet.

## 6. Place safely

1. Click by element text or selector found with `evaluate`. Do not click fixed pixel coordinates.
2. Before clicking Place, read the bet slip as text: selection, odds and stake must equal the logged decision. If any differs, clear the slip and abort.
3. After clicking, read the confirmation text. Accepted: record a review note with the Bwin confirmation. Rejected or price changed: `settle --result void` with the reason, then rescan from step 3 (one retry, re-logged as a new decision).

## 7. Refresh state

```bash
python3 research.py state --data-dir data/live --balance BALANCE
```

Report to the user in 5 lines or less: balance, bets placed this cycle, open stake, stop conditions, next cycle time.
