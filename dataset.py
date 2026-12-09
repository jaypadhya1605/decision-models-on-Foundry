"""Load the question schema and labeled events (JSONL, JSON or CSV) and normalize gold labels."""
from __future__ import annotations

import csv
import hashlib
import json
import random
from pathlib import Path

TRUE_WORDS = {"true", "yes", "y", "1", "t"}
FALSE_WORDS = {"false", "no", "n", "0", "f"}
EMPTY_WORDS = {"", "null", "na", "n/a", "unknown", "?"}


def load_questions(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    questions = data.get("questions", data)
    if not isinstance(questions, dict) or not questions:
        raise ValueError(f"{path}: expected an object with a 'questions' map")
    for qid, q in questions.items():
        qtype = q.get("type")
        criteria = q.get("criteria")
        if qtype == "choice" and not (isinstance(criteria, dict) and len(criteria) >= 2):
            raise ValueError(f"question '{qid}': choice needs a criteria object with at least 2 options")
        if qtype == "score" and not (isinstance(criteria, list) and len(criteria) >= 2):
            raise ValueError(f"question '{qid}': score needs a criteria list with at least 2 levels")
        if qtype not in ("choice", "score", "noul"):
            raise ValueError(f"question '{qid}': unsupported type '{qtype}' (use choice, score or noul)")
    return {"name": data.get("name", Path(path).stem), "description": data.get("description", ""), "questions": questions}


def questions_fingerprint(questions: dict) -> str:
    return hashlib.sha256(json.dumps(questions, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def option_keys(question: dict) -> list[str]:
    if question["type"] == "choice":
        return list(question["criteria"].keys())
    if question["type"] == "score":
        return [str(i) for i in range(len(question["criteria"]))]
    return ["true", "false"]


def score_labels(question: dict) -> list[str]:
    return [str(text).split(":", 1)[0].strip() for text in question["criteria"]]


def display_label(question: dict, key) -> str:
    """Human-readable label for a normalized gold/prediction value."""
    if key is None:
        return ""
    if question["type"] == "score":
        labels = score_labels(question)
        index = int(key)
        return f"{index} {labels[index]}" if 0 <= index < len(labels) else str(key)
    return str(key)


def normalize_gold(value, question: dict, where: str = ""):
    """Return the canonical gold value: option key (choice), 'true'/'false' (noul), int level (score) or None."""
    if value is None or (isinstance(value, str) and value.strip().lower() in EMPTY_WORDS):
        return None
    qtype = question["type"]
    if qtype == "noul":
        if isinstance(value, bool):
            return "true" if value else "false"
        text = str(value).strip().lower()
        if text in TRUE_WORDS:
            return "true"
        if text in FALSE_WORDS:
            return "false"
        raise ValueError(f"{where}: '{value}' is not a yes/no value")
    if qtype == "choice":
        keys = option_keys(question)
        text = str(value).strip().lower()
        candidates = {k.lower(): k for k in keys}
        for form in (text, text.replace(" ", "_").replace("-", "_").replace("/", "_")):
            if form in candidates:
                return candidates[form]
        raise ValueError(f"{where}: '{value}' is not one of {', '.join(keys)}")
    levels = len(question["criteria"])
    if isinstance(value, bool):
        raise ValueError(f"{where}: '{value}' is not a score level")
    if isinstance(value, (int, float)) and float(value).is_integer() and 0 <= int(value) < levels:
        return int(value)
    text = str(value).strip().lower()
    if text.isdigit() and int(text) < levels:
        return int(text)
    labels = [label.lower() for label in score_labels(question)]
    if text == "none" and labels[0].startswith("no"):
        return 0
    if text in labels:
        return labels.index(text)
    matches = [i for i, label in enumerate(labels) if label.startswith(text) or text.startswith(label)]
    if len(matches) == 1:
        return matches[0]
    raise ValueError(f"{where}: '{value}' is not a level 0-{levels - 1} or one of {', '.join(score_labels(question))}")


def build_state(event: dict) -> str:
    if event.get("state"):
        return str(event["state"])
    lines = []
    if event.get("unit"):
        lines.append(f"Unit: {event['unit']}")
    if event.get("reporter"):
        lines.append(f"Reporter role: {event['reporter']}")
    lines.append("Event report narrative:")
    lines.append(str(event.get("narrative", "")).strip())
    return "\n".join(lines)


def _read_raw(path: Path) -> list[dict]:
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        rows = []
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path.name} line {number}: {exc}") from exc
        return rows
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("events", []) if isinstance(data, dict) else data
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = []
            for row in csv.DictReader(handle):
                row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
                gold = {k[5:]: v for k, v in row.items() if k.lower().startswith("gold_")}
                event = {k: v for k, v in row.items() if not k.lower().startswith("gold_") and v != ""}
                event["gold"] = gold
                if isinstance(event.get("tags"), str):
                    event["tags"] = [t.strip() for t in event["tags"].replace(";", ",").split(",") if t.strip()]
                rows.append(event)
            return rows
    raise ValueError(f"{path}: use .jsonl, .json or .csv")


def load_events(path, questions: dict) -> list[dict]:
    path = Path(path)
    events, problems, seen = [], [], set()
    for index, raw in enumerate(_read_raw(path), 1):
        event_id = str(raw.get("id") or raw.get("event_id") or f"EVT-{index:04d}")
        if event_id in seen:
            problems.append(f"duplicate id {event_id}")
            continue
        seen.add(event_id)
        if not (raw.get("state") or raw.get("narrative")):
            problems.append(f"{event_id}: needs a 'narrative' (or 'state') field")
            continue
        gold_raw = raw.get("gold") or {}
        gold = {}
        for qid, question in questions.items():
            try:
                gold[qid] = normalize_gold(gold_raw.get(qid), question, f"{event_id} gold_{qid}")
            except ValueError as exc:
                problems.append(str(exc))
        unknown = sorted(set(gold_raw) - set(questions))
        if unknown:
            problems.append(f"{event_id}: gold labels for unknown questions {unknown}")
        tags = raw.get("tags") or []
        events.append({
            "id": event_id,
            "unit": raw.get("unit", ""),
            "reporter": raw.get("reporter", ""),
            "narrative": raw.get("narrative", ""),
            "state": build_state(raw),
            "gold": gold,
            "tags": tags if isinstance(tags, list) else [str(tags)],
            "pair_id": raw.get("pair_id") or None,
        })
    if problems:
        shown = "\n  ".join(problems[:25])
        more = f"\n  ... and {len(problems) - 25} more" if len(problems) > 25 else ""
        raise ValueError(f"{path.name}: {len(problems)} data problem(s):\n  {shown}{more}")
    if not events:
        raise ValueError(f"{path.name}: no events found")
    return events


def shuffled_choice_questions(questions: dict, seed: str) -> tuple[dict, dict]:
    """Choice questions with option order shuffled deterministically per event (identical for every provider)."""
    rng = random.Random(seed)
    shuffled, orders = {}, {}
    for qid, question in questions.items():
        if question["type"] != "choice":
            continue
        keys = list(question["criteria"].keys())
        original = list(keys)
        for _ in range(5):
            rng.shuffle(keys)
            if keys != original:
                break
        shuffled[qid] = {**question, "criteria": {k: question["criteria"][k] for k in keys}}
        orders[qid] = keys
    return shuffled, orders
