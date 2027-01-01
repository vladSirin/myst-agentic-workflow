import codecs
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


REPO = next(p for p in Path(__file__).resolve().parents if (p / "upstream-policy.json").exists())
SKILL = REPO / "plugins/myst-dev-kit/skills/prune-prose"
SCRIPT = SKILL / "scripts/scan_prose.py"
T1 = "tier1_instruction"
T2 = "tier2_working_doc"


class ScannerTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.root = shutil.copytree(REPO / "fixtures/prune-prose", self.work / "test project",
                                    ignore=shutil.ignore_patterns("tests"))
        (self.root / "docs/crlf_note.md").write_bytes(b"One\r\nTwo\r\n")

    def cli(self, *args, status=0, stdin=None, script=SCRIPT, no_git=False):
        env = os.environ.copy()
        if no_git:
            env["PATH"] = ""
        proc = subprocess.run(
            [sys.executable, "-I", script, "--root", self.root, *args],
            cwd=self.work, input=stdin, capture_output=True, text=True,
            env=env, timeout=20,
        )
        self.assertEqual(proc.returncode, status, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stderr if status else proc.stdout

    def scan(self, *args, **kwargs):
        report = json.loads(self.cli(*args, **kwargs))
        self.assertEqual(set(report), set(
            "schema_version mode root preflight_action counts totals warnings files".split()))
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["root"], str(self.root))
        self.assertEqual(set(report["counts"]), set(
            "tier1_instruction tier2_working_doc eligible_count skipped_human_or_protected "
            "skipped_code skipped_symlink_or_junction deleted".split()))
        self.assertEqual(set(report["totals"]), set(
            "bytes tier1_bytes tier2_bytes base_bytes delta_bytes tier1_delta_bytes tier2_delta_bytes".split()))
        rows = report["files"]
        files = {row["path"]: row for row in rows}
        self.assertEqual(list(files), sorted(row["path"] for row in rows))
        for row in rows:
            self.assertEqual(set(row), set(
                "path classification ownership exposure modification_eligibility bytes "
                "base_bytes delta_bytes lines sha256 encoding".split()))
        return report, files


