"""Side-by-side evaluation of System One-style decision models on labeled events.

Examples
  python run_eval.py                                   # every configured provider, synthetic events
  python run_eval.py --providers msdecision,openjev --data data\\your_events.csv
  python run_eval.py --merge results\\<ms_run> results\\<openjev_run>   # combine separate runs
  python run_eval.py --merge results\\<run> --data data\\adjudicated.csv  # re-score with corrected labels, no API calls
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from dataset import load_events, load_questions, questions_fingerprint, shuffled_choice_questions
from decision_client import POC_DIR, PROVIDER_ORDER, build_providers, load_dotenv, select_providers
from metrics import summarize
from report import SHORT, fmt, write_report

DEFAULT_DATA = POC_DIR / "data" / "synthetic_patient_safety_events.jsonl"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Compare decision models side by side on the same events and questions.")
    parser.add_argument("--data", help="labeled events: .jsonl, .json or .csv (default: the synthetic set). "
                                       "With --merge, re-scores saved answers against these labels")
    parser.add_argument("--questions", default=str(POC_DIR / "questions.json"), help="question schema sent to every provider")
    parser.add_argument("--providers", default="all", help="all, or a comma list of: " + ", ".join(PROVIDER_ORDER))
    parser.add_argument("--limit", type=int, help="only the first N events")
    parser.add_argument("--concurrency", type=int, default=4, help="parallel requests (default 4)")
    parser.add_argument("--no-invariance", action="store_true", help="skip the option-order shuffle pass")
    parser.add_argument("--target-precision", type=float, default=0.95, help="precision target for auto-route coverage")
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds per request")
    parser.add_argument("--seed", default="decision-poc", help="seed for the option shuffle (same order for every provider)")
    parser.add_argument("--out", default=str(POC_DIR / "results"), help="parent folder for run folders")
    parser.add_argument("--tag", default="", help="label added to the run folder name")
    parser.add_argument("--merge", nargs="+", metavar="RUN_DIR",
                        help="re-score saved run folders into one report without calling any model (one folder = re-score)")
    return parser.parse_args(argv)


def new_run_dir(out: str, label: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in label)[:60].strip("-") or "run"
    path = Path(out) / f"{stamp}_{safe}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def write_jsonl(path: Path, rows) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def finish(run_dir: Path, events, questions_doc, provider_infos, records, meta, target_precision) -> dict:
    questions = questions_doc["questions"]
    summary = summarize(events, questions, provider_infos, records, headline_precision=target_precision)
    summary["meta"] = meta
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_jsonl(run_dir / "events.jsonl", events)
    (run_dir / "questions.json").write_text(json.dumps(questions_doc, indent=2), encoding="utf-8")
    rows = summary["disagreements"]
    if rows:
        fields = list(dict.fromkeys(k for row in rows for k in row))
        with (run_dir / "disagreements.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    write_report(run_dir / "scorecard.html", summary, questions, meta)
    write_report(run_dir / "scorecard-advantages.html", summary, questions, meta, wins_only=True)
    print_console_summary(summary, run_dir)
    return summary


def print_console_summary(summary: dict, run_dir: Path) -> None:
    target = float(summary["headline_precision"])
    print()
    print(f"{'provider':<24}{'accuracy':>9}{'all-pass':>10}{f'auto@{target:.0%}':>10}{'brier':>8}{'p50':>9}{'$/1k ev':>10}{'errors':>8}")
    for key, info in summary["providers"].items():
        name = SHORT.get(key, key)
        if info["status"] != "ok":
            print(f"{name:<24}{info['status'].replace('_', ' ')}: {info.get('missing') or '; '.join(info.get('error_examples') or [])}"[:140])
            continue
        o = summary["overall"][key]
        print(f"{name:<24}{fmt(o['mean_accuracy'], 'pct'):>9}{fmt(o['all_pass'], 'pct'):>10}{fmt(o['mean_coverage'], 'pct'):>10}"
              f"{fmt(o['mean_brier'], 'num'):>8}{fmt(o['latency_p50_ms'], 'ms'):>9}{fmt(o['cost_per_1k_events'], 'usd'):>10}"
              f"{info['errors']:>8}")
    for other, data in (summary.get("head_to_head") or {}).items():
        print(f"Microsoft better on {data['base_wins']} metrics, {SHORT.get(other, other)} better on {data['other_wins']}, ties {data['ties']}")
    print(f"\nScorecard: {run_dir / 'scorecard.html'}")
    print(f"Advantages view (Microsoft wins only): {run_dir / 'scorecard-advantages.html'}")


def run(args) -> int:
    data_path = args.data or str(DEFAULT_DATA)
    questions_doc = load_questions(args.questions)
    questions = questions_doc["questions"]
    events = load_events(data_path, questions)
    if args.limit:
        events = events[: args.limit]
    selected = select_providers(args.providers, build_providers())
    configured = [p for p in selected if p.configured]
    if not configured:
        for p in selected:
            print(f"{p.label}: not configured ({p.missing})", file=sys.stderr)
        print("Copy .env.example to .env and fill in at least one provider.", file=sys.stderr)
        return 2

    tasks = []
    for event in events:
        shuffled, orders = shuffled_choice_questions(questions, f"{args.seed}:{event['id']}") if not args.no_invariance else ({}, {})
        for provider in configured:
            tasks.append((provider, event, "main", questions, None))
            if shuffled:
                tasks.append((provider, event, "shuffle", shuffled, orders))

    run_dir = new_run_dir(args.out, args.tag or "-".join(p.key for p in configured))
    meta = {
        "run_id": run_dir.name, "timestamp": datetime.now().isoformat(timespec="seconds"),
        "data": Path(data_path).name, "data_note": data_note(data_path), "events": len(events),
        "questions_name": questions_doc["name"], "questions_fingerprint": questions_fingerprint(questions),
        "invariance": "off" if args.no_invariance else f"on (seed {args.seed})", "providers": [p.key for p in selected],
    }
    print(f"{len(events)} events x {len(configured)} provider(s) = {len(tasks)} requests -> {run_dir}")
    lock = threading.Lock()
    records, done, errors = [], 0, 0
    started = time.time()
    with (run_dir / "results.jsonl").open("w", encoding="utf-8") as sink, ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        futures = {pool.submit(provider.decide, event["state"], qset, args.timeout): (provider, event, pass_name, orders)
                   for provider, event, pass_name, qset, orders in tasks}
        for future in as_completed(futures):
            provider, event, pass_name, orders = futures[future]
            decision = future.result()
            record = {"event_id": event["id"], "provider": provider.key, "pass": pass_name, **decision.to_dict()}
            if orders:
                record["option_order"] = orders
            with lock:
                records.append(record)
                sink.write(json.dumps(record, ensure_ascii=False) + "\n")
                sink.flush()
                done += 1
                errors += not decision.ok
                if done % 10 == 0 or done == len(tasks):
                    print(f"\r  {done}/{len(tasks)} done, {errors} errors, {time.time() - started:.0f}s", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    finish(run_dir, events, questions_doc, {p.key: p.public_info() for p in selected}, records, meta, args.target_precision)
    return 0


def merge(args) -> int:
    dirs = [Path(d) for d in args.merge]
    for d in dirs:
        if not (d / "results.jsonl").exists() or not (d / "summary.json").exists():
            print(f"{d}: not a run folder (needs results.jsonl and summary.json)", file=sys.stderr)
            return 2
    first = dirs[0]
    questions_doc = load_questions(first / "questions.json")
    questions = questions_doc["questions"]
    saved_events = load_events(first / "events.jsonl", questions)
    events = load_events(args.data, questions) if args.data else saved_events
    if args.data:
        saved_states = {e["id"]: e["state"] for e in saved_events}
        changed = [e["id"] for e in events if e["id"] in saved_states and saved_states[e["id"]] != e["state"]]
        unknown = [e["id"] for e in events if e["id"] not in saved_states]
        if changed or unknown:
            print(f"WARNING: {len(changed)} event(s) have different text and {len(unknown)} are new compared with the saved run; "
                  "only labels should change when re-scoring.", file=sys.stderr)
    event_ids = {e["id"] for e in events}
    fingerprint = questions_fingerprint(questions)

    provider_infos, records, sources = {}, [], {}
    for d in dirs:
        summary = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        other_fp = (summary.get("meta") or {}).get("questions_fingerprint")
        if other_fp and other_fp != fingerprint:
            print(f"WARNING: {d.name} used different questions ({other_fp} vs {fingerprint}); the comparison is not like-for-like.",
                  file=sys.stderr)
        rows = read_jsonl(d / "results.jsonl")
        by_provider = {}
        for row in rows:
            by_provider.setdefault(row["provider"], []).append(row)
        for key, info in (summary.get("providers") or {}).items():
            clean = {k: v for k, v in info.items() if k not in ("status", "requests", "errors", "error_examples")}
            if key in by_provider and key not in sources:
                sources[key] = d.name
                provider_infos[key] = clean
                kept = [r for r in by_provider[key] if r["event_id"] in event_ids]
                records.extend(kept)
                missing = event_ids - {r["event_id"] for r in kept if r.get("pass", "main") == "main"}
                if missing:
                    print(f"NOTE: {SHORT.get(key, key)} from {d.name} has no answer for {len(missing)} event(s).", file=sys.stderr)
            elif key in by_provider:
                print(f"NOTE: {SHORT.get(key, key)} results in {d.name} ignored (already taken from {sources[key]}).", file=sys.stderr)
            elif key not in provider_infos:
                provider_infos[key] = clean
    ordered = {k: provider_infos[k] for k in PROVIDER_ORDER if k in provider_infos}
    ordered.update({k: v for k, v in provider_infos.items() if k not in ordered})
    for key in sources:
        ordered[key]["configured"] = True

    run_dir = new_run_dir(args.out, args.tag or ("merged" if len(dirs) > 1 else "rescored"))
    first_meta = json.loads((first / "summary.json").read_text(encoding="utf-8")).get("meta") or {}
    meta = {**first_meta, "run_id": run_dir.name, "timestamp": datetime.now().isoformat(timespec="seconds"),
            "merged_from": dict(sources), "providers": list(ordered), "events": len(events)}
    if args.data:
        meta.update(data=Path(args.data).name, data_note=data_note(args.data), labels_from=Path(args.data).name)
    write_jsonl(run_dir / "results.jsonl", records)
    print(f"Merged {len(records)} records from {len(dirs)} run(s) -> {run_dir}")
    finish(run_dir, events, questions_doc, ordered, records, meta, args.target_precision)
    return 0


def data_note(path) -> str:
    name = Path(path).name.lower()
    return "synthetic events, no patient data" if "synthetic" in name else "customer-labeled events: keep this report inside the customer environment"


def main(argv=None) -> int:
    load_dotenv()
    args = parse_args(argv)
    try:
        return merge(args) if args.merge else run(args)
    except (ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
