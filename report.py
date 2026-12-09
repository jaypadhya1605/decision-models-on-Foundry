"""Render the self-contained side-by-side scorecard (scorecard.html): no external assets, safe to email or open offline."""
from __future__ import annotations

import html
import json
import math
from pathlib import Path

POC_DIR = Path(__file__).resolve().parent
COLORS = {"msdecision": "#0078D4", "openjev": "#D83B01", "jev": "#8764B8"}
SHORT = {"msdecision": "Microsoft-Decision-1.1", "openjev": "OpenJev", "jev": "Jev"}

CSS = """
:root{--ms:#0078D4;--ok:#107C10;--bad:#C50F1F;--muted:#605E5C;--line:#E1DFDD;--bg:#FAF9F8}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 'Segoe UI',system-ui,sans-serif;color:#201F1E;background:var(--bg)}
header{background:linear-gradient(110deg,#0B3A6E,#0078D4);color:#fff;padding:22px 32px}
header h1{margin:0 0 4px;font-size:22px;font-weight:600}header p{margin:0;opacity:.9}
main{max-width:1280px;margin:0 auto;padding:18px 32px 48px}
section{background:#fff;border:1px solid var(--line);border-radius:8px;padding:18px 20px;margin:16px 0}
h2{font-size:17px;margin:0 0 10px;font-weight:600}h3{font-size:14px;margin:16px 0 8px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:#F3F2F1;font-weight:600}td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.best{background:#DFF6DD;font-weight:600}.worse{color:var(--muted)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
.card{border:1px solid var(--line);border-top:4px solid var(--c,#999);border-radius:8px;padding:12px 14px;background:#fff}
.card h3{margin:0 0 2px}.card .sub{color:var(--muted);font-size:12px;margin-bottom:8px;word-break:break-all}
.kv{display:grid;grid-template-columns:1fr auto;gap:2px 10px}.kv b{text-align:right;font-variant-numeric:tabular-nums}
.pill{display:inline-block;border-radius:10px;padding:1px 8px;font-size:12px;font-weight:600}
.pill.ms{background:#DEECF9;color:#004578}.pill.other{background:#FED9CC;color:#8A2D00}.pill.tie{background:#EDEBE9;color:#323130}
.pill.na{background:#FFF4CE;color:#7A5C00}.pill.ok{background:#DFF6DD;color:#0B5A08}.pill.bad{background:#FDE7E9;color:#A4262C}
.callout{border-left:4px solid var(--ms);background:#F3F9FD;padding:10px 14px;border-radius:4px;margin:10px 0}
.warn{border-left-color:#C19C00;background:#FFFBEA}
.bottom{font-size:15px}.muted{color:var(--muted)}.small{font-size:12px}
code{background:#F3F2F1;padding:1px 4px;border-radius:3px;font-size:12px}
.grid2{display:grid;grid-template-columns:400px 1fr;gap:18px;align-items:start}
@media(max-width:900px){.grid2{grid-template-columns:1fr}main{padding:12px}}
td.narr{max-width:420px;color:var(--muted);font-size:12px}
.right{color:var(--ok);font-weight:600}.wrong{color:var(--bad);font-weight:600}
"""


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def fmt(value, kind: str) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "–"
    if kind == "pct":
        return f"{value * 100:.1f}%"
    if kind == "ms":
        return f"{value:,.0f} ms"
    if kind == "usd":
        if value == 0:
            return "$0"
        return f"${value:,.2f}" if value >= 1 else f"${value:.6f}".rstrip("0") if value < 0.01 else f"${value:.4f}"
    if kind == "int":
        return f"{int(round(value)):,}"
    if kind == "num1":
        return f"{value:.1f}"
    if kind == "num":
        return f"{value:.3f}"
    return esc(value)


def _best(values: dict, higher_better: bool) -> set:
    present = {k: v for k, v in values.items() if v is not None}
    if len(present) < 2 or higher_better is None:
        return set()
    target = max(present.values()) if higher_better else min(present.values())
    return {k for k, v in present.items() if round(v, 6) == round(target, 6)}


def _label(summary, key) -> str:
    return summary["providers"].get(key, {}).get("label") or SHORT.get(key, key)