class ReviewProsePreflightTests(ScannerTestCase):
    def scan_cl(self, *paths, script=SCRIPT):
        return self.scan("--p4-files", "-", stdin="\n".join(paths), script=script)

    def test_code_only_cl(self):
        report, _ = self.scan_cl("src/app.py")
        self.assertEqual(report["counts"]["skipped_code"], 1)
        self.assertEqual(report["counts"]["eligible_count"], 0)
        self.assertEqual(report["preflight_action"], "skip")

    def test_protected_only_cl(self):
        report, _ = self.scan_cl("LICENSE", "CHANGELOG.md", "_Raw/note.txt")
        self.assertEqual(report["counts"]["skipped_human_or_protected"], 3)
        self.assertEqual(report["counts"]["eligible_count"], 0)
        self.assertEqual(report["preflight_action"], "skip")

    def test_long_design_rationale_stays_tier_two(self):
        path = "docs/design_sample.md"
        (self.root / path).write_text(
            "# Design rationale\n\n" +
            "We favored offline access over immediate updates because field teams lose connectivity.\n\n" * 200)
        report, files = self.scan_cl(path)
        self.assertEqual(report["preflight_action"], "check")
        self.assertEqual(files[path]["classification"], T2)
        self.assertEqual(report["counts"][T1], 0)

    def review_cli(self, script, *args):
        path = SKILL.parent / "review-and-submit/scripts" / script
        proc = subprocess.run([sys.executable, "-I", path, *args], cwd=self.work,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        return proc.stdout

    def test_prose_warning_publication(self):
        axes = {"Standards": "WARNING", "Spec": "GREEN"}
        state = dict(round=1, axes=axes, preflight_clean=True, warnings_dispositioned=True,
                     explicit_publish_approval=True, approval_invalidated=False)

        def decision(**changes):
            path = self.work / "state.json"
            path.write_text(json.dumps({**state, **changes}))
            return json.loads(self.review_cli("review_decision.py", "--input", path))["action"]

        self.assertEqual(decision(preflight_clean=False), "stop_for_approval")
        self.assertEqual(decision(warnings_dispositioned=False), "stop_for_approval")
        self.assertEqual(decision(approval_invalidated=True), "stop_for_approval")
        self.assertEqual(decision(explicit_publish_approval=False), "stop_for_approval")

        ledger = self.work / "ledger.json"
        body = self.work / "description.md"
        for disposition in ("ACCEPTED", "DEFERRED"):
            with self.subTest(disposition=disposition):
                finding = {"id": "PROSE-1", "severity": "WARNING", "disposition": disposition}
                ledger.write_text(json.dumps({"axes": axes, "remaining_findings": [finding]}))
                body.write_text(
                    "## Summary\nReview prose for #152.\n"
                    "## Evidence\nStandards: WARNING\nSpec: GREEN\n"
                    f"PROSE-1 {disposition} - duplicate guidance in AGENTS.md\n"
                    "## Merge Danger\nDoor: revertible\nBlast Radius: reviewers\n")
                self.review_cli("check_description.py", "--vcs", "git", "--body", body,
                                "--ledger", ledger)
                self.assertEqual(decision(), "publish")

    def test_copied_preflight_from_unrelated_directory(self):
        install = self.work / "install"
        self.assertFalse(install.is_relative_to(REPO))
        for name in ("agentic-workflow", "prune-prose", "review-and-submit"):
            shutil.copytree(SKILL.parent / name, install / name)
        review = install / "review-and-submit"
        skill = (review / "SKILL.md").read_text(encoding="utf-8")
        for target in ("../agentic-workflow/LOCAL-INTEGRATION.md", "../prune-prose/SKILL.md",
                       "../prune-prose/scripts/scan_prose.py"):
            self.assertIn(f"]({target})", skill)
            path = (review / target).resolve()
            self.assertTrue(path.is_relative_to(install) and path.is_file(), path)
        report, _ = self.scan_cl("AGENTS.md", script=install / "prune-prose/scripts/scan_prose.py")
        self.assertEqual(report["preflight_action"], "check")
        self.assertEqual(report["counts"][T1], 1)


class ScannerTests(ScannerTestCase):
    def test_bom_text_and_binary(self):
        for bom, encoding in ((codecs.BOM_UTF16_LE, "utf-16-le"),
                              (codecs.BOM_UTF16_BE, "utf-16-be"),
                              (codecs.BOM_UTF32_LE, "utf-32-le"),
                              (codecs.BOM_UTF32_BE, "utf-32-be"),
                              (codecs.BOM_UTF8, "utf-8")):
            with self.subTest(encoding=encoding):
                raw = bom + "One\r\nTwo\n".encode(encoding)
                (self.root / "AGENTS.md").write_bytes(raw)
                report, files = self.scan("--paths", "AGENTS.md")
                row = files["AGENTS.md"]
                self.assertEqual(report["preflight_action"], "check")
                self.assertEqual((row["classification"], row["encoding"]), (T1, encoding))
                self.assertEqual((row["bytes"], row["lines"]), (len(raw), 2))
                self.assertEqual(row["sha256"], hashlib.sha256(raw).hexdigest())
                header = "---\ndisable-model-invocation: true\n---\n"
                (self.root / "SKILL.md").write_bytes(bom + header.encode(encoding))
                self.assertEqual(self.scan("--paths", "SKILL.md")[1]["SKILL.md"]["exposure"],
                                 "explicit-only")
        (self.root / "AGENTS.md").write_bytes(b"data\x00more")
        report, files = self.scan("--paths", "AGENTS.md")
        self.assertEqual(report["preflight_action"], "skip")
        self.assertEqual(files["AGENTS.md"]["classification"], "skipped_human_or_protected")
        self.assertEqual(files["AGENTS.md"]["encoding"], "binary")

    def test_p4_depot_mapping(self):
        opened = "//depot/Main/AGENTS.md#5 - edit change 12 (text)"
        args = ("--p4-files", "-")
        error = self.cli(*args, stdin=opened, status=2)
        self.assertIn("--p4-depot-prefix", error)
        self.assertIn("workspace-relative", error)
        for line in (opened, "//depot/Main/AGENTS.md#5 - edit default change (text)",
                     "... //depot/Main/AGENTS.md#5 edit"):
            report, files = self.scan(*args, "--p4-depot-prefix", "//depot/Main", stdin=line)
            self.assertEqual(report["preflight_action"], "check")
            self.assertEqual(files["AGENTS.md"]["classification"], T1)
            self.assertEqual(files["AGENTS.md"]["bytes"], (self.root / "AGENTS.md").stat().st_size)
        args += ("--p4-depot-prefix", "//depot/Main/")
        self.cli(*args, stdin=opened.replace("AGENTS", "missing"), status=2)
        self.cli(*args, stdin=opened.replace("Main", "Mainline"), status=2)
        for action in ("delete", "move/delete", "purge"):
            line = f"//depot/Main/old.md#2 - {action} change 12 (text)"
            _, files = self.scan(*args, stdin=line)
            self.assertEqual((files["old.md"]["encoding"], files["old.md"]["bytes"]),
                             ("deleted", 0))

    def test_p4_deleted_file_replaced_by_directory(self):
        base = self.work / "base"
        base.mkdir()
        (base / "docs").write_bytes(b"old")
        report, files = self.scan("--p4-files", "-", "--p4-depot-prefix", "//depot/Main",
                                  "--base-dir", base, stdin="... //depot/Main/docs#3 delete")
        self.assertEqual([row["path"] for row in report["files"]], ["docs"])
        row = files["docs"]
        self.assertEqual((row["bytes"], row["encoding"], row["sha256"]), (0, "deleted", None))
        self.assertEqual((row["base_bytes"], row["delta_bytes"]), (3, -3))

    def test_mixed_committed_and_working_tree_review(self):
        self.git("init")
        self.git("add", ".")
        self.git("commit", "-m", "baseline")
        (self.root / "AGENTS.md").write_bytes(b"Updated instructions\n")
        self.git("commit", "-am", "instructions")
        (self.root / "src/app.py").write_bytes(b"pass\n")
        (self.root / "docs/new_note.md").write_bytes(b"New note\n")
        report, files = self.scan("--git-diff", "HEAD~1")
        self.assertEqual(set(files), {"AGENTS.md", "src/app.py", "docs/new_note.md"})
        self.assertEqual(report["preflight_action"], "check")
        self.assertNotIn("AGENTS.md", self.scan("--git-diff")[1])

    def test_clean_committed_review(self):
        self.git("init")
        self.git("add", ".")
        self.git("commit", "-m", "baseline")
        self.git("checkout", "-b", "review-topic")
        (self.root / "AGENTS.md").write_bytes(b"Updated instructions\n")
        self.git("commit", "-am", "instructions")
        self.assertEqual(self.scan("--git-diff")[0]["preflight_action"], "skip")
        report, files = self.scan("--git-diff", "HEAD~1...HEAD")
        self.assertEqual(list(files), ["AGENTS.md"])
        self.assertEqual(report["preflight_action"], "check")

    def test_large_binary_disk_and_index(self):
        path = self.root / "map.uasset"
        old = bytes(range(256)) * 2048
        path.write_bytes(old)
        self.git("init")
        self.git("add", ".")
        self.git("commit", "-m", "baseline")
        new = codecs.BOM_UTF16_LE + old + b"end"
        path.write_bytes(new)
        self.git("add", path.name)
        for args in (("--git-diff",), ("--git-diff", "--staged")):
            report, files = self.scan(*args)
            row = files[path.name]
            self.assertEqual(report["preflight_action"], "skip")
            self.assertEqual(row["encoding"], "binary")
            self.assertEqual((row["bytes"], row["base_bytes"], row["delta_bytes"]),
                             (len(new), len(old), len(new) - len(old)))
            self.assertEqual(row["sha256"], hashlib.sha256(new).hexdigest())
            self.assertEqual(row["lines"], len(new.splitlines()))

    def test_inventory(self):
        report, files = self.scan("--json")
        self.assertEqual(report["mode"], "paths")
        self.assertEqual(report["preflight_action"], "check")
        self.assertEqual(report["counts"], {
            T1: 3, T2: 4, "eligible_count": 7, "skipped_code": 1,
            "skipped_human_or_protected": 4, "deleted": 0, "skipped_symlink_or_junction": 0})
        self.assertIsNone(report["totals"]["delta_bytes"])
        for path, tier, owner, exposure, eligibility in [
            ("AGENTS.md", T1, "governing", "injected", "eligible"),
            ("docs/agents/workflow.md", T1, "governing", "conditional", "eligible"),
            ("docs/design_sample.md", T2, "governing", "conditional", "eligible"),
            ("reference/sample-guide.md", T2, "template", "conditional", "eligible"),
            ("skills/demo-skill/SKILL.md", T1, "product", "discoverable", "owner-decision"),
            ("skills/demo-skill/references/upstream/UPSTREAM.md",
             "skipped_human_or_protected", "imported", "unknown", "protected"),
        ]:
            self.assertEqual([files[path][k] for k in (
                "classification", "ownership", "exposure", "modification_eligibility")],
                [tier, owner, exposure, eligibility])
        row = files["docs/crlf_note.md"]
        self.assertEqual((row["bytes"], row["lines"]), (10, 2))
        self.assertEqual(row["sha256"], hashlib.sha256(b"One\r\nTwo\r\n").hexdigest())
        self.assertIsNone(row["base_bytes"])

    def test_rules_overrides_and_encoding(self):
        rules = ("sub/AGENTS.md", "CLAUDE.md", ".cursorrules", ".cursor/rules/x.json",
                 ".github/copilot-instructions.md", "CONTEXT-local.md", "GLOSSARY.md",
                 "docs/agents/config.yaml", "custom.ps1")
        skipped = ("photo.jpg", "COPYING.txt", "LICENSE.txt", "ignore.md")
        for name in rules + skipped + ("notes.xyz", "docs/adr-1.md"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text("test")
        (self.root / "SKILL.md").write_text("---\ndisable-model-invocation: true\n---\n")
        (self.root / "latin.txt").write_bytes(b"caf\xe9")
        (self.root / "blob").write_bytes(b"\x00\x01\x02")
        report, files = self.scan("--skip-glob", "ignore.*", "--product-glob", "*.xyz",
                                  "--tier1-glob", "*.ps1")
        for name in rules:
            self.assertEqual(files[name]["classification"], T1, name)
        self.assertEqual(files["SKILL.md"]["exposure"], "explicit-only")
        self.assertEqual(files["notes.xyz"]["ownership"], "product")
        self.assertEqual(files["notes.xyz"]["classification"], T2)
        self.assertEqual(files["docs/adr-1.md"]["ownership"], "historical")
        for path in skipped + ("blob",):
            self.assertEqual(files[path]["classification"], "skipped_human_or_protected")
        self.assertEqual(files["blob"]["encoding"], "binary")
        self.assertEqual(files["latin.txt"]["encoding"], "non-utf8")
        self.assertTrue(any("latin.txt" in w for w in report["warnings"]))

    def test_code_only_and_markdown(self):
        report, files = self.scan("--paths", "src")
        self.assertEqual(files["src/app.py"]["classification"], "skipped_code")
        self.assertEqual(report["counts"]["eligible_count"], 0)
        self.assertEqual(report["preflight_action"], "skip")
        out = self.work / "summary.md"
        self.cli("--paths", r"DOCS\spaced file name.md", "--markdown", "--out", out)
        self.assertIn("| docs/spaced file name.md |", out.read_text(encoding="utf-8"))

    def test_directory_collisions_and_frontmatter_boundary(self):
        (self.root / "SKILL.md").write_text("---\nname: sample\n---\ndisable-model-invocation: true\n")
        report, files = self.scan("--paths", "SKILL.md")
        self.assertEqual(files["SKILL.md"]["exposure"], "discoverable")
        self.assertEqual(report["counts"][T1], 1)
        (self.root / "Pair.md").write_text("one")
        if not (self.root / "pair.md").exists():
            (self.root / "pair.md").write_text("two")
            self.assertIn("collision", self.cli(status=2))
        self.assertIn("collision", self.cli("--paths", "Pair.md", "pair.md", status=2))

    def test_p4_deleted_and_directory_headers(self):
        base = self.work / "base"
        base.mkdir()
        (base / "old.md").write_bytes(b"Gone\r\n")
        listing = "Change 123 by someone\n\nAffected files ...\n\n... //depot/old.md#3 delete\n"
        report, files = self.scan("--p4-files", "-", "--p4-depot-prefix", "//depot",
                                  "--base-dir", base, stdin=listing, no_git=True)
        self.assertEqual(list(files), ["old.md"])
        self.assertEqual(files["old.md"]["delta_bytes"], -6)
        self.assertEqual(report["totals"]["base_bytes"], 6)
        self.assertEqual(report["totals"]["delta_bytes"], -6)

    def test_git_code_only(self):
        self.git("init")
        self.git("add", ".")
        self.git("commit", "-m", "baseline")
        (self.root / "src/app.py").write_bytes(b"pass\n")
        report, files = self.scan("--git-diff")
        self.assertEqual(list(files), ["src/app.py"])
        self.assertEqual(report["preflight_action"], "skip")
        self.assertEqual(report["counts"]["eligible_count"], 0)

    def test_windows_separators_and_relative_paths(self):
        _, files = self.scan("--paths", r"docs\..\AGENTS.md")
        self.assertEqual(list(files), ["AGENTS.md"])
        self.cli("--paths", r"docs\..\..\escape.md", status=2)
        self.cli("--paths", self.work / "outside.md", status=2)

    def test_invalid_arguments(self):
        for args in (("--root", self.work / "absent"), ("--out", self.root),
                     ("--out", self.root / "docs/report.json"), ("--paths", "../outside"),
                     ("--git-diff", "--p4-files", "-"), ("--p4-files", "missing"),
                     ("--json", "--markdown"), ("--paths", "AGENTS.md", "agents.md")):
            with self.subTest(args=args):
                self.cli(*args, status=2)
        self.cli("--git-diff", status=1)

    def test_links(self):
        link = self.root / "escape"
        try:
            link.symlink_to(self.work, target_is_directory=True)
        except OSError as exc:
            if sys.platform != "win32":
                self.skipTest(str(exc))
            import _winapi
            _winapi.CreateJunction(str(self.work), str(link))
            self.addCleanup(link.rmdir)
        report, files = self.scan()
        self.assertEqual(files["escape"]["classification"], "skipped_symlink_or_junction")
        self.assertTrue(report["warnings"])
        self.cli("--paths", "escape/file.md", status=2)
        self.cli("--out", link / "test project/report.json", status=2)

    def test_skip_non_documents(self):
        for path in ("LICENSE", "CHANGELOG.md", "_Raw/note.txt", "src/app.py"):
            report, _ = self.scan("--paths", path)
            self.assertEqual(report["preflight_action"], "skip")
        report, _ = self.scan("--p4-files", "-", stdin="src/app.py", no_git=True)
        self.assertEqual(report["preflight_action"], "skip")

    def test_skip_nested_caches(self):
        for folder in ("node_modules", ".git", ".venv", "__pycache__"):
            path = self.root / "nested" / folder
            path.mkdir(parents=True)
            (path / "AGENTS.md").write_text("ignored")
        report, files = self.scan()
        self.assertEqual(report["counts"]["eligible_count"], 7)
        self.assertFalse(any(p.startswith("nested/") for p in files))

    def test_copied_install(self):
        copied = shutil.copytree(SKILL, self.work / "installed")
        self.scan(script=copied / "scripts/scan_prose.py", no_git=True)

    def test_p4(self):
        base = self.work / "base"
        base.mkdir()
        (base / "AGENTS.md").write_bytes(b"old\r\n")
        listing = self.work / "files.txt"
        listing.write_text("... //depot/AGENTS.md#3 edit\n"
                           "//depot/docs/spaced file name.md#1 - add change 123 (text)\n"
                           f"{self.root / 'src/app.py'}\ndocs/design_sample.md\n")
        report, files = self.scan("--p4-files", listing, "--base-dir", base, no_git=True)
        self.assertEqual(report["mode"], "p4-files")
        self.assertEqual(len(files), 4)
        self.assertEqual(files["AGENTS.md"]["base_bytes"], 5)
        self.assertEqual(files["AGENTS.md"]["delta_bytes"], files["AGENTS.md"]["bytes"] - 5)
        self.assertEqual(files["docs/spaced file name.md"]["base_bytes"], 0)
        self.assertTrue(report["warnings"])
        self.cli("--p4-files", "-", stdin="//depot/../bad.md#1 edit\n", status=2)

    def git(self, *args):
        subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=Test",
                        "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false", *args],
                       cwd=self.root, check=True, capture_output=True)

    def test_git_and_mode_parity(self):
        self.git("init")
        self.git("add", ".")
        self.git("commit", "-m", "baseline")
        (self.root / "docs/crlf_note.md").write_bytes(b"New\n")
        (self.root / "AGENTS.md").unlink()
        added = "docs/new file.md"
        (self.root / added).write_bytes(b"added\n")
        names = ["docs/crlf_note.md", "AGENTS.md", added]
        report, files = self.scan("--git-diff")
        self.assertEqual(report["mode"], "git-diff")
        self.assertEqual(set(files), set(names))
        self.assertEqual(files[names[0]]["base_bytes"], 10)
        self.assertEqual(files[names[0]]["delta_bytes"], -6)
        self.assertEqual(files[added]["base_bytes"], 0)
        self.assertEqual(files["AGENTS.md"]["encoding"], "deleted")
        self.assertIsNone(files["AGENTS.md"]["sha256"])
        self.assertEqual(report["counts"]["deleted"], 1)
        self.assertEqual(report["totals"]["tier2_delta_bytes"], 0)
        self.assertEqual(report["totals"]["tier1_delta_bytes"], -files["AGENTS.md"]["base_bytes"])
        for other in (self.scan("--paths", *names)[1],
                      self.scan("--p4-files", "-", stdin="\n".join(names), no_git=True)[1]):
            for name in names:
                for key in ("classification", "ownership", "bytes", "sha256"):
                    self.assertEqual(files[name][key], other[name][key])
        self.git("add", "-A")
        (self.root / added).write_bytes(b"unstaged")
        self.assertEqual(self.scan("--git-diff", "--staged")[1], files)
        self.assertEqual(self.scan("--git-diff", "HEAD")[1][added]["bytes"], 8)
        self.git("commit", "-m", "changes")
        self.assertEqual(self.scan("--git-diff", "HEAD~1..HEAD")[1], files)
