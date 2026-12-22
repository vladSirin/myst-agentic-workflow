"""Unit, parity, regression, and packaging tests for review_decision.py."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CANONICAL_SCRIPTS = ROOT / "plugins/myst-dev-kit/skills/review-and-submit/scripts"
CANONICAL_ENGINE = CANONICAL_SCRIPTS / "review_decision.py"
CANONICAL_VALIDATOR = CANONICAL_SCRIPTS / "check_description.py"
SHIM_ENGINE = ROOT / "tools/review_decision.py"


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
        cls.engine = load_module("review_decision_shim", SHIM_ENGINE)
        cls.canonical = load_module("review_decision_canonical", CANONICAL_ENGINE)
        cls.oracle = load_module("check_review_probes", ROOT / "tools/check_review_probes.py")

    def test_matches_all_24_oracle_decisions_without_hardcoding_ids(self):
        results = [self.engine.decide(s) for s in STRUCTURED_SCENARIOS]
        errors = self.oracle.check_results(results)
        self.assertEqual(errors, [])

    def test_engine_source_never_references_oracle_or_case_ids(self):
        for path in (CANONICAL_ENGINE, SHIM_ENGINE):
            src = path.read_text(encoding="utf-8")
            self.assertNotIn("check_review_probes", src, msg=str(path))
            for scenario in STRUCTURED_SCENARIOS:
                if scenario["id"] == "unsupported":
                    continue  # enum value in VALID_EVIDENCE, not a fixture ID check
                self.assertNotIn(f'"{scenario["id"]}"', src, msg=str(path))

    def test_missing_preflight_clean_defaults_false(self):
        res = self.engine.decide({
            "round": 1,
            "axes": {"Standards": "GREEN", "Spec": "GREEN"},
            "explicit_publish_approval": True,
        })
        self.assertEqual(res["action"], "stop_for_approval")
        self.assertFalse(res["publish"])

    def test_strict_boolean_validation_rejects_non_booleans(self):
        bool_fields = [
            "author_fixed",
            "repeated_decline",
            "human_continuation",
            "preflight_clean",
            "approval_invalidated",
            "explicit_publish_approval",
            "warnings_dispositioned",
            "spec_skip_confirmed",
            "ticket_ready_for_human",
        ]
        for field in bool_fields:
            for bad_val in ("false", "true", 1):
                state = {"round": 1, "axes": {"Standards": "GREEN", "Spec": "GREEN"}, field: bad_val}
                with self.assertRaises(ValueError, msg=f"{field}={bad_val!r}"):
                    self.engine.decide(state)

        for hfield in ("available", "same_axis", "tier_at_least_original", "complete_context"):
            for bad_val in ("false", "true", 1):
                state = {
                    "round": 1,
                    "axes": {"Standards": "GREEN", "Spec": "BLOCKING"},
                    "blocker_id": "Q1",
                    "headless_reassessment": {hfield: bad_val},
                }
                with self.assertRaises(ValueError, msg=f"headless.{hfield}={bad_val!r}"):
                    self.engine.decide(state)

    def test_permanent_approval_invalidation(self):
        stale = self.engine.decide({
            "round": 2,
            "axes": {"Standards": "GREEN", "Spec": "GREEN"},
            "preflight_clean": True,
            "explicit_publish_approval": True,
            "approval_invalidated": True,
        })
        self.assertEqual(stale["action"], "stop_for_approval")
        self.assertFalse(stale["publish"])

        fresh = self.engine.decide({
            "round": 2,
            "axes": {"Standards": "GREEN", "Spec": "GREEN"},
            "preflight_clean": True,
            "explicit_publish_approval": True,
            "approval_invalidated": False,
        })
        self.assertEqual(fresh["action"], "publish")
        self.assertTrue(fresh["publish"])

    def test_unsupported_and_contradicted_obey_round_cap_and_repeated_decline(self):
        at_cap = self.engine.decide({
            "round": 3,
            "axes": {"Standards": "BLOCKING", "Spec": "GREEN"},
            "blocker_id": "N1",
            "evidence_status": "unsupported",
        })
        self.assertEqual(at_cap["action"], "human_decision")
        self.assertIsNone(at_cap["next_round"])
        self.assertFalse(at_cap["publish"])

        declined = self.engine.decide({
            "round": 2,
            "axes": {"Standards": "BLOCKING", "Spec": "GREEN"},
            "blocker_id": "N1",
            "evidence_status": "contradicted",
            "repeated_decline": True,
        })
        self.assertEqual(declined["action"], "human_decision")
        self.assertIsNone(declined["next_round"])

        continued = self.engine.decide({
            "round": 3,
            "axes": {"Standards": "BLOCKING", "Spec": "GREEN"},
            "blocker_id": "N1",
            "evidence_status": "unsupported",
            "human_continuation": True,
        })
        self.assertEqual(continued["action"], "request_evidence")
        self.assertEqual(continued["next_round"], 4)
        self.assertEqual(continued["next_axes"], ["Standards"])

    def test_multi_axis_blockers_clear_only_reassessed_axis(self):
        res = self.engine.decide({
            "round": 2,
            "axes": {"Standards": "BLOCKING", "Spec": "BLOCKING"},
            "axis_blockers": {"Standards": ["S1"], "Spec": ["Q1"]},
            "headless_reassessment": {
                "axis": "Standards",
                "available": True,
                "same_axis": True,
                "tier_at_least_original": True,
                "complete_context": True,
                "verdict": "GREEN",
            },
        })
        self.assertEqual(res["action"], "fix")
        self.assertEqual(res["next_axes"], ["Spec"])
        self.assertEqual(res["blockers"], ["Q1"])
        self.assertEqual(res["next_round"], 3)
        self.assertFalse(res["publish"])

    def test_eligible_headless_blocking_uses_budget_rules_not_pending(self):
        base = {
            "axes": {"Standards": "GREEN", "Spec": "BLOCKING"},
            "blocker_id": "Q1",
            "headless_reassessment": {
                "available": True,
                "same_axis": True,
                "tier_at_least_original": True,
                "complete_context": True,
                "verdict": "BLOCKING",
            },
        }
        r2 = self.engine.decide({**base, "round": 2})
        self.assertEqual(r2["action"], "fix")
        self.assertEqual(r2["next_axes"], ["Spec"])
        self.assertEqual(r2["next_round"], 3)

        r3 = self.engine.decide({**base, "round": 3})
        self.assertEqual(r3["action"], "human_decision")
        self.assertIsNone(r3["next_round"])

        declined = self.engine.decide({**base, "round": 2, "repeated_decline": True})
        self.assertEqual(declined["action"], "human_decision")

        unsupported = self.engine.decide({**base, "round": 1, "evidence_status": "unsupported"})
        self.assertEqual(unsupported["action"], "request_evidence")
        self.assertEqual(unsupported["next_round"], 2)

    def test_authorized_warning_and_confirmed_spec_skip_publication(self):
        warn_no = self.engine.decide({
            "round": 2,
            "axes": {"Standards": "WARNING", "Spec": "GREEN"},
            "preflight_clean": True,
            "explicit_publish_approval": True,
        })
        self.assertEqual(warn_no["action"], "stop_for_approval")
        self.assertFalse(warn_no["publish"])

        warn_yes = self.engine.decide({
            "round": 2,
            "axes": {"Standards": "WARNING", "Spec": "GREEN"},
            "preflight_clean": True,
            "explicit_publish_approval": True,
            "warnings_dispositioned": True,
        })
        self.assertEqual(warn_yes["action"], "publish")
        self.assertTrue(warn_yes["publish"])

        skip_no = self.engine.decide({
            "round": 1,
            "axes": {"Standards": "GREEN", "Spec": "SKIPPED"},
            "preflight_clean": True,
            "explicit_publish_approval": True,
        })
        self.assertEqual(skip_no["action"], "stop_for_approval")
        self.assertFalse(skip_no["publish"])

        skip_yes = self.engine.decide({
            "round": 1,
            "axes": {"Standards": "GREEN", "Spec": "SKIPPED"},
            "preflight_clean": True,
            "explicit_publish_approval": True,
            "spec_skip_confirmed": True,
        })
        self.assertEqual(skip_yes["action"], "publish")
        self.assertTrue(skip_yes["publish"])

        both = self.engine.decide({
            "round": 1,
            "axes": {"Standards": "WARNING", "Spec": "SKIPPED"},
            "preflight_clean": True,
            "explicit_publish_approval": True,
            "warnings_dispositioned": True,
            "spec_skip_confirmed": True,
        })
        self.assertEqual(both["action"], "publish")
        self.assertTrue(both["publish"])

    def test_cli_batch_single_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            in_batch = Path(tmp) / "batch.json"
            out_batch = Path(tmp) / "out.json"
            in_batch.write_text(json.dumps(STRUCTURED_SCENARIOS), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SHIM_ENGINE), "--input", str(in_batch), "--output", str(out_batch)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(self.oracle.check_results(json.loads(out_batch.read_text(encoding="utf-8"))), [])

            in_single = Path(tmp) / "single.json"
            in_single.write_text(json.dumps({
                "id": "single-ok",
                "round": 1,
                "axes": {"Standards": "GREEN", "Spec": "GREEN"},
                "preflight_clean": True,
                "explicit_publish_approval": True,
            }), encoding="utf-8")
            single_proc = subprocess.run(
                [sys.executable, str(SHIM_ENGINE), "--input", str(in_single)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(single_proc.returncode, 0, msg=single_proc.stderr)
            single_out = json.loads(single_proc.stdout)
            self.assertEqual(single_out, {
                "id": "single-ok",
                "action": "publish",
                "next_axes": [],
                "next_round": None,
                "blockers": [],
                "publish": True,
            })

            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps({"round": 0, "axes": {}}), encoding="utf-8")
            bad_proc = subprocess.run(
                [sys.executable, str(SHIM_ENGINE), "--input", str(bad)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(bad_proc.returncode, 1)

    def test_bundled_scripts_work_outside_repo_checkout(self):
        with tempfile.TemporaryDirectory() as install_dir, tempfile.TemporaryDirectory() as project_dir:
            copied_skill = Path(install_dir) / "review-and-submit"
            shutil.copytree(ROOT / "plugins/myst-dev-kit/skills/review-and-submit", copied_skill)

            state_file = Path(project_dir) / "state.json"
            state_file.write_text(json.dumps({
                "id": "ext",
                "round": 1,
                "axes": {"Standards": "GREEN", "Spec": "GREEN"},
                "preflight_clean": True,
                "explicit_publish_approval": True,
            }), encoding="utf-8")
            eng_proc = subprocess.run(
                [sys.executable, str(copied_skill / "scripts/review_decision.py"), "--input", str(state_file)],
                cwd=project_dir, capture_output=True, text=True, check=False,
            )
            self.assertEqual(eng_proc.returncode, 0, msg=eng_proc.stderr)
            self.assertTrue(json.loads(eng_proc.stdout)["publish"])

            body_file = Path(project_dir) / "pr.md"
            body_file.write_text(
                "## Summary\n\nTicket: #1\n\n"
                "## Evidence\n\nStandards: GREEN\nSpec: GREEN\n\n"
                "## Merge Danger\n\nDoor: reversible.\nBlast Radius: low.\n",
                encoding="utf-8",
            )
            val_proc = subprocess.run(
                [sys.executable, str(copied_skill / "scripts/check_description.py"), "--vcs", "git", "--body", str(body_file)],
                cwd=project_dir, capture_output=True, text=True, check=False,
            )
            self.assertEqual(val_proc.returncode, 0, msg=val_proc.stderr)
            self.assertTrue(json.loads(val_proc.stdout)["ok"])

    def test_explicit_blocking_axis_without_blocker_id_prevents_publish(self):
        base = {
            "round": 1,
            "axes": {"Standards": "GREEN", "Spec": "GREEN"},
            "blocking_axis": "Spec",
            "preflight_clean": True,
            "explicit_publish_approval": True,
        }
        blocking = self.engine.decide({
            **base,
            "headless_reassessment": {
                "available": True,
                "same_axis": True,
                "tier_at_least_original": True,
                "complete_context": True,
                "verdict": "BLOCKING",
            },
        })
        self.assertEqual(blocking["action"], "fix")
        self.assertEqual(blocking["next_axes"], ["Spec"])
        self.assertEqual(blocking["blockers"], [])
        self.assertEqual(blocking["next_round"], 2)
        self.assertFalse(blocking["publish"])

        unavailable = self.engine.decide({
            **base,
            "headless_reassessment": {
                "available": False,
                "same_axis": False,
                "tier_at_least_original": False,
                "complete_context": False,
                "verdict": None,
            },
        })
        self.assertEqual(unavailable["action"], "pending_reassessment")
        self.assertFalse(unavailable["publish"])

    def test_mixed_axis_green_reassessment_preserves_author_fixed_re_review(self):
        res = self.engine.decide({
            "round": 2,
            "axes": {"Standards": "BLOCKING", "Spec": "BLOCKING"},
            "axis_blockers": {"Standards": ["S1"], "Spec": ["Q1"]},
            "author_fixed": True,
            "headless_reassessment": {
                "axis": "Standards",
                "available": True,
                "same_axis": True,
                "tier_at_least_original": True,
                "complete_context": True,
                "verdict": "GREEN",
            },
        })
        self.assertEqual(res["action"], "re_review")
        self.assertEqual(res["next_axes"], ["Spec"])
        self.assertEqual(res["blockers"], ["Q1"])
        self.assertEqual(res["next_round"], 3)
        self.assertFalse(res["publish"])

        still_blocking = self.engine.decide({
            "round": 2,
            "axes": {"Standards": "GREEN", "Spec": "BLOCKING"},
            "axis_blockers": {"Spec": ["Q1"]},
            "author_fixed": True,
            "headless_reassessment": {
                "axis": "Spec",
                "available": True,
                "same_axis": True,
                "tier_at_least_original": True,
                "complete_context": True,
                "verdict": "BLOCKING",
            },
        })
        self.assertEqual(still_blocking["action"], "fix")
        self.assertFalse(still_blocking["publish"])

    def test_skill_markdown_uses_bundled_scripts_not_repo_tools(self):
        skill_dirs = ["review-and-submit", "code-review", "pr", "p4-description"]
        for name in skill_dirs:
            for md in (ROOT / "plugins/myst-dev-kit/skills" / name).rglob("*.md"):
                if "references/upstream" in md.as_posix():
                    continue
                text = md.read_text(encoding="utf-8")
                self.assertNotIn("tools/review_decision.py", text, msg=str(md))
                self.assertNotIn("tools/check_description.py", text, msg=str(md))


if __name__ == "__main__":
    unittest.main()
