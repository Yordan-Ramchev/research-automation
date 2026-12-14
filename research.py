#!/usr/bin/env python3
import argparse
import json
import sys
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIN_SAMPLE = 30
# Live entry guards, enforced in code so prompt drift cannot bypass them.
MIN_EV = 0.03
MAX_EV = 0.20
MAX_MODEL_MARKET_GAP = 0.08


class ResearchError(Exception):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def data_path(data_dir, name):
    path = Path(data_dir)
    if not path.is_absolute():
        path = ROOT / path
    return path / f"{name}.jsonl"


def read_records(data_dir, name):
    path = data_path(data_dir, name)
    if not path.exists():
        return []
    records = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ResearchError(f"Invalid JSON in {path}:{line_number}: {exc.msg}") from exc
    return records


def append_record(data_dir, name, record):
    path = data_path(data_dir, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    return path


def probability(value):
    number = float(value)
    if not 0 <= number <= 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return number


def odds(value):
    number = float(value)
    if number <= 1:
        raise argparse.ArgumentTypeError("decimal odds must be greater than 1")
    return number


def non_negative(value):
    number = float(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def rounded(value):
    return round(value, 6)


def parse_leg(value):
    try:
        model, market = (float(part) for part in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("use MODEL_PROB,MARKET_FAIR_PROB, e.g. 0.55,0.52") from exc
    for number in (model, market):
        if not 0 < number < 1:
            raise argparse.ArgumentTypeError("leg probabilities must be between 0 and 1")
    return {"model_probability": model, "market_fair_probability": market}


def check_gap(model, market, label):
    gap = model - market
    if gap > MAX_MODEL_MARKET_GAP:
        raise ResearchError(
            f"{label}: model {model:.4f} exceeds the de-vigged market {market:.4f} by {gap:.4f} "
            f"(> {MAX_MODEL_MARKET_GAP}). Treat as model error and skip; log it with --stake 0 if useful."
        )


def live_guards(args):
    if args.mode != "live" or args.stake == 0:
        return
    ev = args.probability * args.odds - 1
    if ev < MIN_EV:
        raise ResearchError(f"EV {ev:.4f} is below {MIN_EV}; skip or log with --stake 0.")
    if ev > MAX_EV:
        raise ResearchError(f"EV {ev:.4f} is above the {MAX_EV} sanity cap; assume stale price, wrong match, or model error and skip.")
    if args.leg:
        if len(args.leg) != 2:
            raise ResearchError("Combinations must pass exactly two --leg values.")
        for index, leg in enumerate(args.leg, 1):
            check_gap(leg["model_probability"], leg["market_fair_probability"], f"Leg {index}")
            if leg["model_probability"] <= leg["market_fair_probability"]:
                raise ResearchError(f"Leg {index}: model probability does not exceed the de-vigged market; no edge.")
        return
    if args.market_probability is None:
        raise ResearchError(
            "Live bets require --market-probability: the de-vigged Bwin (or sharp reference) fair probability "
            "for this selection. For a two-leg combination pass --leg MODEL,MARKET twice instead."
        )
    check_gap(args.probability, args.market_probability, "Selection")


def log_decision(args):
    if args.stake > args.bankroll:
        raise ResearchError("Stake cannot exceed the recorded bankroll")
    live_guards(args)
    implied = 1 / args.odds
    full_kelly = max(0, (args.probability * args.odds - 1) / (args.odds - 1))
    record = {
        "schema_version": 1,
        "id": f"dec_{uuid.uuid4().hex[:12]}",
        "logged_at": timestamp(),
        "mode": args.mode,
        "action": "bet" if args.stake > 0 else "skip",
        "event_id": args.event_id,
        "event_time": args.event_time,
        "sport": args.sport,
        "market": args.market,
        "selection": args.selection,
        "decimal_odds": args.odds,
        "model_probability": args.probability,
        "implied_probability": rounded(implied),
        "edge": rounded(args.probability - implied),
        "expected_value": rounded(args.stake * (args.probability * args.odds - 1)),
        "bankroll": args.bankroll,
        "stake": args.stake,
        "stake_fraction": rounded(args.stake / args.bankroll) if args.bankroll else 0,
        "full_kelly_fraction": rounded(full_kelly),
        "market_fair_probability": args.market_probability,
        "reference_source": args.reference,
        "legs": args.leg or None,
        "reasoning": args.reasoning,
        "sources": args.source,
        "notes": args.notes,
    }
    path = append_record(args.data_dir, "decisions", record)
    print(json.dumps({"decision": record, "saved_to": str(path)}, ensure_ascii=False))


def settle_decision(args):
    decisions = read_records(args.data_dir, "decisions")
    decision = next((item for item in decisions if item["id"] == args.id), None)
    if decision is None:
        raise ResearchError(f"Decision not found: {args.id}")
    results = read_records(args.data_dir, "results")
    if any(item["decision_id"] == args.id for item in results):
        raise ResearchError(f"Decision already settled: {args.id}")
    if args.result == "win":
        profit = decision["stake"] * (decision["decimal_odds"] - 1)
        outcome = 1
    elif args.result == "loss":
        profit = -decision["stake"]
        outcome = 0
    else:
        profit = 0
        outcome = None
    brier = (decision["model_probability"] - outcome) ** 2 if outcome is not None else None
    clv = None
    if args.closing_fair_probability is not None:
        clv = args.closing_fair_probability - decision["implied_probability"]
    record = {
        "schema_version": 1,
        "id": f"res_{uuid.uuid4().hex[:12]}",
        "decision_id": args.id,
        "settled_at": timestamp(),
        "result": args.result,
        "profit": rounded(profit),
        "brier_score": rounded(brier) if brier is not None else None,
        "closing_fair_probability": args.closing_fair_probability,
        "clv": rounded(clv) if clv is not None else None,
        "notes": args.notes,
    }
    path = append_record(args.data_dir, "results", record)
    print(json.dumps({"result": record, "saved_to": str(path)}, ensure_ascii=False))


def average(values):
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def metrics(rows):
    resolved = [row for row in rows if row["result"]["result"] != "void"]
    risked = sum(row["decision"]["stake"] for row in resolved)
    profit = sum(row["result"]["profit"] for row in resolved)
    brier = average([row["result"]["brier_score"] for row in resolved])
    clv = average([row["result"]["clv"] for row in resolved])
    return {
        "settled": len(rows),
        "wins": sum(row["result"]["result"] == "win" for row in rows),
        "losses": sum(row["result"]["result"] == "loss" for row in rows),
        "voids": sum(row["result"]["result"] == "void" for row in rows),
        "risked": rounded(risked),
        "net_profit": rounded(profit),
        "roi": rounded(profit / risked) if risked else None,
        "mean_brier_score": rounded(brier) if brier is not None else None,
        "mean_clv": rounded(clv) if clv is not None else None,
    }


def build_summary(data_dir):
    decisions = read_records(data_dir, "decisions")
    results = read_records(data_dir, "results")
    result_by_decision = {item["decision_id"]: item for item in results}
    rows = [
        {"decision": decision, "result": result_by_decision[decision["id"]]}
        for decision in decisions
        if decision["id"] in result_by_decision
    ]
    grouped = defaultdict(list)
    for row in rows:
        grouped[f"{row['decision']['mode']}:{row['decision']['sport']}:{row['decision']['market']}"].append(row)
    overall = metrics(rows)
    open_bets = [d for d in decisions if d["id"] not in result_by_decision and d.get("action") == "bet"]
    insights = []
    resolved_count = overall["wins"] + overall["losses"]
    if resolved_count < MIN_SAMPLE:
        insights.append(f"Only {resolved_count} non-void decisions are settled; collect at least {MIN_SAMPLE} before judging a strategy.")
    if overall["mean_brier_score"] is not None and overall["mean_brier_score"] > 0.25:
        insights.append("Brier score is worse than a constant 50% forecast; review probability calibration.")
    if resolved_count >= MIN_SAMPLE and overall["roi"] is not None and overall["roi"] < 0:
        insights.append("ROI is negative over the minimum sample; pause expansion and review the strategy.")
    if resolved_count >= MIN_SAMPLE and overall["mean_clv"] is not None and overall["mean_clv"] < 0:
        insights.append("Average closing-line value is negative; review entry timing and price selection.")
    oversized = [row for row in rows if row["decision"]["stake_fraction"] > 0.05]
    if oversized:
        insights.append(f"{len(oversized)} settled decisions risked more than 5% of bankroll; review stake limits.")
    for group, group_rows in grouped.items():
        group_metrics = metrics(group_rows)
        count = group_metrics["wins"] + group_metrics["losses"]
        if count >= MIN_SAMPLE and group_metrics["roi"] is not None and group_metrics["roi"] < 0:
            insights.append(f"Negative ROI in {group}; review or pause that segment separately.")
    return {
        "generated_at": timestamp(),
        "decisions": len(decisions),
        "open": len(open_bets),
        "open_stake": rounded(sum(d["stake"] for d in open_bets)),
        "skips": sum(d.get("action") == "skip" for d in decisions),
        "overall": overall,
        "by_mode_sport_market": {group: metrics(group_rows) for group, group_rows in sorted(grouped.items())},
        "insights": insights,
    }


def show_summary(args):
    print(json.dumps(build_summary(args.data_dir), ensure_ascii=False))


def write_state(args):
    decisions = read_records(args.data_dir, "decisions")
    results = read_records(args.data_dir, "results")
    reviews = read_records(args.data_dir, "reviews")
    settled = {item["decision_id"]: item for item in results}
    summary = build_summary(args.data_dir)
    open_bets = [d for d in decisions if d["id"] not in settled and d.get("action") == "bet"]
    today = datetime.now(timezone.utc).date().isoformat()
    placed_today = [d for d in decisions if d.get("action") == "bet" and d["logged_at"].startswith(today)]
    o = summary["overall"]
    lines = [
        "# Live State",
        "",
        f"Generated {summary['generated_at']} by `research.py state`. Regenerated, never hand-edited.",
        "",
        f"- Balance reported by caller: {'€%.2f' % args.balance if args.balance is not None else 'not supplied'}",
        f"- Open bets: {len(open_bets)} | open stake €{summary['open_stake']:.2f} (cap €15.00)",
        f"- Bets logged today (UTC): {len(placed_today)} (session cap 30)",
        f"- Settled: {o['wins']}W / {o['losses']}L / {o['voids']}V | net €{o['net_profit']:.2f} | ROI {o['roi']} | Brier {o['mean_brier_score']} | CLV {o['mean_clv']}",
        "",
        "## Open bets",
        "",
        "| Decision | Event time | Selection | Odds | Model | Market | Stake |",
        "|---|---|---|---|---|---|---|",
    ]
    for d in open_bets:
        lines.append(
            f"| {d['id']} | {d.get('event_time') or '?'} | {d['selection']} | {d['decimal_odds']} | "
            f"{d['model_probability']} | {d.get('market_fair_probability')} | €{d['stake']:.2f} |"
        )
    lines += ["", "## Insights", ""] + [f"- {item}" for item in summary["insights"] or ["None."]]
    if reviews:
        last = reviews[-1]
        lines += ["", "## Last review", "", f"{last['reviewed_at']}: {last['notes'][:500]}"]
    path = data_path(args.data_dir, "STATE").with_suffix(".md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"state": str(path), "open": len(open_bets), "open_stake": summary["open_stake"]}))


def review(args):
    summary = build_summary(args.data_dir)
    record = {
        "schema_version": 1,
        "id": f"rev_{uuid.uuid4().hex[:12]}",
        "reviewed_at": timestamp(),
        "notes": args.notes,
        "policy_change": args.policy_change,
        "summary": summary,
    }
    path = append_record(args.data_dir, "reviews", record)
    print(json.dumps({"review": record, "saved_to": str(path)}, ensure_ascii=False))


def add_data_dir(parser):
    parser.add_argument("--data-dir", default="data/paper", help="Ledger directory, relative to this project by default")


def build_parser():
    parser = argparse.ArgumentParser(description="Append-only sports betting research ledger")
    subparsers = parser.add_subparsers(dest="command", required=True)

    log_parser = subparsers.add_parser("log", help="Record a decision before the outcome is known")
    log_parser.add_argument("--event-id", required=True)
    log_parser.add_argument("--event-time")
    log_parser.add_argument("--sport", required=True)
    log_parser.add_argument("--market", required=True)
    log_parser.add_argument("--selection", required=True)
    log_parser.add_argument("--odds", required=True, type=odds, help="Decimal odds")
    log_parser.add_argument("--probability", required=True, type=probability, help="Estimated fair probability")
    log_parser.add_argument("--bankroll", required=True, type=non_negative)
    log_parser.add_argument("--stake", required=True, type=non_negative, help="Use 0 to record a skip")
    log_parser.add_argument("--reasoning", required=True)
    log_parser.add_argument("--source", action="append", default=[])
    log_parser.add_argument("--mode", choices=["paper", "live"], default="paper")
    log_parser.add_argument("--market-probability", type=probability, help="De-vigged market fair probability for this selection; required for live singles")
    log_parser.add_argument("--reference", help="Where the market probability came from, e.g. 'bwin devig' or 'pinnacle devig'")
    log_parser.add_argument("--leg", action="append", type=parse_leg, help="Combination leg as MODEL,MARKET; pass twice")
    log_parser.add_argument("--notes")
    add_data_dir(log_parser)
    log_parser.set_defaults(handler=log_decision)

    settle_parser = subparsers.add_parser("settle", help="Settle an open decision once")
    settle_parser.add_argument("--id", required=True, help="Decision ID")
    settle_parser.add_argument("--result", required=True, choices=["win", "loss", "void"])
    settle_parser.add_argument("--closing-fair-probability", type=probability, help="De-vigged closing probability for the selection")
    settle_parser.add_argument("--notes")
    add_data_dir(settle_parser)
    settle_parser.set_defaults(handler=settle_decision)

    summary_parser = subparsers.add_parser("summary", help="Calculate ROI, calibration, CLV, and review signals")
    add_data_dir(summary_parser)
    summary_parser.set_defaults(handler=show_summary)

    state_parser = subparsers.add_parser("state", help="Regenerate STATE.md in the data directory")
    state_parser.add_argument("--balance", type=non_negative, help="Current Bwin available balance")
    add_data_dir(state_parser)
    state_parser.set_defaults(handler=write_state)

    review_parser = subparsers.add_parser("review", help="Append a review and an optional policy change")
    review_parser.add_argument("--notes", required=True)
    review_parser.add_argument("--policy-change", help="One measurable change to test next; omit if evidence is insufficient")
    add_data_dir(review_parser)
    review_parser.set_defaults(handler=review)
    return parser


def main():
    args = build_parser().parse_args()
    try:
        args.handler(args)
    except (ResearchError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
