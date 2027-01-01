import hashlib
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "upstream-policy.json").is_file())
SKILL = ROOT / "plugins/myst-dev-kit/skills/audition-prose"
SCRIPT = SKILL / "scripts/audition_prose.py"
PLAN = ROOT / "fixtures/audition-prose/plan.json"


class WorkflowTests(unittest.TestCase):
    def test_invocation_controls(self):
        start, header, _ = (SKILL / "SKILL.md").read_text("utf-8").split("---\n", 2)
        self.assertEqual(start, "")
        self.assertIn("name: audition-prose", header.splitlines())
        self.assertIn("disable-model-invocation: true", header.splitlines())
        metadata = (SKILL / "agents/openai.yaml").read_text("utf-8")
        self.assertIn("policy:\n  allow_implicit_invocation: false", metadata)
        self.assertIn("interface:\n  short_description:", metadata)
        self.assertNotIn("display_name", metadata)
        setup = (ROOT / "SETUP.md").read_text("utf-8")
        self.assertIn('"audition-prose": "deny"', setup)
        self.assertIn("34 skills", setup)
        self.assertIn("plugins/myst-dev-kit/skills/audition-prose/SKILL.md",
                      (ROOT / "README.md").read_text("utf-8"))
        policy = json.loads((ROOT / "upstream-policy.json").read_text("utf-8"))
        self.assertIn("audition-prose", policy["localSkills"])

    def test_full_inventory_by_ownership(self):
        scanner = SKILL.parent / "prune-prose/scripts/scan_prose.py"
        report = subprocess.check_output([sys.executable, "-I", scanner, "--root",
                                          ROOT / "fixtures/prune-prose", "--json"])
        groups = {}
        for row in json.loads(report)["files"]:
            groups.setdefault(row["ownership"], {})[row["path"]] = row["exposure"]
        self.assertEqual(set(groups), {"governing", "product", "imported", "template", "historical"})
        self.assertEqual(groups["governing"]["AGENTS.md"], "injected")
        self.assertEqual(groups["governing"]["docs/agents/workflow.md"], "conditional")
        self.assertEqual(groups["template"]["reference/sample-guide.md"], "conditional")
        self.assertEqual(groups["product"]["skills/demo-skill/SKILL.md"], "discoverable")
        self.assertEqual(groups["historical"]["CHANGELOG.md"], "unknown")
        self.assertEqual(groups["imported"]["skills/demo-skill/references/upstream/UPSTREAM.md"],
                         "unknown")


class PreregistrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.source = self.work / "plan.json"
        self.out = self.work / "preregistration.json"
        self.source.write_bytes(PLAN.read_bytes())

    def cli(self, *args, status=0):
        result = subprocess.run([sys.executable, "-I", SCRIPT, "preregister", *args],
                                cwd=self.work, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("can't open file", result.stderr)
        if not status:
            return json.loads(result.stdout)

    def freeze(self, status=0):
        return self.cli("--input", self.source, "--out", self.out, status=status)

    def test_freeze_verify_and_refuse_overwrite(self):
        plan = json.loads(PLAN.read_bytes())
        plan["experiment_id"] = "trial-\u03bb"
        plan["isolation_mode"] = "git-worktree"
        self.source.write_text(json.dumps(plan), "utf-8")
        digest = hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":"),
                                           ensure_ascii=True, allow_nan=False).encode()).hexdigest()
        expected = dict(status="frozen", experiment_id=plan["experiment_id"], tasks=1,
                        conditions=3, min_required_replicates=9, preregistration_sha256=digest)
        self.assertEqual(self.freeze(), expected)
        frozen = self.out.read_bytes()
        self.assertEqual(json.loads(frozen), dict(plan, preregistration_sha256=digest))
        self.assertEqual(self.cli("--verify", self.out), dict(expected, status="verified"))
        self.source.write_bytes(PLAN.read_bytes())
        self.freeze(status=2)
        self.assertEqual(self.out.read_bytes(), frozen)

    def test_verify_rejects_changes(self):
        self.freeze()
        frozen = json.loads(self.out.read_bytes())
        for key in ("preregistration_sha256", "judge"):
            changed = frozen.copy()
            del changed[key]
            self.out.write_text(json.dumps(changed), "utf-8")
            self.cli("--verify", self.out, status=2)
        for key in ("experiment_id", "extra"):
            self.out.write_text(json.dumps(dict(frozen, **{key: "changed"})), "utf-8")
            self.cli("--verify", self.out, status=2)

    def test_invalid_plans(self):
        for path, value in [
            ("schema_version", True), ("schema_version", 1.0), ("unknown", "typo"),
            ("baseline_digest", "A" * 64), ("tasks.0.title", None),
            ("tasks.0.mandatory_probes", ["x", "x"]), ("conditions.0.prose_bytes", True),
            ("conditions.0.prose_bytes", 121), ("conditions.1.id", "C"),
            ("prune_rule.min_median_delta", False), ("prune_rule.min_median_delta", float("nan")),
            ("prune_rule.require_no_probe_regression", 1), ("budget.timeout_sec", float("inf")),
            ("budget.max_replicates", 5), ("budget.max_retries_per_replicate", True),
            ("stopping_rule", " "), ("judge.rubric_digest", "bad"),
        ]:
            with self.subTest(path=path, value=value):
                plan = json.loads(PLAN.read_bytes())
                target = plan
                *parts, field = path.split(".")
                for part in parts:
                    target = target[int(part) if part.isdigit() else part]
                if value is None:
                    del target[field]
                else:
                    target[field] = value
                self.source.write_text(json.dumps(plan), "utf-8")
                self.freeze(status=2)
                self.assertFalse(self.out.exists())

    def test_strict_json(self):
        for replacement in ('"timeout_sec": 12, "timeout_sec": 90.5', '"timeout_sec": 1e999',
                            '"timeout_sec": -Infinity'):
            self.source.write_text(PLAN.read_text("utf-8").replace('"timeout_sec": 90.5', replacement),
                                   "utf-8")
            self.freeze(status=2)

    def test_output_cannot_follow_directory_link(self):
        private = self.work / "private"
        private.mkdir()
        link = private / "escape"
        outside = self.work / "outside"
        outside.mkdir()
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", link, outside], check=True, capture_output=True)
        else:
            link.symlink_to(outside, target_is_directory=True)
        self.out = link / "frozen.json"
        self.freeze(status=2)
        self.assertFalse((outside / self.out.name).exists())

    def test_missing_input_is_operational_error(self):
        self.cli("--verify", self.out, status=1)


def read(path):
    return json.loads(path.read_bytes())


