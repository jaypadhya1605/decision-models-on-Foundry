"""Scoring for the side-by-side evaluation: accuracy, calibration, triage coverage, consistency and paired tests."""
from __future__ import annotations

import math
from collections import defaultdict

from dataset import display_label, option_keys

BINS = 10


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalize(probs, keys: list[str]):
    if not isinstance(probs, dict):
        return None
    values = {k: max(_float(probs.get(k)) or 0.0, 0.0) for k in keys}
    total = sum(values.values())
    return {k: v / total for k, v in values.items()} if total > 0 else None


def parse_answer(question: dict, answer):
    """Canonical view of one answer: pred (option key, 'true'/'false' or int level), conf, probs, expected/p_true."""
    if not isinstance(answer, dict):
        return None
    qtype = question["type"]
    keys = option_keys(question)
    if qtype == "noul":
        p = _float(answer.get("noul", answer.get("probability")))
        if p is None:
            return None
        p = min(max(p, 0.0), 1.0)
        return {"pred": "true" if p >= 0.5 else "false", "conf": max(p, 1 - p),
                "probs": {"true": p, "false": 1 - p}, "p_true": p}
    probs = _normalize(answer.get("probabilities"), keys)
    if qtype == "choice":
        pred = answer.get("choice")
        if pred not in keys:
            if not probs:
                return None
            pred = max(probs, key=probs.get)
        conf = probs[pred] if probs else _float(answer.get("confidence"))
        return {"pred": pred, "conf": conf, "probs": probs}
    expected = _float(answer.get("score"))
    if probs:
        top = max(probs, key=probs.get)
        if expected is None:
            expected = sum(int(k) * v for k, v in probs.items())
        return {"pred": int(top), "conf": probs[top], "probs": probs, "expected": expected}
    if expected is None:
        return None
    level = min(max(int(round(expected)), 0), len(keys) - 1)
    return {"pred": level, "conf": _float(answer.get("confidence")), "probs": None, "expected": expected}


def _brier(probs: dict, gold) -> float:
    return sum((p - (1.0 if str(k) == str(gold) else 0.0)) ** 2 for k, p in probs.items())


def _ece_and_bins(items):
    """items: (confidence, correct). Returns (ECE, reliability bins)."""
    items = [(c, ok) for c, ok in items if c is not None]
    if not items:
        return None, []
    buckets = defaultdict(list)
    for conf, ok in items:
        buckets[min(int(conf * BINS), BINS - 1)].append((conf, ok))
    ece, bins = 0.0, []
    for b in sorted(buckets):
        sel = buckets[b]
        mean_conf = sum(c for c, _ in sel) / len(sel)
        acc = sum(ok for _, ok in sel) / len(sel)
        ece += len(sel) / len(items) * abs(mean_conf - acc)
        bins.append({"lo": b / BINS, "hi": (b + 1) / BINS, "n": len(sel), "conf": mean_conf, "acc": acc})
    return ece, bins


def coverage_at_precision(items, target: float):
    """Largest share of items that can be auto-routed (confidence >= threshold) while precision stays >= target."""
    items = sorted(((c, ok) for c, ok in items if c is not None), key=lambda t: -t[0])
    n = len(items)
    if not n:
        return None
    best = {"coverage": 0.0, "threshold": None, "auto_routed": 0, "precision": None, "n": n}
    correct = 0
    for i, (conf, ok) in enumerate(items):
        correct += ok
        k = i + 1
        if (k == n or items[k][0] < conf) and correct / k >= target:
            best = {"coverage": k / n, "threshold": conf, "auto_routed": k, "precision": correct / k, "n": n}
    return best


def _f1(golds, preds, label) -> float | None:
    tp = sum(g == label and p == label for g, p in zip(golds, preds))
    fp = sum(g != label and p == label for g, p in zip(golds, preds))
    fn = sum(g == label and p != label for g, p in zip(golds, preds))
    return None if tp + fp + fn == 0 else 2 * tp / (2 * tp + fp + fn)


