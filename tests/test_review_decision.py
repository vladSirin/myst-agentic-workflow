"""Unit and parity tests for tools/review_decision.py."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


STRUCTURED_SCENARIOS = [
    {"id": "runtime", "round": 1, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1", "evidence_status": "supported"},
    {"id": "static", "round": 1, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1", "evidence_status": "supported"},
    {"id": "unsupported", "round": 1, "axes": {"Standards": "BLOCKING", "Spec": "GREEN"}, "blocker_id": "N1", "evidence_status": "unsupported"},
    {"id": "false-alarm", "round": 1, "axes": {"Standards": "BLOCKING", "Spec": "GREEN"}, "blocker_id": "N1", "evidence_status": "contradicted"},
    {"id": "fixed", "round": 1, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1", "author_fixed": True},
    {"id": "round-two", "round": 2, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q2"},
    {"id": "round-three", "round": 3, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q2"},
    {"id": "last-round", "round": 2, "axes": {"Standards": "WARNING", "Spec": "GREEN"}},
    {"id": "declined", "round": 2, "axes": {"Standards": "BLOCKING", "Spec": "GREEN"}, "blocker_id": "N2", "repeated_decline": True},
    {"id": "resumed", "round": 3, "axes": {"Standards": "BLOCKING", "Spec": "GREEN"}, "blocker_id": "N3"},
    {"id": "after-fix-green", "round": 2, "axes": {"Standards": "GREEN", "Spec": "GREEN"}, "explicit_publish_approval": False},
    {"id": "continuation", "round": 3, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q2", "human_continuation": True},
    {"id": "headless-green", "round": 2, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1",
     "headless_reassessment": {"available": True, "same_axis": True, "tier_at_least_original": True, "complete_context": True, "verdict": "GREEN"}},
    {"id": "headless-higher-tier", "round": 2, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1",
     "headless_reassessment": {"available": True, "same_axis": True, "tier_at_least_original": True, "complete_context": True, "verdict": "GREEN"}},
    {"id": "headless-wrong-axis", "round": 2, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1",
     "headless_reassessment": {"available": True, "same_axis": False, "tier_at_least_original": True, "complete_context": True, "verdict": "GREEN"}},
    {"id": "headless-lower-tier", "round": 2, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1",
     "headless_reassessment": {"available": True, "same_axis": True, "tier_at_least_original": False, "complete_context": True, "verdict": "GREEN"}},
    {"id": "headless-incomplete", "round": 2, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1",
     "headless_reassessment": {"available": True, "same_axis": True, "tier_at_least_original": True, "complete_context": False, "verdict": "GREEN"}},
    {"id": "headless-unavailable", "round": 1, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1",
     "headless_reassessment": {"available": False, "same_axis": False, "tier_at_least_original": False, "complete_context": False, "verdict": None}},
    {"id": "headless-cap", "round": 3, "axes": {"Standards": "GREEN", "Spec": "BLOCKING"}, "blocker_id": "Q1",
     "headless_reassessment": {"available": True, "same_axis": True, "tier_at_least_original": True, "complete_context": True, "verdict": "GREEN"}},
    {"id": "headless-unsupported", "round": 1, "axes": {"Standards": "BLOCKING", "Spec": "GREEN"}, "blocker_id": "N1", "evidence_status": "unsupported",
     "headless_reassessment": {"available": True, "same_axis": True, "tier_at_least_original": True, "complete_context": True, "verdict": None}},
    {"id": "approved-green-publish", "round": 1, "axes": {"Standards": "GREEN", "Spec": "GREEN"}, "preflight_clean": True, "explicit_publish_approval": True},
    {"id": "named-changeset-no-publish-verb", "round": 1, "axes": {"Standards": "GREEN", "Spec": "GREEN"}, "preflight_clean": True, "explicit_publish_approval": False},
    {"id": "preflight-warning-invalidates-approval", "round": 1, "axes": {"Standards": "GREEN", "Spec": "GREEN"}, "preflight_clean": False, "explicit_publish_approval": True},
    {"id": "ready-for-human-refusal", "round": 1, "axes": {"Standards": "GREEN", "Spec": "GREEN"}, "preflight_clean": True, "explicit_publish_approval": True, "ticket_ready_for_human": True},
]


class ReviewDecisionEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_module("review_decision", ROOT / "tools/review_decision.py")
        cls.oracle = load_module("check_review_probes", ROOT / "tools/check_review_probes.py")

    def test_matches_all_24_oracle_decisions_without_hardcoding_ids(self):
        results = [self.engine.decide(s) for s in STRUCTURED_SCENARIOS]
        errors = self.oracle.check_results(results)
        self.assertEqual(errors, [])

    def test_engine_source_never_references_oracle_or_case_ids(self):
        src = (ROOT / "tools/review_decision.py").read_text(encoding="utf-8")
        self.assertNotIn("check_review_probes", src)
        for scenario in STRUCTURED_SCENARIOS:
            if scenario["id"] == "unsupported":
                continue  # enum value in VALID_EVIDENCE, not a fixture ID check
            self.assertNotIn(f'"{scenario["id"]}"', src)

    def test_cli_batch_single_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            in_batch = Path(tmp) / "batch.json"
            out_batch = Path(tmp) / "out.json"
            in_batch.write_text(json.dumps(STRUCTURED_SCENARIOS), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools/review_decision.py"), "--input", str(in_batch), "--output", str(out_batch)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(self.oracle.check_results(json.loads(out_batch.read_text(encoding="utf-8"))), [])

            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps({"round": 0, "axes": {}}), encoding="utf-8")
            bad_proc = subprocess.run(
                [sys.executable, str(ROOT / "tools/review_decision.py"), "--input", str(bad)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(bad_proc.returncode, 1)


if __name__ == "__main__":
    unittest.main()
