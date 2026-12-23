"""Behavioral regression tests for bump.ps1 and retire-legacy.ps1."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PWSH = shutil.which("pwsh") or shutil.which("powershell")


@unittest.skipUnless(PWSH, "PowerShell not available")
class BumpScriptTests(unittest.TestCase):
    def make_repo(self, tmp):
        root = Path(tmp)
        plugin = root / "plugins/myst-dev-kit"
        manifests = (plugin / "plugin.json", plugin / ".codex-plugin/plugin.json")
        for path in manifests:
            path.parent.mkdir(parents=True)
            data = {"name": "myst-dev-kit", "version": "1.0.0"}
            path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        (root / "CHANGELOG.md").write_text("# Changelog\n\n## [1.1.0] - 2026-12-21\n- Test release.\n", encoding="utf-8")
        shutil.copy2(ROOT / "bump.ps1", root / "bump.ps1")
        subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True)
        return root, manifests

    def run_bump(self, root, *args):
        return subprocess.run(
            [PWSH, "-NoProfile", "-File", str(root / "bump.ps1"), *args],
            cwd=root, capture_output=True, text=True, check=False,
        )

    def test_invalid_semver_exits_nonzero_without_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifests = self.make_repo(tmp)
            before = [path.read_bytes() for path in manifests]
            result = self.run_bump(root, "not-a-version")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual([path.read_bytes() for path in manifests], before)

    def test_missing_changelog_section_leaves_manifest_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifests = self.make_repo(tmp)
            before = [path.read_bytes() for path in manifests]
            result = self.run_bump(root, "9.9.9")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual([path.read_bytes() for path in manifests], before)

    def test_bad_second_manifest_leaves_first_unchanged(self):
        for content in (None, '{"name": "1.1.0"}', '{"version": "1.0.0"'):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as tmp:
                root, (first, second) = self.make_repo(tmp)
                before = first.read_bytes()
                if content is None:
                    second.unlink()
                else:
                    second.write_text(content, encoding="utf-8")
                result = self.run_bump(root, "1.1.0")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(first.read_bytes(), before)

    def test_replace_failure_restores_first_manifest_and_cleans_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifests = self.make_repo(tmp)
            first, codex = manifests
            before = [path.read_bytes() for path in manifests]
            os.chmod(codex, 0o444)
            try:
                result = self.run_bump(root, "1.1.0")
            finally:
                os.chmod(codex, 0o666)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual([path.read_bytes() for path in manifests], before)
            self.assertEqual(list(first.parent.rglob("*.bump-*.tmp")), [])

    def test_manual_bump_updates_and_lists_both_manifests(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifests = self.make_repo(tmp)
            result = self.run_bump(root, "1.1.0")
            self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)
            self.assertIn("Manifests updated. To finish:", result.stdout)
            for path in manifests:
                self.assertIn(path.relative_to(root).as_posix(), result.stdout)
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["version"], "1.1.0")

    def test_commit_creates_annotated_tag_and_ignores_unrelated_staged_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifests = self.make_repo(tmp)
            unrelated = root / "unrelated.txt"
            unrelated.write_text("should stay staged\n", encoding="utf-8")
            subprocess.run(["git", "add", "unrelated.txt"], cwd=root, check=True)

            result = self.run_bump(root, "1.1.0", "-Commit")
            self.assertEqual(result.returncode, 0, msg=result.stderr + result.stdout)
            for path in manifests:
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["version"], "1.1.0")

            tag_type = subprocess.run(["git", "cat-file", "-t", "v1.1.0"], cwd=root,
                                      capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(tag_type, "tag", "Expected annotated tag object")

            committed_files = subprocess.run(
                ["git", "show", "--name-only", "--pretty=format:", "HEAD"],
                cwd=root, capture_output=True, text=True, check=True,
            ).stdout.splitlines()
            self.assertNotIn("unrelated.txt", committed_files)
            for path in manifests:
                self.assertIn(path.relative_to(root).as_posix(), committed_files)

    def test_commit_rejects_changelog_section_only_in_staged_working_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, manifests = self.make_repo(tmp)
            before = [path.read_bytes() for path in manifests]
            (root / "CHANGELOG.md").write_text(
                "# Changelog\n\n## [1.2.0] - 2026-12-21\n- Staged only.\n\n## [1.1.0] - 2026-12-21\n- Test release.\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "CHANGELOG.md"], cwd=root, check=True)
            result = self.run_bump(root, "1.2.0", "-Commit")
            self.assertNotEqual(result.returncode, 0, "Expected failure when CHANGELOG section is missing from HEAD")
            self.assertEqual([path.read_bytes() for path in manifests], before)


@unittest.skipUnless(PWSH, "PowerShell not available")
class RetireLegacyScriptTests(unittest.TestCase):
    def make_sandbox(self, tmp):
        base = Path(tmp)
        workspace = base / "workspace"
        home = base / "home"
        config_dir = base / "config"
        for d in (workspace, home, config_dir):
            d.mkdir(parents=True)
        (workspace / ".scratch").mkdir()
        return workspace, home, config_dir

    def run_retire(self, workspace, home, config_dir, *args):
        config_path = config_dir / "opencode.json"
        return subprocess.run(
            [PWSH, "-NoProfile", "-File", str(ROOT / "retire-legacy.ps1"),
             "-WorkspaceRoot", str(workspace), "-HomeDir", str(home),
             "-OpenCodeConfig", str(config_path), *args],
            capture_output=True, text=True, check=False,
        )

    def test_journal_refusal_cases_exit_2(self):
        cases = {
            "fixture_false": (ROOT / "retire-legacy.fixture.json").read_text(encoding="utf-8"),
            "malformed_json": "{not valid json",
            "missing_committed": json.dumps({"schema": 1, "operation": "install"}),
            "non_boolean_committed": json.dumps({"schema": 1, "committed": "true"}),
            "array_journal": json.dumps([{"committed": True}]),
        }
        for name, content in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                workspace, home, config_dir = self.make_sandbox(tmp)
                (workspace / ".scratch" / "test.journal").write_text(content, encoding="utf-8")
                result = self.run_retire(workspace, home, config_dir)
                self.assertEqual(result.returncode, 2, msg=f"{name}: {result.stdout}\n{result.stderr}")

    def test_whatif_leaves_committed_journal_and_config_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, home, config_dir = self.make_sandbox(tmp)
            journal = workspace / ".scratch" / "ok.journal"
            journal.write_text(json.dumps({"schema": 1, "committed": True}), encoding="utf-8")
            config_path = config_dir / "opencode.json"
            original = json.dumps({"skills": {"paths": [str(home / ".myst-agentic-workflow")]}, "mcp": {"ue": True}})
            config_path.write_text(original, encoding="utf-8")
            result = self.run_retire(workspace, home, config_dir, "-WhatIf")
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertTrue(journal.exists())
            self.assertEqual(config_path.read_text(encoding="utf-8"), original)

    def test_valid_cleanup_backs_up_config_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, home, config_dir = self.make_sandbox(tmp)
            journal = workspace / ".scratch" / "ok.journal"
            journal.write_text(json.dumps({"schema": 1, "committed": True}), encoding="utf-8")
            config_path = config_dir / "opencode.json"
            config_path.write_text(
                json.dumps({"skills": {"paths": [str(home / ".myst-agentic-workflow")]}, "mcp": {"ue": True}}),
                encoding="utf-8",
            )
            first = self.run_retire(workspace, home, config_dir)
            self.assertEqual(first.returncode, 0, msg=first.stdout + first.stderr)
            self.assertFalse(journal.exists())
            cleaned = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(cleaned.get("mcp"), {"ue": True})
            second = self.run_retire(workspace, home, config_dir)
            self.assertEqual(second.returncode, 0, msg=second.stdout + second.stderr)


if __name__ == "__main__":
    unittest.main()