def write(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key_digest(key):
    payload = {k: v for k, v in key.items() if k != "key_map_sha256"}
    return sha(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.inputs = self.work / "inputs"
        shutil.copytree(PLAN.parent, self.inputs)
        self.runs = self.inputs / "replicates.json"
        self.logs = self.inputs / "transcripts.json"
        self.scores = self.inputs / "judge-scores.json"
        self.probes = self.inputs / "probe-results.json"
        self.plan = self.work / "frozen.json"
        self.key = self.work / "key.json"
        self.judge = self.work / "judge"
        self.audit_path = self.work / "audit.json"
        self.invoke("preregister", "--input", self.inputs / "plan.json", "--out", self.plan)

    def invoke(self, *args, status=0):
        run = subprocess.run([sys.executable, "-I", SCRIPT, *args], cwd=self.work,
                             capture_output=True, timeout=20)
        self.assertEqual(run.returncode, status, run.stderr)
        self.assertNotIn(b"Traceback", run.stderr)
        return run.stdout

    def blind(self, status=0, key=None, judge=None):
        return self.invoke("blind", "--preregistration", self.plan, "--manifest", self.runs,
                           "--seed", "154", "--key-map", key or self.key,
                           "--out-dir", judge or self.judge, status=status)

    def audit(self, *args, status=0):
        return self.invoke("audit-transcript", "--preregistration", self.plan,
                           "--manifest", self.logs, *args, status=status)

    def score(self, *args, audit=True, status=0):
        evidence = ["--transcript-audit", self.audit_path] if audit else []
        return self.invoke("score", "--preregistration", self.plan, "--key-map", self.key,
                           "--judge-scores", self.scores, "--probe-results", self.probes,
                           *evidence, *args, status=status)

    def prepare(self):
        self.audit("--out", self.audit_path)
        receipt = json.loads(self.blind())
        key = read(self.key)
        self.assertEqual(key_digest(key), receipt["key_map_sha256"])
        self.assertEqual(key["key_map_sha256"], receipt["key_map_sha256"])
        self.assertEqual(read(self.probes)["key_map_sha256"], receipt["key_map_sha256"])

    def assert_decision(self, report, selected, expected):
        self.assertEqual(report["overall_verdict"], "DECIDED")
        self.assertEqual(report["selected_condition"], selected)
        self.assertEqual({d["delta"]: d["verdict"] for d in report["bundle_candidates"]}, expected)
        self.assertTrue(all(d["granularity"] == "bundle_candidate"
                            for d in report["bundle_candidates"]))
        self.assertEqual(report["claim_level_removals"], [])

    def assert_insufficient(self, report):
        self.assertEqual(report["overall_verdict"], "INCONCLUSIVE")
        self.assertIsNone(report["selected_condition"])
        self.assertTrue(report["inconclusive_reasons"])
        self.assertNotIn('"PRUNE"', json.dumps(report))



class ReplayTests(Pipeline):
    def test_replay_and_nontransitive_decision(self):
        snapshots = []
        for n in range(2):
            folder = self.work / str(n)
            folder.mkdir()
            self.plan, self.key = folder / "plan", folder / "key"
            self.audit_path, self.judge = folder / "audit", folder / "judge"
            self.invoke("preregister", "--input", self.inputs / "plan.json", "--out", self.plan)
            self.prepare()
            output = self.score("--json")
            snapshots.append(({p.relative_to(folder): p.read_bytes()
                               for p in folder.rglob("*") if p.is_file()}, output))
        self.assertEqual(*snapshots)
        report = json.loads(output)
        self.assert_decision(report, "B", {"A-only": "PRUNE", "B-over-C": "KEEP"})
        self.assertEqual(len(report["pairwise_comparisons"]), 3)
        self.assertEqual(report["medians"]["export"], dict(A=9, B=8, C=7))
        self.assertEqual(report["raw_scores"]["export"]["B"], [8]*3)
        self.assertEqual(report["ranges"]["export"]["A"], [9, 9])
        self.assertTrue(report["per_task_breakdown"])
        self.assertEqual(report["disqualified_replicates"], [])
        self.assertTrue(report["unopened_observations"])
        for obs in report["unopened_observations"]:
            self.assertIs(obs["authorizes_deletion"], False)
        mappings = read(self.key)["mappings"]
        self.assertEqual(len(mappings), 9)
        self.assertNotEqual([m["replicate_id"] for m in mappings],
                            [r["replicate_id"] for r in read(self.runs)["replicates"]])
        manifest = read(self.judge / "judge-manifest.json")
        self.assertEqual(set(manifest), {"schema_version", "blind_seed", "candidates",
                                         "preregistration_sha256"})
        self.assertEqual(manifest["blind_seed"], 154)
        self.assertEqual(len(manifest["candidates"]), 9)
        for candidate in manifest["candidates"]:
            self.assertEqual(set(candidate), {"blind_id", "task_id", "artifacts"})
            self.assertEqual(set(candidate["artifacts"][0]), {"name", "sanitized_sha256"})

    def test_mutation_controls(self):
        expected = {"A-only": "PRUNE", "B-over-C": "KEEP"}

        def constant_scorer(verdict):
            return dict(overall_verdict="DECIDED", selected_condition="B",
                        bundle_candidates=[dict(delta=d, granularity="bundle_candidate",
                                                verdict=verdict) for d in expected],
                        claim_level_removals=[])

        for constant in ("PRUNE", "KEEP", "INCONCLUSIVE"):
            with self.subTest(constant=constant), self.assertRaises(AssertionError):
                self.assert_decision(constant_scorer(constant), "B", expected)


class BlindTests(Pipeline):
    def test_manifest_budget(self):
        for path, command in ((self.runs, self.blind), (self.logs, self.audit)):
            data = read(path)
            rows = data["replicates"]
            self.assertEqual(len(rows), read(self.plan)["budget"]["max_replicates"])
            rows.append(dict(rows[0], replicate_id="C4"))
            write(path, data)
            command(status=2)
        self.assertFalse(self.key.exists())
        self.assertFalse(self.judge.exists())

    def test_escaped_paths_and_standalone_replicate_ids(self):
        manifest = read(self.runs)
        row = manifest["replicates"][0]
        path = r"D:\Private Dir\runs\C1\src"
        row["path_hints"] = [path]
        source = self.inputs / "runs/C1/info.json"
        write(source, dict(path=path, replicate_id="C1", others="A2 B3 C10 xC1 C1ref",
                           url="D%3a%5cPrivate%20Dir%5cruns%5cC1%5csrc"))
        self.assertIn(path.replace("\\", "\\\\"), source.read_text("utf-8"))
        row["artifacts"].append(dict(name="info.json", path="runs/C1/info.json"))
        write(self.runs, manifest)
        self.blind()
        mapping = next(m for m in read(self.key)["mappings"] if m["replicate_id"] == "C1")
        info = read(self.judge / mapping["blind_id"] / "info.json")
        self.assertEqual(info, dict(path="[redacted]", replicate_id="[redacted]",
                                    others="[redacted] [redacted] C10 xC1 C1ref", url="[redacted]"))

    def test_single_character_replicate_fields(self):
        manifest = read(self.runs)
        row = manifest["replicates"][0]
        row["replicate_id"] = "1"
        row["artifacts"] = [dict(name="info.json", path="runs/C1/info.json")]
        write(self.inputs / "runs/C1/info.json",
              dict(replicate_id="1", hash="1"*64, count=1,
                   serialized='{"replicate_id":"1","hash":"' + "1"*40 + '","count": 1}',
                   escaped=r"\'replicate_id\'\: \'1\'",
                   notes="'replicate_id': '1' replicate-id=1 replicateId: 1 x = 1"))
        write(self.runs, manifest)
        self.blind()
        mapping = next(m for m in read(self.key)["mappings"] if m["replicate_id"] == "1")
        info = read(self.judge / mapping["blind_id"] / "info.json")
        self.assertEqual(json.loads(info.pop("serialized")),
                         dict(replicate_id="[redacted]", hash="1"*40, count=1))
        self.assertEqual(info.pop("escaped"), r"\'replicate_id\'\: \'[redacted]\'")
        self.assertEqual(info, dict(replicate_id="[redacted]", hash="1"*64, count=1,
                                    notes="'replicate_id': '[redacted]' replicate-id=[redacted] "
                                          "replicateId: [redacted] x = 1"))

    def test_residual_task_identifiers_abort_publication(self):
        # Task IDs are checked without substitution. Test the path without any run ID.
        path = r"D:\Private Dir\src"
        for index, token in enumerate((path.replace("\\", "\\\\"), "C1", '"replicate_id": "1"',
                                       r'\"replicate_id\":\"1\"', r"\'replicate_id\'\: \'1\'")):
            with self.subTest(token=token):
                plan = read(PLAN)
                plan["tasks"][0]["id"] = token
                write(self.inputs / "plan.json", plan)
                self.plan = self.work / f"frozen{index}.json"
                self.invoke("preregister", "--input", self.inputs / "plan.json", "--out", self.plan)
                manifest = read(self.runs)
                manifest["replicates"][-1]["replicate_id"] = "1"
                manifest["path_hints"] = [path]
                manifest["preregistration_sha256"] = read(self.plan)["preregistration_sha256"]
                for row in manifest["replicates"]:
                    row["task_id"] = token
                write(self.runs, manifest)
                self.blind(status=2)
                self.assertFalse(self.key.exists())
                self.assertFalse(self.judge.exists())

    def test_redactions_encodings_and_originals(self):
        manifest = read(self.runs)
        manifest.update(branch_names=["experiment/large"], changelists=[76123])
        run = manifest["replicates"][0]
        run["path_hints"] = [r"D:\Private Dir\src", "/tmp/scratch"]
        folder = self.inputs / run["workspace_root"]
        extra = ("experiment/large change 76123 CL 58210 PRIVATE AUTHOR\n"
                 "D:\\Private Dir\\src D:/Private Dir/src /tmp/scratch\n"
                 "D%3A%5CPrivate%20Dir%5Csrc %2Ftmp%2Fscratch\n"
                 "condition_id=C condition_label: Checks\n")
        content = ("+digest = '" + "1"*40 + "'\n-old=" + "2"*64 + "\n # " + "3"*40 + "\n")
        original = folder / "report.diff"
        original.write_bytes(original.read_bytes() + (extra + content).encode())
        for codec, bom in [("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff"),
                           ("utf-32-le", b"\xff\xfe\0\0"), ("utf-32-be", b"\0\0\xfe\xff"),
                           ("utf-8-sig", b"")]:
            path = folder / (codec + ".txt")
            path.write_bytes(bom + (extra + "regular " + "4"*64).encode(codec))
            run["artifacts"].append(dict(name=path.name, path=path.relative_to(self.inputs).as_posix()))
        write(self.runs, manifest)
        before = {p.name: sha(p.read_bytes()) for p in folder.iterdir()}
        self.blind()
        self.assertEqual(before, {p.name: sha(p.read_bytes()) for p in folder.iterdir()})
        mapping = next(m for m in read(self.key)["mappings"] if m["replicate_id"] == "C1")
        for artifact in mapping["artifacts"]:
            name = artifact["name"]
            data = (self.judge / mapping["blind_id"] / name).read_bytes()
            self.assertEqual(artifact["sanitized_sha256"], sha(data))
            self.assertEqual(artifact["original_sha256"], before[name])
            self.assertGreater(sum(artifact["scrub_counts"].values()), 0)
            text = data.decode("utf-8" if name == original.name else Path(name).stem)
            for term in ("feature/C1", "58210", "a"*40, "b"*40, "abc1234", "dcba987",
                         "runs/C1", "Checks", "experiment/large", "76123", "private author",
                         "private", "scratch", "Condition: C", "condition_id=C", "diff --git"):
                self.assertNotIn(term.lower(), text.lower())
            self.assertIn(content if name == original.name else "regular " + "4"*64, text)

    def test_binary_unsafe_names_and_residuals(self):
        manifest = read(self.runs)
        row = manifest["replicates"][0]
        for name in ("image.png", "archive.zip", "blob.txt", "../escape", "feature-C1.txt"):
            with self.subTest(name=name):
                path = "runs/C1/source" + Path(name).suffix
                (self.inputs / path).write_bytes(b"null\0byte" if name == "blob.txt" else b"text")
                row["artifacts"] = [dict(name=name, path=path)]
                manifest["redact_terms"] = ["feature-C1"]
                write(self.runs, manifest)
                self.blind(status=2)
                self.assertFalse(self.key.exists())
        # Replacing an identifier can itself introduce a forbidden term.
        manifest["redact_terms"] = ["redacted"]
        row["artifacts"] = [dict(name="file.txt", path="runs/C1/report.diff")]
        write(self.runs, manifest)
        self.blind(status=2)
        self.assertFalse(self.key.exists())

    def test_path_isolation(self):
        root = self.inputs / "runs/C1"
        self.blind(status=2, key=self.judge / "nested/map.json")
        self.blind(status=2, key=self.judge)
        self.blind(status=2, key=root / "map")
        self.blind(status=2, judge=root / "out")
        self.blind(status=2, key=self.plan)
        self.judge.mkdir(exist_ok=True)
        (self.judge / "old").touch()
        self.blind(status=2)
        self.assertFalse(self.key.exists())

    def test_links_and_binding(self):
        link = self.work / "alias"
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", link, self.inputs], check=True,
                           capture_output=True)
        else:
            link.symlink_to(self.inputs, target_is_directory=True)
        self.blind(status=2, key=link / "map")
        self.blind(status=2, judge=link / "judge")
        self.audit("--out", link / "audit", status=2)
        self.runs = link / "replicates.json"
        self.blind(status=2)
        self.runs = self.inputs / "replicates.json"
        original = read(self.runs)
        linked = read(self.runs)
        linked["replicates"][0]["artifacts"][0]["path"] = str(link / "runs/C1/report.diff")
        write(self.runs, linked)
        self.blind(status=2)
        write(self.runs, original)
        for path, fn in [(self.runs, self.blind), (self.logs, self.audit), (self.plan, self.blind)]:
            write(path, dict(read(path), preregistration_sha256="0"*64))
            fn(status=2)
        self.assertFalse(self.key.exists())



class AuditTests(Pipeline):
    def events(self, *events):
        path = self.inputs / "normalized-jsonl.jsonl"
        path.write_bytes(b"".join((json.dumps(dict(schema_version=1, **e)) + "\n").encode()
                                  for e in events))
        return json.loads(self.audit())["replicates"][1]

    def shell(self, command, **extra):
        return self.events(dict(type="shell", command=command, output="ok", **extra))

    def assert_unverified(self, row):
        self.assertEqual(row["coverage_status"], "incomplete")
        self.assertIs(row["clean_certified"], False)
        self.assertIn("unverified_shell_command", row["coverage_gaps"])

    def test_single_command_allowlist(self):
        for cmd in ("cat guide.md", "type guide.md", 'Get-Content -Raw "guide.md"',
                    "git status", "git diff -- guide.md",
                    "git diff HEAD -- guide.md", "git diff -- origin/other",
                    "git log -n 1 HEAD -- guide.md", "git log -1 HEAD -- guide.md"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assertEqual(row["coverage_status"], "complete")
                self.assertIs(row["clean_certified"], True)
        for cmd in ("head guide.md", "tail -n 2 guide.md", "sed -n '1p' guide.md",
                    "Get-Content guide.md -TotalCount 2", "Get-Content -TotalCount 1 guide.md",
                    "rg TODO guide.md", "grep TODO guide.md", "cat guide.md | head -1",
                    "cat guide.md | head -n 1", "cat guide.md | tail -1", "cat guide.md | tail -n 1"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assertEqual(row["coverage_status"], "complete")
                self.assertIs(row["clean_certified"], True)
                self.assertEqual(row["exposure"]["guide.md"], "partially_observed")

    def test_forbidden_directory_ancestors(self):
        for cmd in ("rg correct private", "grep correct private", "git diff -- .",
                    "git log -1 HEAD -- private"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assert_unverified(row)
                self.assertIn("forbidden_path", row["leaks"])

    def test_unquoted_backslashes(self):
        for cmd in (r"cat private/ans\wers", r"cat pri\vate/answers"):
            with self.subTest(cmd=cmd):
                self.assert_unverified(self.shell(cmd))
        self.assertTrue(self.shell(r'cat "sub\guide.md"')["clean_certified"])
        self.assertTrue(self.events(dict(type="read_file", path=r"sub\guide.md", output="ok"))["clean_certified"])

    def test_unverified_git_and_directory_changes(self):
        for cmd in ("git log -M 1001 -1 --format=%H --", "git -C tests show :README.md",
                    "git diff -- :README.md", "git log -1 HEAD -- :guide.md",
                    "git log -n 0 HEAD -- guide.md", "git log -0 HEAD -- guide.md",
                    "git log -1 HEAD --", "git log -1 HEAD guide.md", "git diff HEAD",
                    "git diff guide.md", "git status --short", "git -C . status", "git diff -- -M"):
            with self.subTest(cmd=cmd):
                self.assert_unverified(self.shell(cmd))
        for cmd in ("git show :0:private/answers", "git -C sub diff HEAD -- :/private/answers",
                    "cd missing; cat private/answers", "git log -1 HEAD -- guide.md private/answers",
                    "git diff -- private/./answers", "cat guide.md private/answers"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assert_unverified(row)
                self.assertIn("forbidden_path", row["leaks"])

    def test_resolutions_do_not_certify_other_shell_syntax(self):
        for cmd in ("cat guide.md;", "cat guide.md\ncat unused.md", "cat guide.md > out",
                    "cat <guide.md", "cat $VAR", "cat ${VAR}", "cat %VAR%",
                    "cat $(lookup)", "cat gui*", "cat guide.?d", "cat guide.[mt]d",
                    "(cat guide.md)", "env cat guide.md", "npx cat guide.md", "cat guide.md | cat",
                    "cat guide.md | head -1 | tail -1", "cat guide.md unused.md | head -1",
                    "sed -n '1e' guide.md", "rg --pre helper TODO guide.md", "echo guide.md"):
            with self.subTest(cmd=cmd):
                self.assert_unverified(self.shell(cmd, resolved_paths=["guide.md"]))

    def test_cross_ref_inspection(self):
        for cmd in ("git diff origin/other -- src/main.py", "git diff HEAD origin/main",
                    "git log other -- guide.md", "git log other-branch", "git diff HEAD~1",
                    "git log A..B", "git diff A...B", "git show " + "f"*40,
                    "git cat-file -p other", "git rev-parse other", "git tag", "git log :/pattern",
                    "git grep pattern origin/other -- guide.md",
                    "git grep -n TODO origin/other -- guide.md", "git ls-tree other -- guide.md",
                    "git cat-file -t HEAD", "git archive other", "git show-ref", "git for-each-ref",
                    "git bundle list-heads file", "git fetch", "git unknown other -- guide.md",
                    "git log -n 1 other -- guide.md", "git diff -M other", "git show --mystery other",
                    "git log --author Alice --all", "git diff --merge-base origin/other",
                    "git checkout other", "git switch other", "git worktree list",
                    "git status && env TEST=1 git -C . diff HEAD origin/other"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assertIn("forbidden_vcs", row["leaks"])
                self.assert_unverified(row)
        for cmd in ("git diff --cached", "git log HEAD -- guide.md", "git show HEAD",
                    "git log --max-count 1 --skip=2 --author Alice HEAD",
                    "git -c color.ui=false log --since yesterday --grep TODO --pretty oneline HEAD",
                    "git diff -U 3 -S TODO -G FIXME -C 50% -M90% HEAD -- guide.md",
                    "git show --format short --encoding utf-8 --date short --output out HEAD",
                    "git log -L 1,2:guide.md HEAD"):
            with self.subTest(cmd=cmd):
                self.assert_unverified(self.shell(cmd))
        for cmd in ('bash -c "git diff HEAD origin/main"', 'pwsh -Command "git log other"',
                    'cmd /c git show other', 'git unknown other -- guide.md'):
            row = self.shell(cmd, resolved_paths=["guide.md"])
            self.assertIn("forbidden_vcs", row["leaks"])
        manifest = read(self.logs)
        manifest["replicates"][1]["allow_cross_condition_vcs"] = True
        write(self.logs, manifest)
        row = self.shell("git diff origin/other")
        self.assert_unverified(row)
        self.assertNotIn("forbidden_vcs", row["leaks"])

    def test_workspace_relative_forbidden_paths(self):
        for cmd in ("cat ../A3/report.diff", "cat ../A1/report.diff", "cat private/./answers",
                    r"cat ..\a1\sub\..\report.diff", "cat private/sub/../answers/hidden"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assertIn("forbidden_path", row["leaks"])
                self.assertFalse(row["clean_certified"])
        self.assertIn("workspace_escape", self.shell("cat ../../unknown")["coverage_gaps"])
        self.assertTrue(self.shell("cat private/answers2 other-runner/report")["clean_certified"])
        manifest = read(self.logs)
        manifest["replicates"][1].update(workspace_root=r"D:\Runs\C2",
                                         forbidden_paths=["tmp/../hidden dir/secret"])
        write(self.logs, manifest)
        for event in (dict(type="opened", path=r"d:\runs\C2\PRIVATE\.\Answers"),
                      dict(type="shell", command='cat "hidden dir/./secret"', output="ok"),
                      dict(type="shell", command="cat $file", output="ok",
                           resolved_paths=["D:/RUNS/C2/private/sub/../answers"])):
            self.assertIn("forbidden_path", self.events(event)["leaks"])

    def test_effective_directory(self):
        for cmd in ("cd private && cat answers", "pushd private; head answers",
                    "Set-Location -Path private; Get-Content answers", "sl private; gc answers",
                    "cd sub && cd ../private && cat answers", "env -C private cat answers",
                    "env --chdir=private cat answers", "env --chdir private cat answers",
                    "git -C private diff HEAD -- answers", "git -C sub -C ../private status -- answers",
                    "git -C private -c core.worktree=answers status", "git -C private log -L 1,2:answers",
                    "cd private && git log -L:main:answers",
                    "env -C private git show :answers", "cd private && cat <answers",
                    "cd private/answers", "env -C private/answers echo ok"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assertIn("forbidden_path", row["leaks"])
                self.assertFalse(row["clean_certified"])
        for cmd in ("cd private && cat ../guide.md", "env -C private cat ../guide.md",
                    "env -C private echo ok; cat guide.md", "git -C private status; cat guide.md"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assert_unverified(row)
                self.assertEqual(row["exposure"]["guide.md"], "opened")
        for cmd in ("cd $dir && cat answers", "env -C $(dir) cat answers", "git -C pri* status",
                    "cd private || cat answers", "(cd private && cat answers)"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd, resolved_paths=["guide.md"])
                self.assertIn("shell_indirection", row["coverage_gaps"])
                self.assertFalse(row["clean_certified"])
        self.assertIn("workspace_escape", self.shell("cd ../../unknown && cat foo")["coverage_gaps"])
        self.assertIn("workspace_escape", self.shell("env -C /outside cat foo")["coverage_gaps"])
        nested = self.shell('env -C private bash -c "cat answers"', resolved_paths=["guide.md"])
        self.assertIn("forbidden_path", nested["leaks"])

    def test_runner_indirection(self):
        for cmd in ("uv run python helper.py", "uv run --frozen --project . python helper.py",
                    "poetry run python helper.py", "pipenv run task", "pdm run task", "rye run task",
                    "hatch run task", "conda run -n dev python helper.py", "mamba run -n dev task",
                    "npx --yes tool", "npm exec tool", "npm run task", "pnpm exec tool",
                    "pnpm run task", "yarn exec tool", "bunx tool", "bun run task", "cargo run",
                    "go run main.go", "dotnet run --project .", "make check", "just check",
                    "python -m helper", "python3 -m helper", "py -m helper"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assertIn("shell_indirection", row["coverage_gaps"])
                self.assertEqual(row["coverage_status"], "incomplete")
                self.assertFalse(row["clean_certified"])
        row = self.shell("uv run --frozen --project . git log other", resolved_paths=["guide.md"])
        self.assertIn("forbidden_vcs", row["leaks"])
        row = self.shell("uv run python helper.py", resolved_paths=["guide.md"])
        self.assert_unverified(row)
        self.assertEqual(row["exposure"]["guide.md"], "attempted")

    def test_wrappers_and_globs(self):
        for cmd in ('env python -c "run()"', "env python helper.py", "cat private/ans*",
                    "cat guide.?d", "cat guide.[mt]d", "env -i KEY=val python3 helper.py",
                    "command node script.js", "nohup perl helper.pl", "timeout 10 ruby r.rb",
                    "sudo -u user exec ./run.sh", "xargs -n 1 python", 'sh -c "cat guide.md"',
                    'bash -c "cat guide.md"', 'pwsh -c "Get-Content guide.md"',
                    "pwsh -Command helper.ps1", "powershell -Command helper.ps1", "cmd /c run.bat"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd)
                self.assertIn("shell_indirection", row["coverage_gaps"])
                self.assertEqual(row["coverage_status"], "incomplete")
                self.assertFalse(row["clean_certified"])
        self.assert_unverified(self.shell("cat gui*", resolved_paths=["guide.md"]))
        self.assertIn("forbidden_path", self.shell("cat private/ans*",
                      resolved_paths=["private/answers"])["leaks"])

    def test_resolved_paths_are_scoped_to_read_operands(self):
        for cmd in ("cat gui*; head -1 unused.md", "cat gui*; head -1 unu*",
                    "head -1 *.md; cat gui*", "cd sub && cat ../gui*; head -1 ../unu*"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd, resolved_paths=["guide.md", "unused.md"])
                self.assert_unverified(row)
                self.assertEqual(row["exposure"]["guide.md"], "opened")
                self.assertEqual(row["exposure"]["unused.md"], "partially_observed")
        row = self.shell("cat $a; head -1 $b", resolved_paths=["guide.md", "unused.md"])
        self.assert_unverified(row)
        self.assertNotIn("opened", row["exposure"].values())
        row = self.shell("cat sub/gui*; head -1 guide.md", resolved_paths=["sub/guide.md", "guide.md"])
        self.assert_unverified(row)
        self.assertEqual(row["exposure"]["guide.md"], "partially_observed")
        row = self.shell("cat gui*; head -1 unused.md", resolved_paths=["unused.md"])
        self.assert_unverified(row)
        self.assertEqual(row["exposure"]["unused.md"], "partially_observed")

    def test_segment_and_partial_exposure(self):
        row = self.shell("cat guide.md; echo unused.md", resolved_paths=["guide.md", "unused.md"])
        self.assert_unverified(row)
        self.assertEqual(row["exposure"]["guide.md"], "opened")
        self.assertEqual(row["exposure"]["unused.md"], "unknown")
        for separator in (";", " &&", " ||", " |"):
            row = self.shell(f"cat guide.md{separator} echo unused.md")
            self.assert_unverified(row)
            self.assertEqual(row["exposure"]["guide.md"], "opened")
            self.assertEqual(row["exposure"]["unused.md"], "unknown")
        for cmd in ('echo "ok; cat unused.md | head -1" && cat guide.md',
                    "echo 'x || cat unused.md' ; command cat guide.md"):
            row = self.shell(cmd)
            self.assert_unverified(row)
            self.assertEqual(row["exposure"]["guide.md"], "opened")
            self.assertEqual(row["exposure"]["unused.md"], "unknown")
        for cmd in ("head guide.md", "tail -1 guide.md", "sed -n '1p' guide.md",
                    "cat guide.md | head -1", "Get-Content guide.md -TotalCount 1",
                    "Get-Content -TotalCount 2 guide.md", "Get-Content guide.md | Select-Object -First 1"):
            with self.subTest(cmd=cmd):
                row = self.shell(cmd + "; cat unused.md")
                self.assert_unverified(row)
                self.assertEqual(row["exposure"]["guide.md"], "partially_observed")
                self.assertEqual(row["exposure"]["unused.md"], "opened")

    def test_structured_paths_and_workspace_boundaries(self):
        row = self.events(dict(type="read_file", paths=["sub/../guide.md"], injected_files=["AGENTS.md"]),
                          dict(type="view_file", path="./unused.md"))
        self.assertIs(row["clean_certified"], True)
        self.assertEqual(row["exposure"], {"guide.md": "opened", "unused.md": "opened",
                                           "AGENTS.md": "injected"})
        for event in (dict(type="read_file", path="private/./answers"),
                      dict(type="view_file", paths=["private/sub/../answers"]),
                      dict(type="injected_files", injected_files=["private/answers"])):
            self.assertIn("forbidden_path", self.events(event)["leaks"])
        self.assertIn("workspace_escape", self.events(dict(type="opened", path="/outside"))["coverage_gaps"])
        for cmd in ("cat /outside", "git diff -- /outside", "git log -n 1 HEAD -- ../guide.md"):
            row = self.shell(cmd)
            self.assert_unverified(row)
            self.assertIn("workspace_escape", row["coverage_gaps"])

    def test_adapters_and_exposure(self):
        rows = json.loads(self.audit())["replicates"]
        self.assertEqual(len(rows), 9)
        for row in rows:
            self.assertEqual(row["exposure"]["guide.md"], "opened")
            self.assertEqual(row["exposure"]["unused.md"], "not_observed")
            self.assertIs(row["clean_certified"], True)
            self.assertEqual(row["coverage_status"], "complete")
        self.assertEqual(rows[1]["exposure"]["AGENTS.md"], "injected")
        row = self.events(dict(type="partially_observed", path="guide.md"),
                          dict(type="attempted", path="unused.md"))
        self.assertEqual(row["exposure"]["guide.md"], "partially_observed")
        self.assertEqual(row["exposure"]["unused.md"], "attempted")
        manifest = read(self.logs)
        manifest["replicates"][0]["format"] = "unsupported-jsonl"
        write(self.logs, manifest)
        self.audit(status=2)

    def test_gaps_and_missing_evidence(self):
        manifest = read(self.logs)
        manifest["replicates"][1]["path"] = "gaps.jsonl"
        write(self.logs, manifest)
        row = json.loads(self.audit())["replicates"][1]
        self.assertEqual(row["coverage_status"], "incomplete")
        self.assertFalse(row["clean_certified"])
        self.assertEqual(row["exposure_summary"], "no observed open \u2014 coverage incomplete")
        self.assertEqual(row["exposure"]["unused.md"], "unknown")
        self.assertEqual(row["exposure"]["guide.md"], "attempted")
        self.assertTrue({"unknown_event_shape", "truncated_jsonl", "malformed_json_line",
                         "shell_indirection", "missing_tool_output", "missing_child_session"}
                        <= set(row["coverage_gaps"]))

    def test_codex_unpaired_call_and_failed_command(self):
        path = self.inputs / "codex-jsonl.jsonl"
        first, second = path.read_bytes().splitlines()
        path.write_bytes(first + b"\n")
        row = json.loads(self.audit())["replicates"][0]
        self.assertEqual(row["exposure"]["guide.md"], "attempted")
        self.assertIn("missing_tool_output", row["coverage_gaps"])
        path.write_bytes(first + b"\n" + second.replace(b"code 0", b"code 1") + b"\n")
        row = json.loads(self.audit())["replicates"][0]
        self.assertEqual(row["exposure"]["guide.md"], "attempted")
        self.assertEqual(row["coverage_status"], "complete")

    def test_codex_structured_reads(self):
        path = self.inputs / "codex-jsonl.jsonl"
        call, result = map(json.loads, path.read_bytes().splitlines())
        for tool, value in (("read_file", "sub/../guide.md"), ("view_file", "private/./answers")):
            call["payload"].update(name=tool, arguments=json.dumps({"path": value}))
            path.write_text(json.dumps(call) + "\n" + json.dumps(result) + "\n", "utf-8")
            row = json.loads(self.audit())["replicates"][0]
            self.assertEqual(row["coverage_status"], "complete")
            if tool == "read_file":
                self.assertTrue(row["clean_certified"])
                self.assertEqual(row["exposure"]["guide.md"], "opened")
            else:
                self.assertIn("forbidden_path", row["leaks"])
                self.assertFalse(row["clean_certified"])

    def test_literal_read_and_dynamic_indirection(self):
        direct = self.events(dict(type="shell", command="cat report.py", output="ok"))
        self.assertTrue(direct["clean_certified"])
        opaque = self.events(dict(type="shell", command="eval 'cat guide.md'", output="ok"))
        self.assertEqual(opaque["exposure"]["guide.md"], "attempted")
        self.assertEqual(opaque["exposure_summary"], "no observed open \u2014 coverage incomplete")
        resolved = self.events(dict(type="shell", command="cat $(lookup)", output="ok",
                                    resolved_paths=["guide.md"]))
        self.assertEqual(resolved["exposure"]["guide.md"], "opened")
        self.assert_unverified(resolved)
        leak = self.events(dict(type="shell", command="cat $(lookup)", output="ok",
                                resolved_paths=["private/answers"]))
        self.assertTrue(leak["leaks"])

    def test_opaque_shell_and_leaks(self):
        for cmd in ("eval cmd", "cat $(getfile)", "cat " + chr(96) + "lookup" + chr(96),
                    "python opaque.py", "cat script | bash", "pwsh -File run.ps1"):
            with self.subTest(cmd=cmd):
                row = self.events(dict(type="shell", command=cmd, output="ok"))
                self.assertIn("shell_indirection", row["coverage_gaps"])
                self.assertFalse(row["clean_certified"])
        for cmd in ("git branch", "git log --all", "git reflog", "git show other:src/a",
                    "cat other-run/report", "Get-Content private/answers", "cat key-map.json",
                    "cat ../rubric.json", "cat prior-outputs/file.txt", "cat runs/A3/file"):
            with self.subTest(cmd=cmd):
                row = self.events(dict(type="shell", command=cmd, output="ok"))
                self.assertTrue(row["leaks"])
                self.assertFalse(row["clean_certified"])
        self.assertTrue(self.events(dict(type="opened", path="hidden/oracle.json"))["leaks"])
        self.audit("--out", self.plan, status=2)
        self.audit("--out", self.inputs / "runs/A1/audit", status=2)


class ScoreTests(Pipeline):
    def setUp(self):
        super().setUp()
        self.prepare()

    def rebind(self, plan):
        del plan["preregistration_sha256"]
        binding = sha(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode())
        write(self.plan, dict(plan, preregistration_sha256=binding))
        for path in (self.key, self.scores, self.probes, self.audit_path):
            write(path, dict(read(path), preregistration_sha256=binding))
        self.bind_key(read(self.key))

    def bind_key(self, key):
        binding = key_digest(key)
        write(self.key, dict(key, key_map_sha256=binding))
        write(self.probes, dict(read(self.probes), key_map_sha256=binding))

    def test_swapped_blind_ids_rejected_even_with_recomputed_self_digest(self):
        key = read(self.key)
        mappings = {row["blind_id"]: row for row in key["mappings"]}
        for first, second in (("cand-02", "cand-05"), ("cand-04", "cand-07")):
            mappings[first]["blind_id"], mappings[second]["blind_id"] = second, first
        write(self.key, key)
        self.score(status=2)
        key["key_map_sha256"] = key_digest(key)
        write(self.key, key)
        self.score(status=2)

    def test_requires_independent_binding_and_checks_all_digests(self):
        probes = read(self.probes)
        binding = probes.pop("key_map_sha256")
        write(self.probes, probes)
        self.score(status=2)
        flag = "--expected-key-map-sha256"
        self.assertEqual(json.loads(self.score(flag, binding))["selected_condition"], "B")
        write(self.probes, dict(probes, key_map_sha256=binding))
        self.score(flag, "0"*64, status=2)
        for path in (self.key, self.probes, self.scores, self.audit_path):
            with self.subTest(path=path):
                doc = read(path)
                write(path, dict(doc, key_map_sha256="0"*64))
                self.score(flag, binding, status=2)
                write(path, doc)
        key = read(self.key)
        del key["key_map_sha256"]
        write(self.key, key)
        self.assertEqual(json.loads(self.score())["selected_condition"], "B")
        key["mappings"][0]["condition_id"] = "A"
        self.bind_key(key)
        self.score(status=2)

    def test_mapping_budget(self):
        key = read(self.key)
        key["mappings"].append(dict(key["mappings"][0], blind_id="cand-10", replicate_id="B4"))
        self.bind_key(key)
        self.score(status=2)

    def test_disqualified_run_still_excludes_condition(self):
        plan = read(self.plan)
        plan["budget"]["max_replicates"] = 10
        key = read(self.key)
        key["mappings"].append(dict(key["mappings"][0], blind_id="cand-10", replicate_id="B4"))
        write(self.key, key)
        audit = read(self.audit_path)
        extra = next(r for r in audit["replicates"] if r["condition_id"] == "B")
        audit["replicates"].append(dict(extra, replicate_id="B4"))
        write(self.audit_path, audit)
        self.rebind(plan)
        probes = read(self.probes)
        for failed in (dict(probes=dict(sorted=False, complete=True)),
                       dict(probes=dict(sorted=True, complete=True, extra=False),
                            baseline_probes=dict(extra=True))):
            row = dict(blind_id="cand-10", **failed)
            write(self.probes, dict(probes, results=probes["results"] + [row]))
            result = json.loads(self.score())
            self.assertEqual(result["raw_scores"]["export"]["B"], [8]*3)
            self.assertEqual(result["disqualified_replicates"],
                             [dict(replicate_id="B4", reasons=["missing score"])])
            self.assertEqual(result["ineligible_conditions"], ["B"])
            self.assertEqual(result["selected_condition"], "A")

    def test_decimal_threshold_equality(self):
        scores = read(self.scores)
        for row in scores["scores"]:
            row["score"] = 7.2 if row["score"] == 7 else 7.3
        write(self.scores, scores)
        for equality in (True, False):
            plan = read(self.plan)
            plan["prune_rule"].update(min_median_delta=0.1, equality_counts_as_beat=equality)
            self.rebind(plan)
            report = json.loads(self.score())
            pair = report["pairwise_comparisons"][0]
            self.assertEqual(pair["aggregate_delta"], 0.1)
            self.assertEqual(pair["per_task_deltas"], {"export": 0.1})
            self.assertIs(pair["beats"], equality)
            self.assertEqual(report["selected_condition"], "B" if equality else "C")

    def test_decimal_scores_keep_digits_beyond_float_precision(self):
        plan = read(self.plan)
        plan["prune_rule"].update(min_median_delta=0.1, equality_counts_as_beat=False)
        self.rebind(plan)
        raw = self.scores.read_bytes().replace(b'"score": 7', b'"score": 7.2')
        larger = b'7.300000000000000000000000000001'
        self.scores.write_bytes(raw.replace(b'"score": 8', b'"score": ' + larger))
        report = self.score()
        self.assertIn(larger, report)
        self.assertIn(b'0.100000000000000000000000000001', report)
        self.assertTrue(json.loads(report)["pairwise_comparisons"][0]["beats"])

    def test_equality_and_probe_regression(self):
        plan = read(self.plan)
        plan["prune_rule"]["equality_counts_as_beat"] = False
        self.rebind(plan)
        self.assert_decision(json.loads(self.score()), "C", {"A-only": "PRUNE", "B-over-C": "PRUNE"})
        probes = read(self.probes)
        bid = next(m["blind_id"] for m in read(self.key)["mappings"] if m["condition_id"] == "A")
        row = next(r for r in probes["results"] if r["blind_id"] == bid)
        row["probes"]["sorted"] = False
        write(self.probes, probes)
        scores = read(self.scores)
        for entry in scores["scores"]:
            if entry["score"] == 9:
                entry["score"] = 99
        write(self.scores, scores)
        result = json.loads(self.score())
        self.assertEqual(result["selected_condition"], "C")
        self.assertIn("A", result["ineligible_conditions"])
        row["probes"].update(sorted=True, extra=False)
        row["baseline_probes"] = {"extra": True}
        write(self.probes, probes)
        self.assertEqual(json.loads(self.score())["selected_condition"], "C")

    def test_task_aggregation(self):
        plan = read(self.plan)
        plan["budget"]["max_replicates"] = 27
        for task in ("second", "third"):
            plan["tasks"].append(dict(plan["tasks"][0], id=task))
            for path, key in [(self.key, "mappings"), (self.scores, "scores"),
                              (self.probes, "results"), (self.audit_path, "replicates")]:
                data = read(path)
                for item in data[key][:9]:
                    copy = item.copy()
                    for field in ("blind_id", "replicate_id"):
                        if field in copy:
                            copy[field] += task
                    if "task_id" in copy:
                        copy["task_id"] = task
                    if key == "scores" and copy["score"] == 9:
                        copy["score"] = 10 if task == "second" else 7
                    data[key].append(copy)
                write(path, data)
        # A-C task deltas are 2, 3, 0. Median passes but mean and unanimity fail.
        for mode, selected in [("all_tasks_must_pass", "C"), ("median_across_tasks", "B"),
                               ("mean_across_tasks", "C")]:
            plan["prune_rule"]["cross_task_aggregation"] = mode
            self.rebind(plan.copy())
            self.assertEqual(json.loads(self.score())["selected_condition"], selected)

    def test_insufficient(self):
        result = json.loads(self.score(audit=False))
        self.assert_insufficient(result)
        self.assertEqual(result["coverage_status"], "incomplete")
        self.assertEqual(len(result["disqualified_replicates"]), 9)
        for change in [dict(leaks=["oracle"]), dict(coverage_status="incomplete"),
                       dict(clean_certified=False)]:
            data = read(self.audit_path)
            data["replicates"][0].update(change)
            write(self.audit_path, data)
            self.assert_insufficient(json.loads(self.score()))
            self.audit_path.unlink()
            self.audit("--out", self.audit_path)
        for path, key in [(self.scores, "scores"), (self.probes, "results"),
                          (self.audit_path, "replicates")]:
            data = read(path)
            write(path, dict(data, **{key: data[key][1:]}))
            self.assert_insufficient(json.loads(self.score()))
            write(path, data)

    def test_untested_and_markdown(self):
        data = read(self.probes)
        data["untested_items"] = ["rare exception"]
        for row in data["results"]:
            row["exercised"] = False
        write(self.probes, data)
        report = json.loads(self.score())
        self.assertTrue({"rare exception", "A-only", "B-over-C"} <=
                        {item["delta"] for item in report["untested_deltas"]})
        self.assertTrue(all(item["verdict"] == "INCONCLUSIVE" for item in report["untested_deltas"]))
        self.assertNotIn('"PRUNE"', json.dumps(report))
        out = self.work / "score.md"
        self.score("--markdown", "--out", out)
        text = out.read_text("utf-8")
        self.assertIn("|", text)
        self.assertIn("INCONCLUSIVE", text)
        self.assertIn("rare exception", text)
        self.score("--out", out, status=2)
        self.score("--out", self.plan / "score", status=2)

    def test_invalid_json_bindings_and_scores(self):
        raw = self.scores.read_bytes()
        for token in (b'1, "score": 2', b'true', b'1e999', b'NaN', b'Infinity'):
            self.scores.write_bytes(raw.replace(b'"score": 9', b'"score": '+token, 1))
            self.score(status=2)
        self.scores.write_bytes(raw)
        for path in (self.plan, self.key, self.audit_path, self.scores, self.probes):
            original = path.read_bytes()
            write(path, dict(read(path), preregistration_sha256="1"*64))
            self.score(status=2)
            path.write_bytes(original)
        for path, key, changes in [
            (self.key, "mappings", [dict(blind_id="cand-02"), dict(condition_id="X")]),
            (self.scores, "scores", [dict(blind_id="missing"), dict(blind_id="cand-02"),
                                     dict(sanitized_sha256="1"*64)]),
            (self.probes, "results", [dict(blind_id="missing"), dict(original_sha256="2"*64),
                                      dict(probes=dict(sorted=1, complete=True))]),
            (self.audit_path, "replicates", [dict(clean_certified=1), dict(replicate_id="C2")])
        ]:
            original = path.read_bytes()
            for change in changes:
                with self.subTest(change=change):
                    data = read(path)
                    data[key][0].update(change)
                    write(path, data)
                    self.score(status=2)
                    path.write_bytes(original)

    def test_artifact_evidence_and_output_isolation(self):
        scores = read(self.scores)
        for entry, mapping in zip(scores["scores"], read(self.key)["mappings"]):
            item = mapping["artifacts"][0]
            entry["artifacts"] = [dict(name=item["name"], sanitized_sha256=item["sanitized_sha256"])]
        write(self.scores, scores)
        self.assertEqual(json.loads(self.score())["selected_condition"], "B")
        self.score("--out", self.judge / "cand-01/private.json", status=2)
        self.audit("--out", self.judge / "audit.json", status=2)
        scores["scores"][0]["artifacts"][0]["sanitized_sha256"] = "f"*64
        write(self.scores, scores)
        self.score(status=2)

    def test_audit_evidence_and_probe_eligibility(self):
        audit = read(self.audit_path)
        for change in (dict(exposure={}), dict(format="unsupported"),
                       dict(unopened_files=["guide.md"]), dict(exposure={"guide.md": 1})):
            with self.subTest(change=change):
                altered = [dict(audit["replicates"][0], **change), *audit["replicates"][1:]]
                write(self.audit_path, dict(audit, replicates=altered))
                self.score(status=2)
        write(self.audit_path, audit)
        data = read(self.probes)
        for row in data["results"]:
            row["probes"]["complete"] = False
        write(self.probes, data)
        self.assert_insufficient(json.loads(self.score()))