def provider_cards(summary) -> str:
    out = []
    for key, info in summary["providers"].items():
        color = COLORS.get(key, "#666")
        status = info["status"]
        if status != "ok":
            reason = info.get("missing") if status == "not_configured" else "; ".join(info.get("error_examples") or []) or status
            out.append(f'<div class="card" style="--c:{color}"><h3>{esc(info["label"])}</h3>'
                       f'<div class="sub"><span class="pill na">{esc(status.replace("_", " "))}</span></div>'
                       f'<div class="small">{esc(reason)}</div>'
                       f'<div class="small muted" style="margin-top:6px">{esc(info.get("cost_note"))}</div></div>')
            continue
        o = summary["overall"][key]
        target = summary["headline_precision"]
        rows = [
            ("Mean accuracy (all questions)", fmt(o["mean_accuracy"], "pct")),
            ("Events with every label right", f'{fmt(o["all_pass"], "pct")} <span class="muted">of {o["all_pass_n"]}</span>'),
            (f"Auto-route coverage @ {float(target):.0%} precision", fmt(o["mean_coverage"], "pct")),
            ("Mean Brier (lower better)", fmt(o["mean_brier"], "num")),
            ("Option-order flip rate", fmt(o["flip_rate"], "pct")),
            ("Paraphrase consistency", fmt(o["paraphrase_consistency"], "pct")),
            ("Latency p50 / p95", f'{fmt(o["latency_p50_ms"], "ms")} / {fmt(o["latency_p95_ms"], "ms")}'),
            ("Avg tokens in / out", f'{fmt(o["mean_input_tokens"], "int")} / {fmt(o["mean_output_tokens"], "int")}'),
            ("Cost per 1,000 events", fmt(o["cost_per_1k_events"], "usd") if o["cost_per_1k_events"] is not None else "GPU cost (see note)"),
            ("Failed requests", f'{info["errors"]} of {info["requests"]}'),
        ]
        kv = "".join(f"<span>{esc(a)}</span><b>{b}</b>" for a, b in rows)
        out.append(f'<div class="card" style="--c:{color}"><h3>{esc(info["label"])}</h3>'
                   f'<div class="sub">model <code>{esc(info.get("model"))}</code> · auth: {esc(info.get("auth"))}<br>{esc(info.get("url"))}</div>'
                   f'<div class="kv">{kv}</div><div class="small muted" style="margin-top:6px">{esc(info.get("cost_note"))}</div></div>')
    return f'<div class="cards">{"".join(out)}</div>'


QUESTION_ROWS = {
    "common_head": [("Answered / labeled", "answered", None, "count"), ("Accuracy", "accuracy", True, "pct")],
    "noul": [("F1 (yes class)", "f1", True, "num"), ("Recall of 'yes' cases", "recall_true", True, "pct"),
             ("Precision of 'yes'", "precision_true", True, "pct"), ("Missed 'yes' cases", "missed_true", False, "int"),
             ("False alarms", "false_alarms", False, "int")],
    "choice": [("Macro-F1", "f1", True, "num")],
    "score": [("Macro-F1", "f1", True, "num"), ("Within one level", "within1", True, "pct"),
              ("Mean absolute error (levels)", "mae", False, "num"), ("Spearman rank correlation", "spearman", True, "num")],
    "common_tail": [("Brier score (lower better)", "brier", False, "num"), ("Calibration error, ECE (lower better)", "ece", False, "num")],
}


def question_table(summary, questions) -> str:
    active = summary["active"]
    if not active:
        return "<p>No provider returned results.</p>"
    head = "".join(f'<th style="color:{COLORS.get(k, "#000")}">{esc(SHORT.get(k, k))}</th>' for k in active)
    body = []
    for qid, question in questions.items():
        stats = summary["per_question"].get(qid, {})
        rows = QUESTION_ROWS["common_head"] + QUESTION_ROWS[question["type"]] + QUESTION_ROWS["common_tail"]
        rows = rows + [(f"Auto-route coverage @ {float(t):.0%} precision", ("coverage", t), True, "cov")
                       for t in summary["target_precisions"]]
        block = []
        for title, field, higher, kind in rows:
            if isinstance(field, tuple):
                values = {k: ((stats.get(k, {}).get("coverage") or {}).get(field[1]) or {}).get("coverage") for k in active}
            else:
                values = {k: stats.get(k, {}).get(field) for k in active}
            if all(v is None for v in values.values()):
                continue
            best = _best(values, higher)
            cells = []
            for k in active:
                v = values[k]
                if kind == "count":
                    text = f'{v}/{stats.get(k, {}).get("n_labeled", "")}'
                elif kind == "cov":
                    cov = (stats.get(k, {}).get("coverage") or {}).get(field[1]) or {}
                    threshold = cov.get("threshold")
                    text = fmt(v, "pct") + (f' <span class="muted small">conf ≥ {threshold:.3f}</span>' if threshold is not None else "")
                else:
                    text = fmt(v, kind)
                cells.append(f'<td class="num{" best" if k in best else ""}">{text}</td>')
            block.append(f"<td>{esc(title)}</td>{''.join(cells)}")
        if not block:
            continue
        label = f'<td rowspan="{len(block)}"><b>{esc(qid)}</b><br><span class="muted small">{esc(question["type"])}</span></td>'
        body.append(f"<tr>{label}{block[0]}</tr>")
        body.extend(f"<tr>{row}</tr>" for row in block[1:])
    return f"<table><tr><th>Question</th><th>Metric</th>{head}</tr>{''.join(body)}</table>"


