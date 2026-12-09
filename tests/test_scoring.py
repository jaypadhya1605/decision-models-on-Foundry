"""Offline tests for parsing, scoring, provider configuration and the published sample run. No model is called."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import dataset  # noqa: E402
import metrics  # noqa: E402
import report  # noqa: E402
from decision_client import build_providers  # noqa: E402

QUESTIONS = dataset.load_questions(ROOT / "questions.json")["questions"]
SAMPLE_RUN = ROOT / "results" / "sample-run"


class ParsingTests(unittest.TestCase):
    def test_parse_answer_types(self):
        yes = metrics.parse_answer({"type": "noul"}, {"noul": 0.8})
        self.assertEqual((yes["pred"], round(yes["conf"], 3)), ("true", 0.8))
        self.assertEqual(metrics.parse_answer({"type": "noul"}, {"probability": 0.3})["pred"], "false")
        choice = {"type": "choice", "criteria": {"a": "A", "b": "B"}}
        self.assertEqual(metrics.parse_answer(choice, {"choice": "b", "probabilities": {"a": 1, "b": 3}})["conf"], 0.75)
        self.assertEqual(metrics.parse_answer(choice, {"choice": "zzz", "probabilities": {"a": 0.9, "b": 0.1}})["pred"], "a")
        score = metrics.parse_answer({"type": "score", "criteria": ["none", "mild", "severe"]},
                                     {"probabilities": {"0": 0.1, "1": 0.2, "2": 0.7}})
        self.assertEqual(score["pred"], 2)
        self.assertAlmostEqual(score["expected"], 1.6)
        self.assertIsNone(metrics.parse_answer(choice, "not an object"))

    def test_coverage_never_splits_tied_confidences(self):
        items = [(0.99, True), (0.95, True), (0.9, False), (0.8, True)]
        best = metrics.coverage_at_precision(items, 0.95)
        self.assertEqual((best["coverage"], best["threshold"], best["auto_routed"]), (0.5, 0.95, 2))
        tied = metrics.coverage_at_precision([(0.9, True), (0.9, False)], 0.95)
        self.assertEqual((tied["coverage"], tied["threshold"]), (0.0, None))

    def test_csv_labels_are_normalized(self):
        header = "id,unit,reporter,narrative,gold_category,gold_event_type,gold_harm,gold_serious_reportable,gold_needs_rca,tags\n"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.csv"
            path.write_text(header + 'E-1,ICU,RN,"Wrong dose given, caught at the bedside.",Medication,near miss,'
                            "No harm,no,Yes,med;pump\n", encoding="utf-8")
            event = dataset.load_events(path, QUESTIONS)[0]
            self.assertEqual(event["gold"], {"category": "medication", "event_type": "near_miss", "harm": 0,
                                             "serious_reportable": "false", "needs_rca": "true", "insufficient_info": None})
            self.assertEqual(event["tags"], ["med", "pump"])
            self.assertIn("Unit: ICU", event["state"])
            path.write_text(header + "E-1,ICU,RN,Something happened.,banana,,,,,\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "banana"):
                dataset.load_events(path, QUESTIONS)

    def test_option_shuffle_is_deterministic(self):
        first, orders = dataset.shuffled_choice_questions(QUESTIONS, "seed:PSE-001")
        again, _ = dataset.shuffled_choice_questions(QUESTIONS, "seed:PSE-001")
        self.assertEqual(first, again)
        self.assertEqual(set(orders), {"category", "event_type"})
        for qid, order in orders.items():
            self.assertEqual(sorted(order), sorted(QUESTIONS[qid]["criteria"]))
            self.assertNotEqual(order, list(QUESTIONS[qid]["criteria"]))


class ProviderTests(unittest.TestCase):
    def test_providers_need_only_names_and_never_expose_keys(self):
        env = {"MSDECISION_ENDPOINT": "https://<your-foundry-resource>.services.ai.azure.com/", "MSDECISION_DEPLOYMENT": "decision-1-1"}
        providers = build_providers(env)
        microsoft = providers["msdecision"]
        self.assertTrue(microsoft.configured)
        self.assertEqual(microsoft.url, "https://<your-foundry-resource>.services.ai.azure.com/providers/microsoft/v1/systemone")
        self.assertEqual(microsoft.auth, "Microsoft Entra ID (keyless)")
        self.assertFalse(providers["openjev"].configured)
        self.assertIn("OPENJEV_URL", providers["openjev"].missing)

        secret = "k" * 40
        keyed = build_providers({**env, "MSDECISION_API_KEY": secret, "OPENJEV_URL": "http://localhost:3000",
                                 "OPENJEV_API_KEY": secret, "JEV_API_KEY": secret})
        self.assertEqual(keyed["msdecision"].auth, "API key")
        self.assertEqual(keyed["openjev"].url, "http://localhost:3000/v1/systemone")
        for provider in keyed.values():
            self.assertNotIn(secret, json.dumps(provider.public_info()))


class SampleRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = json.loads((SAMPLE_RUN / "summary.json").read_text(encoding="utf-8"))
        cls.questions = dataset.load_questions(SAMPLE_RUN / "questions.json")["questions"]
        cls.evidence = report.load_evidence()

    def test_sample_run_uses_the_shipped_questions(self):
        fingerprint = dataset.questions_fingerprint(QUESTIONS)
        self.assertEqual(dataset.questions_fingerprint(self.questions), fingerprint)
        self.assertEqual(self.saved["meta"]["questions_fingerprint"], fingerprint)

    def test_rescoring_reproduces_the_published_metrics(self):
        events = dataset.load_events(SAMPLE_RUN / "events.jsonl", self.questions)
        records = [json.loads(line) for line in (SAMPLE_RUN / "results.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        infos = {key: {k: v for k, v in info.items() if k not in ("status", "requests", "errors", "error_examples")}
                 for key, info in self.saved["providers"].items()}
        summary = metrics.summarize(events, self.questions, infos, records, headline_precision=float(self.saved["headline_precision"]))
        for key in ("mean_accuracy", "all_pass", "mean_coverage", "mean_brier", "flip_rate", "paraphrase_consistency"):
            with self.subTest(metric=key):
                self.assertAlmostEqual(summary["overall"]["msdecision"][key], self.saved["overall"]["msdecision"][key])
        self.assertEqual(len(summary["disagreements"]), len(self.saved["disagreements"]))

    def test_published_scorecards_match_evidence(self):
        for name, wins_only in (("scorecard.html", False), ("scorecard-advantages.html", True)):
            with self.subTest(name=name):
                expected = report.render(self.saved, self.questions, self.saved["meta"], self.evidence, wins_only)
                self.assertEqual((SAMPLE_RUN / name).read_text(encoding="utf-8"), expected)

    def test_advantages_view_lists_only_microsoft_wins(self):
        full = report.render(self.saved, self.questions, self.saved["meta"], self.evidence)
        wins = report.render(self.saved, self.questions, self.saved["meta"], self.evidence, wins_only=True)
        self.assertIn("Time per task (ms)", full)
        self.assertNotIn("Time per task (ms)", wins)
        self.assertIn("When2Call: accuracy", wins)


if __name__ == "__main__":
    unittest.main()
