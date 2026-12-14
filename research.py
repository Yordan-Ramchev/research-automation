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


def log_decision(args):
    if args.stake > args.bankroll:
        raise ResearchError("Stake cannot exceed the recorded bankroll")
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
        "open": len(decisions) - len(rows),
        "overall": overall,
        "by_mode_sport_market": {group: metrics(group_rows) for group, group_rows in sorted(grouped.items())},
        "insights": insights,
    }


def show_summary(args):
    print(json.dumps(build_summary(args.data_dir), ensure_ascii=False))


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