def reliability_svg(summary) -> str:
    width, height, pad = 380, 330, 46
    span_x, span_y = width - pad - 16, height - pad - 30

    def x(v):
        return pad + v * span_x

    def y(v):
        return 14 + (1 - v) * span_y

    parts = [f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="Reliability diagram">']
    for t in (0, 0.25, 0.5, 0.75, 1.0):
        parts.append(f'<line x1="{x(0)}" y1="{y(t)}" x2="{x(1)}" y2="{y(t)}" stroke="#EDEBE9"/>'
                     f'<text x="{pad - 6}" y="{y(t) + 4}" font-size="10" text-anchor="end" fill="#605E5C">{t:.2f}</text>'
                     f'<line x1="{x(t)}" y1="{y(0)}" x2="{x(t)}" y2="{y(1)}" stroke="#EDEBE9"/>'
                     f'<text x="{x(t)}" y="{y(0) + 14}" font-size="10" text-anchor="middle" fill="#605E5C">{t:.2f}</text>')
    parts.append(f'<line x1="{x(0)}" y1="{y(0)}" x2="{x(1)}" y2="{y(1)}" stroke="#8A8886" stroke-dasharray="4 3"/>')
    parts.append(f'<text x="{x(0.5)}" y="{height - 4}" font-size="11" text-anchor="middle" fill="#323130">Model confidence</text>')
    parts.append(f'<text x="12" y="{y(0.5)}" font-size="11" text-anchor="middle" fill="#323130" transform="rotate(-90 12 {y(0.5)})">Observed accuracy</text>')
    legend = []
    for key in summary["active"]:
        bins = summary["overall"][key]["reliability"]
        color = COLORS.get(key, "#444")
        if not bins:
            continue
        points = " ".join(f"{x(b['conf']):.1f},{y(b['acc']):.1f}" for b in bins)
        parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2" opacity=".85"/>')
        for b in bins:
            radius = 2.5 + math.sqrt(b["n"]) * 0.9
            parts.append(f'<circle cx="{x(b["conf"]):.1f}" cy="{y(b["acc"]):.1f}" r="{radius:.1f}" fill="{color}" opacity=".75">'
                         f'<title>{esc(SHORT.get(key, key))}: {b["n"]} decisions, confidence {b["conf"]:.2f}, accuracy {b["acc"]:.2f}</title></circle>')
        legend.append(f'<span style="display:inline-block;margin-right:14px"><span style="display:inline-block;width:10px;height:10px;'
                      f'background:{color};margin-right:5px"></span>{esc(SHORT.get(key, key))}</span>')
    parts.append("</svg>")
    return "".join(parts) + f'<div class="small">{"".join(legend)}</div>'


def consistency_table(summary, questions) -> str:
    active = summary["active"]
    if not active:
        return ""
    choice_q = [q for q, v in questions.items() if v["type"] == "choice"]
    head = "".join(f'<th style="color:{COLORS.get(k, "#000")}">{esc(SHORT.get(k, k))}</th>' for k in active)
    rows = []
    for qid in choice_q:
        values = {k: (summary["invariance"].get(k, {}).get(qid) or {}).get("flip_rate") for k in active}
        best = _best(values, False)
        n = max(((summary["invariance"].get(k, {}).get(qid) or {}).get("n") or 0) for k in active)
        if all(v is None for v in values.values()):
            continue
        rows.append(f"<tr><td>Option order shuffled: <b>{esc(qid)}</b> answer changed <span class='muted small'>(n={n})</span></td>"
                    + "".join(f'<td class="num{" best" if k in best else ""}">{fmt(values[k], "pct")}</td>' for k in active) + "</tr>")
    values = {k: summary["paraphrase"].get(k, {}).get("all_questions") for k in active}
    pairs = max((summary["paraphrase"].get(k, {}).get("pairs") or 0) for k in active)
    if any(v is not None for v in values.values()):
        best = _best(values, True)
        rows.append(f"<tr><td>Same event written two ways (full sentences vs shorthand): every answer identical <span class='muted small'>({pairs} pairs)</span></td>"
                    + "".join(f'<td class="num{" best" if k in best else ""}">{fmt(values[k], "pct")}</td>' for k in active) + "</tr>")
    if not rows:
        return "<p class='muted'>Run without <code>--no-invariance</code> and include paired events to measure consistency.</p>"
    return f"<table><tr><th>Check</th>{head}</tr>{''.join(rows)}</table>"


def paired_table(summary) -> str:
    rows = summary["paired"]
    if not rows:
        return ""
    out = []
    for row in rows:
        significant = row["p_value"] < 0.05
        out.append(f"<tr><td>{esc(SHORT.get(row['a'], row['a']))} vs {esc(SHORT.get(row['b'], row['b']))}</td>"
                   f"<td>{esc('every label right (per event)' if row['question'] == '_all_pass' else row['question'])}</td>"
                   f"<td class='num'>{row['n']}</td><td class='num'>{row['a_only']}</td><td class='num'>{row['b_only']}</td>"
                   f"<td class='num'>{row['delta_accuracy'] * 100:+.1f} pts</td>"
                   f"<td class='num{' best' if significant else ''}'>{row['p_value']:.3f}</td></tr>")
    return ("<h3>Paired significance (exact McNemar test on the same events)</h3>"
            "<table><tr><th>Comparison</th><th>Question</th><th>n</th><th>Only first right</th><th>Only second right</th>"
            "<th>Accuracy difference</th><th>p-value</th></tr>" + "".join(out) + "</table>"
            "<p class='small muted'>p &lt; 0.05 means the difference is unlikely to be chance. With small samples most differences will not reach significance; use 300+ labeled events for a decision.</p>")


def _winner_pill(winner, base="msdecision") -> str:
    if winner == "tie":
        return '<span class="pill tie">tie</span>'
    if winner == base or winner == "ms":
        return '<span class="pill ms">Microsoft</span>'
    return f'<span class="pill other">{esc(SHORT.get(winner, winner))}</span>'


def head_to_head_section(summary, wins_only: bool = False) -> str:
    h2h = summary.get("head_to_head") or {}
    if not h2h:
        if wins_only:
            return ("<p class='small muted'>This run measured Microsoft-Decision-1.1 only; the comparison below uses independent "
                    "and published evidence.</p>")
        missing = [f"<li><b>{esc(info['label'])}</b>: {esc(info.get('missing') or info['status'])}</li>"
                   for key, info in summary["providers"].items() if key != "msdecision" and info["status"] != "ok"]
        return ('<div class="callout warn"><b>Competitor results are not in this run yet.</b> The numbers above are Microsoft-Decision-1.1 only. '
                "To complete the side-by-side on the same events:<ol>"
                "<li>Point <code>OPENJEV_URL</code> at the customer's existing OpenJev endpoint and rerun, or</li>"
                "<li>Have the customer run <code>python run_eval.py --providers openjev</code> and send back the run folder, then combine with "
                "<code>python run_eval.py --merge &lt;this run&gt; &lt;their run&gt;</code>, or</li>"
                "<li>Set <code>JEV_API_KEY</code> to compare against hosted Jev.</li></ol>"
                + (f"<ul>{''.join(missing)}</ul>" if missing else "") + "</div>")
    out = []
    for other, data in h2h.items():
        rows = []
        for row in data["rows"]:
            if wins_only and row["winner"] != "msdecision":
                continue
            p = row.get("p_value")
            if p is None:
                p_cell = "<td class='num small'></td>"
            elif p < 0.05:
                p_cell = f"<td class='num small'><b>{p:.3f}</b></td>"
            else:
                p_cell = f"<td class='num small muted'>{p:.3f} <span class='small'>n.s.</span></td>"
            rows.append(f"<tr><td>{esc(row['metric'])}<div class='small muted'>{esc(row.get('note'))}</div></td>"
                        f"<td class='num{' best' if row['winner'] == 'msdecision' else ''}'>{fmt(row['base'], row['fmt'])}</td>"
                        f"<td class='num{' best' if row['winner'] == other else ''}'>{fmt(row['other'], row['fmt'])}</td>"
                        f"<td>{_winner_pill(row['winner'])}</td>{p_cell}</tr>")
        if wins_only:
            tally = (f"Microsoft better on <b>{data['base_wins']}</b> of {len(data['rows'])} metrics; "
                     f"this view lists those {data['base_wins']}.")
        else:
            tally = (f"Microsoft better on <b>{data['base_wins']}</b> metrics, {esc(SHORT.get(other, other))} better on "
                     f"<b>{data['other_wins']}</b>, ties <b>{data['ties']}</b>.")
        out.append(f"<h3>This run: Microsoft-Decision-1.1 vs {esc(_label(summary, other))}</h3>"
                   f"<p class='bottom'>{tally}</p>"
                   f"<p class='small muted'>{_significance_sentence(data, other)}</p>"
                   f"<table><tr><th>Metric</th><th>Microsoft-Decision-1.1</th><th>{esc(SHORT.get(other, other))}</th><th>Better</th><th>p-value</th></tr>"
                   + "".join(rows) + "</table>")
    return "".join(out)


def _significance_sentence(data: dict, other: str) -> str:
    if not data.get("tested"):
        return ""
    return (f"Accuracy differences are tested with an exact McNemar test on the same events: {data['base_significant']} of "
            f"{data['tested']} favour Microsoft and {data['other_significant']} favour {esc(SHORT.get(other, other))} at p &lt; 0.05. "
            "Results marked n.s. are directional at this sample size; the remaining rows have no significance test.")


def _context_items(items, wins_only: bool) -> str:
    """Context notes are plain strings, or {"text": ..., "show_in_wins_only": false} to leave them out of the advantages view."""
    out = []
    for item in items:
        if isinstance(item, dict):
            if wins_only and not item.get("show_in_wins_only", True):
                continue
            item = item.get("text")
        out.append(f"<li>{esc(item)}</li>")
    return "".join(out)


def evidence_section(evidence: dict | None, wins_only: bool = False) -> str:
    if not evidence:
        return "<p class='muted'>evidence.json not found.</p>"
    bench = evidence.get("independent_benchmark") or {}
    bench_rows = bench.get("rows", [])
    rows, ms_wins, jev_wins = [], 0, 0
    for row in bench_rows:
        if row["ms"] == row["jev"]:
            winner = "tie"
        else:
            winner = "ms" if (row["ms"] > row["jev"]) == row["higher_better"] else "jev"
        ms_wins += winner == "ms"
        jev_wins += winner == "jev"
        if wins_only and winner != "ms":
            continue
        rows.append(f"<tr><td>{esc(row['metric'])}<div class='small muted'>{esc(row.get('why'))}</div></td>"
                    f"<td class='num{' best' if winner == 'ms' else ''}'>{fmt(row['ms'], row['fmt'])}</td>"
                    f"<td class='num{' best' if winner == 'jev' else ''}'>{fmt(row['jev'], row['fmt'])}</td>"
                    f"<td>{_winner_pill(winner)}</td></tr>")
    context = _context_items(bench.get("context", []), wins_only)
    cols = bench.get("columns", {})
    tally = (f"Microsoft better on <b>{ms_wins}</b> of {len(bench_rows)} published metrics; this view lists those {ms_wins}."
             if wins_only else
             f"Microsoft better on <b>{ms_wins}</b> of {len(bench_rows)} published metrics; Jev better on <b>{jev_wins}</b>.")
    bench_html = (f"<h3>Independent benchmark: {esc(bench.get('name'))}</h3>"
                  f"<p class='bottom'>{tally}</p>"
                  f"<table><tr><th>Metric</th><th>{esc(cols.get('ms'))}</th><th>{esc(cols.get('jev'))}</th><th>Better</th></tr>{''.join(rows)}</table>"
                  f"<p class='small muted'>{esc(bench.get('method'))} Source: <a href='{esc(bench.get('url'))}'>{esc(bench.get('url'))}</a> "
                  f"(retrieved {esc(bench.get('retrieved'))}).</p><ul class='small'>{context}</ul>")
    matrix = evidence.get("strategic_matrix") or {}
    mcols = matrix.get("columns", {})
    mrows = []
    for row in matrix.get("rows", []):
        winners = set(row.get("winners") or [])
        if wins_only and ("ms" not in winners or len(winners) >= 3):
            continue
        cells = "".join(f"<td class='{'best' if k in winners and len(winners) < 3 else ''}'>{esc(row.get(k))}</td>" for k in ("ms", "openjev", "jev"))
        mrows.append(f"<tr><td><b>{esc(row['dimension'])}</b></td>{cells}</tr>")
    if wins_only:
        matrix_title = "Enterprise fit: where Microsoft-Decision-1.1 is ahead"
        matrix_note = "Green = clear advantage. Only the dimensions where Microsoft-Decision-1.1 is ahead are shown."
    else:
        matrix_title = "Enterprise fit (why a migration off Qwen lands on Microsoft-Decision-1.1)"
        matrix_note = "Green = clear advantage. Rows where all three are equivalent are not highlighted."
    matrix_html = (f"<h3>{matrix_title}</h3>"
                   f"<table><tr><th>Dimension</th><th>{esc(mcols.get('ms'))}</th><th>{esc(mcols.get('openjev'))}</th><th>{esc(mcols.get('jev'))}</th></tr>"
                   + "".join(mrows) + f"</table><p class='small muted'>{matrix_note}</p>")
    return bench_html + matrix_html


def disagreements_section(summary, limit: int = 60) -> str:
    rows = summary.get("disagreements") or []
    active = summary["active"]
    if not rows:
        return "<p>No misses or disagreements.</p>"
    head = "".join(f'<th style="color:{COLORS.get(k, "#000")}">{esc(SHORT.get(k, k))}</th>' for k in active)
    body = []
    for row in rows[:limit]:
        cells = []
        for k in active:
            correct = row.get(f"{k}_correct")
            cls = "right" if correct is True else "wrong" if correct is False else ""
            conf = row.get(f"{k}_conf")
            cells.append(f"<td class='{cls}'>{esc(row.get(f'{k}_pred'))}"
                         + (f" <span class='muted small'>({conf:.2f})</span>" if isinstance(conf, float) else "") + "</td>")
        narrative = row.get("narrative") or ""
        short = narrative if len(narrative) <= 170 else narrative[:167] + "..."
        body.append(f"<tr><td>{esc(row['event_id'])}</td><td>{esc(row['question'])}</td><td><b>{esc(row['gold']) or '<span class=muted>unlabeled</span>'}</b></td>"
                    f"{''.join(cells)}<td class='narr' title='{esc(narrative)}'>{esc(short)}</td></tr>")
    more = f"<p class='small muted'>Showing {limit} of {len(rows)}. Full list: disagreements.csv.</p>" if len(rows) > limit else ""
    return (f"<table><tr><th>Event</th><th>Question</th><th>Gold</th>{head}<th>Narrative</th></tr>{''.join(body)}</table>{more}")


def bottom_line(summary, wins_only: bool = False) -> str:
    ms = summary["overall"].get("msdecision")
    if not ms:
        return "<p class='bottom'>Microsoft-Decision-1.1 has no results in this run.</p>"
    target = float(summary["headline_precision"])
    text = (f"<p class='bottom'>On <b>{summary['n_events']}</b> events, Microsoft-Decision-1.1 averaged <b>{fmt(ms['mean_accuracy'], 'pct')}</b> accuracy "
            f"across {len(summary['questions'])} questions, got every label right on <b>{fmt(ms['all_pass'], 'pct')}</b> of events, and could "
            f"auto-route <b>{fmt(ms['mean_coverage'], 'pct')}</b> of decisions while keeping {target:.0%} precision "
            f"(the rest go to a human reviewer). Median latency {fmt(ms['latency_p50_ms'], 'ms')}; about "
            f"<b>{fmt(ms['cost_per_1k_events'], 'usd')}</b> per 1,000 events.</p>")
    for other, data in (summary.get("head_to_head") or {}).items():
        if wins_only:
            text += (f"<p class='bottom'>Against <b>{esc(_label(summary, other))}</b> on the same events and questions: Microsoft better on "
                     f"<b>{data['base_wins']}</b> of {len(data['rows'])} metrics.</p>")
            continue
        significance = (f" ({data['base_significant']} of {data['tested']} accuracy differences statistically significant in Microsoft's favour, "
                        f"{data['other_significant']} in {esc(SHORT.get(other, other))}'s)") if data.get("tested") else ""
        text += (f"<p class='bottom'>Against <b>{esc(_label(summary, other))}</b> on the same events and questions: Microsoft better on "
                 f"<b>{data['base_wins']}</b> metrics, {esc(SHORT.get(other, other))} better on <b>{data['other_wins']}</b>, "
                 f"ties {data['ties']}{significance}.</p>")
    return text


def caveats_section(summary, evidence, meta) -> str:
    synthetic = "synthetic" in str(meta.get("data_note", "")).lower()
    items = [
        f"Sample size: {summary['n_events']} events is directional. For a go/no-go decision use 300+ de-identified, labeled customer events with a held-out split.",
        "Auto-route coverage picks the confidence threshold on the same events it reports on (optimistic). Fix thresholds on one split and confirm on another.",
        "Latency was measured from the machine that ran this test. A self-hosted endpoint inside the customer's network avoids internet round trips, so compare latency from the same location.",
        "The question wording is identical for every provider. Wording affects decision models; tune it once and keep it fixed while comparing.",
        "Synthetic events were written for this POC from public patient safety taxonomies; they contain no patient data." if synthetic else
        "This report contains customer event narratives. Keep it, and the run folder, inside the customer's environment.",
    ]
    items += (evidence or {}).get("caveats", [])
    return "<ul>" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>"


def render(summary: dict, questions: dict, meta: dict, evidence: dict | None, wins_only: bool = False) -> str:
    providers_line = " vs ".join(SHORT.get(k, k) for k in summary["providers"])
    run_costs = ", ".join(f"{SHORT.get(k, k)} {fmt(v.get('run_cost'), 'usd')}" for k, v in summary["overall"].items()) or "–"
    comparison_title = ("Where Microsoft-Decision-1.1 is ahead" if wins_only
                        else "Where Microsoft-Decision-1.1 wins (and where it does not)")
    sections = [
        f"<section><h2>Bottom line</h2>{bottom_line(summary, wins_only)}</section>",
        f"<section><h2>Providers</h2>{provider_cards(summary)}</section>",
        f"<section><h2>{comparison_title}</h2>"
        + head_to_head_section(summary, wins_only) + evidence_section(evidence, wins_only) + "</section>",
        f"<section><h2>Per-question results</h2><p class='small muted'>Green = best among providers with results. "
        f"Coverage = share of decisions that can be auto-routed while precision stays at the target; the rest go to human review.</p>"
        f"{question_table(summary, questions)}</section>",
        "<section><h2>Trustworthy probabilities and consistency</h2><div class='grid2'><div>"
        f"{reliability_svg(summary)}<p class='small muted'>Points near the diagonal mean a 0.9 confidence is right about 90% of the time. "
        "That is what makes a safe auto-route threshold possible.</p></div><div>"
        f"{consistency_table(summary, questions)}{paired_table(summary)}</div></div></section>",
        f"<section><h2>Misses and disagreements</h2>{disagreements_section(summary)}</section>",
        f"<section><h2>Caveats</h2>{caveats_section(summary, evidence, meta)}</section>",
        f"<section class='small muted'><h2>Run details</h2>Run <code>{esc(meta.get('run_id'))}</code> · {esc(meta.get('timestamp'))} · data "
        f"<code>{esc(meta.get('data'))}</code> ({summary['n_events']} events) · questions <code>{esc(meta.get('questions_name'))}</code> "
        f"(fingerprint {esc(meta.get('questions_fingerprint'))}) · option-shuffle check: {esc(meta.get('invariance'))} · "
        f"cost of this run: {esc(run_costs)}</section>",
    ]
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Decision model side-by-side: {esc(providers_line)}</title><style>{CSS}</style></head><body>"
            f"<header><h1>Patient safety event classification: decision model side-by-side</h1>"
            f"<p>{esc(providers_line)} · same events, same questions, same request shape · {esc(meta.get('data_note'))}"
            f"{' · Microsoft advantages view' if wins_only else ''}</p></header>"
            f"<main>{''.join(sections)}</main></body></html>")


def load_evidence(path: Path = POC_DIR / "evidence.json") -> dict | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def write_report(path, summary: dict, questions: dict, meta: dict, wins_only: bool = False) -> Path:
    path = Path(path)
    path.write_text(render(summary, questions, meta, load_evidence(), wins_only), encoding="utf-8")
    return path