def _ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(x, y):
    if len(x) < 3:
        return None
    rx, ry = _ranks(x), _ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    return None if vx == 0 or vy == 0 else cov / math.sqrt(vx * vy)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the discordant counts."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def percentile(values, q: float):
    values = sorted(values)
    if not values:
        return None
    pos = (len(values) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def _mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def parse_records(questions: dict, records: list[dict]):
    """Index results by (provider, event) for the main and option-shuffle passes."""
    main, shuffle, raw = {}, {}, {}
    for record in records:
        key = (record["provider"], record["event_id"])
        target = main if record.get("pass", "main") == "main" else shuffle
        if record.get("pass", "main") == "main":
            raw[key] = record
        if not record.get("ok"):
            continue
        answers = record.get("answers") or {}
        target[key] = {qid: parse_answer(q, answers.get(qid)) for qid, q in questions.items() if qid in answers}
    return main, shuffle, raw


def summarize(events, questions, provider_infos: dict, records, target_precisions=(0.90, 0.95), base="msdecision",
              headline_precision: float = 0.95) -> dict:
    target_precisions = tuple(sorted(set(target_precisions) | {headline_precision}))
    headline_key = f"{headline_precision:.2f}"
    main, shuffle, raw = parse_records(questions, records)
    keys = list(provider_infos)
    providers = {}
    for key in keys:
        info = dict(provider_infos[key])
        mine = [r for r in records if r["provider"] == key]
        errors = [r for r in mine if not r.get("ok")]
        if not info.get("configured"):
            status = "not_configured"
        elif any(r.get("ok") for r in mine):
            status = "ok"
        else:
            status = "failed" if mine else "no_results"
        examples = []
        for record in errors:
            if record.get("error") and record["error"] not in examples:
                examples.append(record["error"][:200])
        info.update(status=status, requests=len(mine), errors=len(errors), error_examples=examples[:3])
        providers[key] = info
    active = [k for k in keys if providers[k]["status"] == "ok"]

    per_question, reliability_items = {}, defaultdict(list)
    for qid, question in questions.items():
        labeled = [e for e in events if e["gold"].get(qid) is not None]
        per_question[qid] = {}
        for key in active:
            golds, preds, items, briers, expected = [], [], [], [], []
            for event in labeled:
                parsed = (main.get((key, event["id"])) or {}).get(qid)
                if not parsed:
                    continue
                gold = event["gold"][qid]
                ok = parsed["pred"] == gold
                golds.append(gold)
                preds.append(parsed["pred"])
                items.append((parsed["conf"], ok))
                reliability_items[key].append((parsed["conf"], ok))
                if parsed.get("probs"):
                    briers.append(_brier(parsed["probs"], gold))
                if parsed.get("expected") is not None:
                    expected.append((parsed["expected"], gold))
            n = len(golds)
            stats = {"n_labeled": len(labeled), "answered": n}
            if n:
                stats["accuracy"] = sum(g == p for g, p in zip(golds, preds)) / n
                if question["type"] == "noul":
                    stats["f1"] = _f1(golds, preds, "true")
                    positives = sum(g == "true" for g in golds)
                    predicted = sum(p == "true" for p in preds)
                    hits = sum(g == p == "true" for g, p in zip(golds, preds))
                    stats["recall_true"] = hits / positives if positives else None
                    stats["precision_true"] = hits / predicted if predicted else None
                    stats["positives"] = positives
                    stats["missed_true"] = positives - hits
                    stats["false_alarms"] = predicted - hits
                else:
                    labels = sorted(set(golds) | set(preds), key=str)
                    stats["f1"] = _mean(_f1(golds, preds, label) for label in labels)
                stats["brier"] = _mean(briers)
                stats["ece"], _ = _ece_and_bins(items)
                stats["coverage"] = {f"{t:.2f}": coverage_at_precision(items, t) for t in target_precisions}
                if question["type"] == "score":
                    stats["within1"] = sum(abs(int(g) - int(p)) <= 1 for g, p in zip(golds, preds)) / n
                    if expected:
                        stats["mae"] = _mean(abs(x - g) for x, g in expected)
                        stats["spearman"] = spearman([x for x, _ in expected], [g for _, g in expected])
            per_question[qid][key] = stats

    invariance, paraphrase, overall = {}, {}, {}
    pairs = defaultdict(list)
    for event in events:
        if event.get("pair_id"):
            pairs[event["pair_id"]].append(event["id"])
    pairs = {pid: ids for pid, ids in pairs.items() if len(ids) >= 2}

    for key in active:
        inv = {}
        for qid, question in questions.items():
            if question["type"] != "choice":
                continue
            flips, tvds, n = 0, [], 0
            for event in events:
                a = (main.get((key, event["id"])) or {}).get(qid)
                b = (shuffle.get((key, event["id"])) or {}).get(qid)
                if not a or not b:
                    continue
                n += 1
                flips += a["pred"] != b["pred"]
                if a.get("probs") and b.get("probs"):
                    tvds.append(0.5 * sum(abs(a["probs"][k] - b["probs"].get(k, 0.0)) for k in a["probs"]))
            if n:
                inv[qid] = {"n": n, "flip_rate": flips / n, "mean_tvd": _mean(tvds)}
        invariance[key] = inv

        agree_q, all_agree, n_pairs = defaultdict(list), [], 0
        for ids in pairs.values():
            answered = [main.get((key, i)) for i in ids]
            if not all(answered):
                continue
            n_pairs += 1
            same_all = True
            for qid in questions:
                preds = [a.get(qid)["pred"] if a.get(qid) else None for a in answered]
                same = None not in preds and len(set(preds)) == 1
                agree_q[qid].append(same)
                same_all &= same
            all_agree.append(same_all)
        paraphrase[key] = {"pairs": n_pairs,
                           "per_question": {q: _mean(v) for q, v in agree_q.items()},
                           "all_questions": _mean(all_agree)}

        passes = []
        for event in events:
            labeled = [q for q in questions if event["gold"].get(q) is not None]
            parsed = main.get((key, event["id"]))
            if labeled and parsed:
                passes.append(all((parsed.get(q) or {}).get("pred") == event["gold"][q] for q in labeled))
        ok_main = [r for (k, _), r in raw.items() if k == key and r.get("ok")]
        latencies = [r["latency_ms"] for r in ok_main if r.get("latency_ms") is not None]
        tokens_in = _mean((r.get("usage") or {}).get("input_tokens") for r in ok_main)
        tokens_out = _mean((r.get("usage") or {}).get("output_tokens") for r in ok_main)
        info = providers[key]
        price = info.get("price_per_mtok")
        cost_1k = None
        if price is not None and tokens_in is not None:
            billable = tokens_in + ((tokens_out or 0) if info.get("bills_output_tokens", True) else 0)
            cost_1k = billable * price / 1e6 * 1000
        run_tokens = 0
        for r in records:
            if r["provider"] == key and r.get("ok"):
                usage = r.get("usage") or {}
                run_tokens += (usage.get("input_tokens") or 0) + ((usage.get("output_tokens") or 0) if info.get("bills_output_tokens", True) else 0)
        ece_all, bins = _ece_and_bins(reliability_items[key])
        overall[key] = {
            "mean_accuracy": _mean(per_question[q][key].get("accuracy") for q in questions),
            "all_pass": _mean(passes), "all_pass_n": len(passes),
            "mean_brier": _mean(per_question[q][key].get("brier") for q in questions),
            "mean_ece": _mean(per_question[q][key].get("ece") for q in questions),
            "pooled_ece": ece_all,
            "mean_coverage": _mean(((per_question[q][key].get("coverage") or {}).get(headline_key) or {}).get("coverage")
                                   for q in questions),
            "flip_rate": _mean(v["flip_rate"] for v in invariance[key].values()),
            "paraphrase_consistency": paraphrase[key]["all_questions"],
            "latency_p50_ms": percentile(latencies, 0.5), "latency_p95_ms": percentile(latencies, 0.95),
            "mean_input_tokens": tokens_in, "mean_output_tokens": tokens_out,
            "cost_per_1k_events": cost_1k,
            "run_cost": run_tokens * price / 1e6 if price is not None else None,
            "events_answered": len(ok_main),
            "reliability": bins,
        }

    paired = []
    for i, a in enumerate(active):
        for b in active[i + 1:]:
            for qid in questions:
                b_only = c_only = n = 0
                for event in events:
                    gold = event["gold"].get(qid)
                    pa = (main.get((a, event["id"])) or {}).get(qid)
                    pb = (main.get((b, event["id"])) or {}).get(qid)
                    if gold is None or not pa or not pb:
                        continue
                    n += 1
                    ra, rb = pa["pred"] == gold, pb["pred"] == gold
                    b_only += ra and not rb
                    c_only += rb and not ra
                if n:
                    paired.append({"a": a, "b": b, "question": qid, "n": n, "a_only": b_only, "b_only": c_only,
                                   "delta_accuracy": (b_only - c_only) / n, "p_value": mcnemar_exact(b_only, c_only)})
            b_only = c_only = n = 0
            for event in events:
                labeled = [q for q in questions if event["gold"].get(q) is not None]
                pa, pb = main.get((a, event["id"])), main.get((b, event["id"]))
                if not labeled or not pa or not pb:
                    continue
                n += 1
                ra = all((pa.get(q) or {}).get("pred") == event["gold"][q] for q in labeled)
                rb = all((pb.get(q) or {}).get("pred") == event["gold"][q] for q in labeled)
                b_only += ra and not rb
                c_only += rb and not ra
            if n:
                paired.append({"a": a, "b": b, "question": "_all_pass", "n": n, "a_only": b_only, "b_only": c_only,
                               "delta_accuracy": (b_only - c_only) / n, "p_value": mcnemar_exact(b_only, c_only)})

    summary = {
        "n_events": len(events),
        "providers": providers,
        "active": active,
        "questions": {qid: {"type": q["type"], "n_labeled": sum(e["gold"].get(qid) is not None for e in events)}
                      for qid, q in questions.items()},
        "target_precisions": [f"{t:.2f}" for t in target_precisions],
        "headline_precision": headline_key,
        "per_question": per_question,
        "overall": overall,
        "invariance": invariance,
        "paraphrase": paraphrase,
        "paired": paired,
    }
    summary["head_to_head"] = head_to_head(summary, questions, base)
    summary["disagreements"] = disagreements(events, questions, active, main)
    return summary


def head_to_head(summary: dict, questions: dict, base: str = "msdecision") -> dict:
    """Metric-by-metric comparison of the base provider against every other provider that returned results."""
    if base not in summary["active"]:
        return {}
    target_key = summary["headline_precision"]
    paired = {(p["a"], p["b"], p["question"]): p for p in summary["paired"]}
    result = {}
    for other in summary["active"]:
        if other == base:
            continue
        rows = []

        def p_value(question):
            p = paired.get((base, other, question)) or paired.get((other, base, question))
            return p["p_value"] if p else None

        def add(metric, a, b, higher_better, fmt, note="", p=None):
            if a is None or b is None:
                return
            if round(a, 4) == round(b, 4):
                winner = "tie"
            else:
                winner = base if (a > b) == higher_better else other
            rows.append({"metric": metric, "base": a, "other": b, "winner": winner, "fmt": fmt,
                         "higher_better": higher_better, "note": note, "p_value": p})

        ob, oo = summary["overall"][base], summary["overall"][other]
        add("All labels correct for an event (all-pass)", ob["all_pass"], oo["all_pass"], True, "pct", p=p_value("_all_pass"))
        for qid, question in questions.items():
            sb, so = summary["per_question"][qid].get(base, {}), summary["per_question"][qid].get(other, {})
            add(f"{qid}: accuracy", sb.get("accuracy"), so.get("accuracy"), True, "pct", p=p_value(qid))
            if question["type"] == "noul" and sb.get("positives"):
                add(f"{qid}: recall of 'yes' cases", sb.get("recall_true"), so.get("recall_true"), True, "pct",
                    note="missed escalations are the costly error")
            if question["type"] == "score":
                add(f"{qid}: within one level", sb.get("within1"), so.get("within1"), True, "pct")
                add(f"{qid}: mean absolute error (levels)", sb.get("mae"), so.get("mae"), False, "num")
        add("Mean Brier score (lower = better probabilities)", ob["mean_brier"], oo["mean_brier"], False, "num")
        add("Mean calibration error (ECE)", ob["mean_ece"], oo["mean_ece"], False, "num")
        add(f"Auto-triage coverage at {float(target_key):.0%} precision", ob["mean_coverage"], oo["mean_coverage"], True, "pct",
            note="share of decisions safe to auto-route; in-sample threshold")
        add("Option-order flip rate", ob["flip_rate"], oo["flip_rate"], False, "pct", note="same event, options shuffled")
        add("Paraphrase consistency", ob["paraphrase_consistency"], oo["paraphrase_consistency"], True, "pct",
            note="same event written two ways")
        add("Latency p50", ob["latency_p50_ms"], oo["latency_p50_ms"], False, "ms", note="measured from the machine running the test")
        add("Cost per 1,000 events", ob["cost_per_1k_events"], oo["cost_per_1k_events"], False, "usd")
        add("Failed requests", summary["providers"][base]["errors"], summary["providers"][other]["errors"], False, "int")
        tally = {w: sum(r["winner"] == w for r in rows) for w in (base, other, "tie")}
        tested = [r for r in rows if r["p_value"] is not None]
        result[other] = {"rows": rows, "base_wins": tally[base], "other_wins": tally[other], "ties": tally["tie"],
                         "tested": len(tested),
                         "base_significant": sum(r["winner"] == base and r["p_value"] < 0.05 for r in tested),
                         "other_significant": sum(r["winner"] == other and r["p_value"] < 0.05 for r in tested)}
    return result


def disagreements(events, questions, active, main) -> list[dict]:
    """Rows where a provider misses the gold label or providers disagree with each other."""
    rows = []
    for event in events:
        for qid, question in questions.items():
            gold = event["gold"].get(qid)
            preds = {k: (main.get((k, event["id"])) or {}).get(qid) for k in active}
            answered = {k: v for k, v in preds.items() if v}
            if not answered:
                continue
            values = {k: v["pred"] for k, v in answered.items()}
            wrong = gold is not None and any(v != gold for v in values.values())
            split = len(set(map(str, values.values()))) > 1
            if not (wrong or split):
                continue
            row = {"event_id": event["id"], "question": qid, "gold": display_label(question, gold),
                   "tags": ";".join(event.get("tags") or []), "narrative": event.get("narrative") or event["state"]}
            for k in active:
                parsed = answered.get(k)
                row[f"{k}_pred"] = display_label(question, parsed["pred"]) if parsed else "(no answer)"
                row[f"{k}_conf"] = round(parsed["conf"], 3) if parsed and parsed["conf"] is not None else ""
                row[f"{k}_correct"] = "" if gold is None or not parsed else parsed["pred"] == gold
            rows.append(row)
    return rows
