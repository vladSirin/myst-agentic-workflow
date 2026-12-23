"""Repository-wide executable contract checks.

Enforces Markdown link/anchor/fence integrity, README catalog <-> SKILL.md parity,
plugin surface consistency, UPSTREAM.json schema conformance, reference/ inventory
and p4ignore policy, and unit tests for check_description.py / check_weekly_report.py.
"""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/myst-dev-kit"
SKILLS_DIR = PLUGIN / "skills"
SCHEMA_PATH = ROOT / "docs" / "upstream-source-record.schema.json"

LINK_PATTERN = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING_PATTERN = re.compile(r"(?m)^#{1,6}\s+(.+?)\s*$")
FENCE_PATTERN = re.compile(r"^\s*(`{3,}|~{3,})")


def load_tool(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def slugify_heading(text):
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"\s+", "-", text)
    return text.strip("-")


def strip_fenced_blocks(text):
    out = []
    open_char = None
    open_len = 0
    for line in text.splitlines():
        m = FENCE_PATTERN.match(line)
        if m:
            marker = m.group(1)
            if open_char is None:
                open_char = marker[0]
                open_len = len(marker)
                continue
            elif marker[0] == open_char and len(marker) >= open_len and line.strip() == marker:
                open_char = None
                open_len = 0
                continue
        if open_char is None:
            out.append(line)
    return "\n".join(out)


def check_balanced_fences(text):
    open_char = None
    open_len = 0
    open_line = None
    for idx, line in enumerate(text.splitlines(), start=1):
        m = FENCE_PATTERN.match(line)
        if not m:
            continue
        marker = m.group(1)
        if open_char is None:
            open_char = marker[0]
            open_len = len(marker)
            open_line = idx
        elif marker[0] == open_char and len(marker) >= open_len and line.strip() == marker:
            open_char = None
            open_len = 0
            open_line = None
    return open_line


def iter_maintained_markdown():
    yield PLUGIN / "README.md"
    for name in ("README.md", "CONTRIBUTING.md", "SETUP.md"):
        p = ROOT / name
        if p.exists():
            yield p
    for base in (ROOT / "docs", ROOT / "reference"):
        if base.exists():
            for p in sorted(base.rglob("*.md")):
                yield p
    for p in sorted(SKILLS_DIR.rglob("*.md")):
        if "references/upstream/" in p.relative_to(ROOT).as_posix():
            continue
        yield p


def parse_frontmatter(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---":
        return None
    for idx in range(1, min(len(lines), 50)):
        if lines[idx] == "---":
            data = {}
            for raw in lines[1:idx]:
                if ":" in raw and not raw.startswith(" "):
                    k, v = raw.split(":", 1)
                    data[k.strip()] = v.strip().strip('"').strip("'")
            return data
    return None


class MarkdownContractTests(unittest.TestCase):
    def test_balanced_code_fences_in_maintained_markdown(self):
        errors = []
        for md in iter_maintained_markdown():
            unclosed = check_balanced_fences(md.read_text(encoding="utf-8"))
            if unclosed is not None:
                errors.append(f"{md.relative_to(ROOT).as_posix()}: unclosed fence opened at line {unclosed}")
        self.assertEqual(errors, [])

    def test_local_markdown_links_resolve(self):
        errors = []
        for md in iter_maintained_markdown():
            raw = strip_fenced_blocks(md.read_text(encoding="utf-8"))
            raw = re.sub(r"`[^`\n]+`", "", raw)
            for match in LINK_PATTERN.finditer(raw):
                target = match.group(1)
                if target.startswith(("http://", "https://", "mailto:", "file://", "#")):
                    if target.startswith("#"):
                        slug = target[1:]
                        headings = {slugify_heading(h) for h in HEADING_PATTERN.findall(raw)}
                        if slug and slug not in headings:
                            errors.append(f"{md.relative_to(ROOT).as_posix()}: missing anchor {target}")
                    continue
                path_part, _, frag = target.partition("#")
                if not path_part:
                    continue
                resolved = (md.parent / path_part).resolve()
                if not resolved.exists():
                    errors.append(f"{md.relative_to(ROOT).as_posix()}: broken link {target}")
                    continue
                if frag and resolved.suffix.lower() == ".md":
                    target_raw = strip_fenced_blocks(resolved.read_text(encoding="utf-8"))
                    headings = {slugify_heading(h) for h in HEADING_PATTERN.findall(target_raw)}
                    if frag not in headings:
                        errors.append(f"{md.relative_to(ROOT).as_posix()}: broken anchor {target}")
        self.assertEqual(errors, [])


class CatalogAndSurfaceTests(unittest.TestCase):
    def test_readme_catalog_matches_skill_directories(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        skills = sorted(d for d in SKILLS_DIR.iterdir() if d.is_dir())
        self.assertGreater(len(skills), 0)
        for skill_dir in skills:
            skill_md = skill_dir / "SKILL.md"
            self.assertTrue(skill_md.exists(), f"Missing SKILL.md for {skill_dir.name}")
            fm = parse_frontmatter(skill_md)
            self.assertIsNotNone(fm, f"Invalid frontmatter in {skill_dir.name}/SKILL.md")
            self.assertEqual(fm.get("name"), skill_dir.name)
            self.assertRegex(skill_dir.name, r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
            self.assertTrue(fm.get("description"), f"Empty description in {skill_dir.name}")
            rel = f"plugins/myst-dev-kit/skills/{skill_dir.name}/SKILL.md"
            self.assertIn(rel, readme, f"README.md missing catalog link for {rel}")

    def test_plugin_manifests_and_marketplaces_agree(self):
        antigravity = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        codex_plugin = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(antigravity["name"], "myst-dev-kit")
        for key in ("name", "version", "repository"):
            self.assertEqual(antigravity[key], codex_plugin[key], key)
        self.assertEqual(antigravity["displayName"], codex_plugin["interface"]["displayName"])
        self.assertEqual(codex_plugin["license"], "LicenseRef-MITNC-1.0")
        self.assertRegex(codex_plugin["version"], r"^\d+\.\d+\.\d+$")

        agents_mkt = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
        self.assertNotIn("version", agents_mkt)
        for path in (".claude-plugin", "plugins/myst-dev-kit/.claude-plugin", "reference/claude", "reference/codex"):
            self.assertFalse((ROOT / path).exists(), path)

        self.assertTrue((ROOT / "reference/AGENTS.md").is_file())
        license_bytes = (ROOT / "LICENSE").read_bytes()
        self.assertEqual(license_bytes, (ROOT / "plugins/myst-dev-kit/LICENSE").read_bytes())
        notice = license_bytes.decode("utf-8")
        self.assertIn("MIT + NO CLAUDE License (MITNC-1.0)", notice)
        self.assertIn("SPDX-License-Identifier: LicenseRef-MITNC-1.0", notice)
        self.assertIn("2. NO CLAUDE EXCLUSION AND RESERVATION OF RIGHTS.", notice)
        self.assertIn("## Third-party content", notice)
        self.assertIn("Copyright (c) 2026 Matt Pocock", notice)
        self.assertIn("Hammer content is separately attributed", notice)

    def test_antigravity_manifest_schema_and_logo(self):
        manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        self.assertLessEqual(set(manifest), {
            "name", "displayName", "version", "description", "logo", "author",
            "homepage", "repository", "suggestedPrompts", "disabled",
        })
        author = manifest["author"]
        if isinstance(author, dict):
            self.assertLessEqual(set(author), {"name", "url"})
            if "url" in author:
                self.assertTrue(author["url"].startswith("https://"))
            author = author["name"]
        self.assertIsInstance(author, str)
        self.assertTrue(author.strip())
        for key in ("homepage", "repository"):
            self.assertTrue(manifest[key].startswith("https://"), key)
        prompts = manifest["suggestedPrompts"]
        self.assertIsInstance(prompts, list)
        self.assertIn(len(prompts), range(1, 4))
        for prompt in prompts:
            self.assertIsInstance(prompt, str)
            self.assertTrue(prompt.strip())

        logo = Path(manifest["logo"])
        self.assertFalse(logo.anchor)
        self.assertIn(logo.suffix.lower(), (".png", ".svg", ".jpg", ".jpeg", ".webp"))
        resolved = (PLUGIN / logo).resolve()
        self.assertIn(PLUGIN.resolve(), resolved.parents)
        self.assertTrue(resolved.is_file())
        self.assertEqual(resolved.read_bytes(), (ROOT / "assets/logo.svg").read_bytes())

    def test_plugin_remains_skills_only(self):
        for forbidden in ("agents", "commands", "hooks", "rules", "hooks.json", "mcp_config.json"):
            self.assertFalse((PLUGIN / forbidden).exists(), forbidden)

    def test_plugin_readme_is_self_contained(self):
        raw = strip_fenced_blocks((PLUGIN / "README.md").read_text(encoding="utf-8"))
        raw = re.sub(r"`[^`\n]+`", "", raw)
        for target in LINK_PATTERN.findall(raw):
            if target.startswith(("https://", "http://", "mailto:", "#")):
                continue
            link = Path(target.partition("#")[0])
            self.assertFalse(link.anchor, target)
            self.assertNotIn("..", link.parts, target)
            resolved = (PLUGIN / link).resolve()
            self.assertTrue(resolved.is_relative_to(PLUGIN.resolve()), target)
            self.assertTrue(resolved.exists(), target)


class UpstreamSchemaTests(unittest.TestCase):
    def test_schema_file_parses_and_all_records_conform(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema.get("type"), "object")
        defs = schema["$defs"]
        path_re = re.compile(defs["path"]["pattern"])
        hash_re = re.compile(defs["hash"]["pattern"])
        skill_re = re.compile(defs["skillName"]["pattern"])
        repo_re = re.compile(defs["repository"]["pattern"])
        sha1_re = re.compile(r"^[0-9a-f]{40}$")

        records = sorted(SKILLS_DIR.glob("*/UPSTREAM.json"))
        self.assertEqual(len(records), 26)
        allowed_top = set(schema["properties"].keys())
        required_top = set(schema["required"])

        for record_path in records:
            rec = json.loads(record_path.read_text(encoding="utf-8"))
            label = record_path.relative_to(ROOT).as_posix()
            self.assertTrue(required_top.issubset(rec.keys()), label)
            self.assertTrue(set(rec.keys()).issubset(allowed_top), label)
            self.assertIn(rec["schemaVersion"], (1, 2), label)
            self.assertIn(rec["provider"], ("git", "github-release-zip"), label)
            self.assertRegex(rec["root"], path_re, label)
            if rec["schemaVersion"] == 1:
                self.assertNotIn("pathMap", rec, label)
            else:
                self.assertEqual(rec.get("pathMap"), {"SKILL.md": "UPSTREAM.md"}, label)
            src = rec["source"]
            self.assertRegex(src["url"], repo_re, label)
            self.assertRegex(src["subtree"], path_re, label)
            if rec["provider"] == "git":
                self.assertEqual(set(src.keys()), {"url", "revision", "subtree"}, label)
                self.assertRegex(src["revision"], sha1_re, label)
            else:
                self.assertTrue({"url", "revision", "subtree", "assetId"}.issubset(src.keys()), label)
                self.assertTrue(set(src.keys()).issubset({"url", "revision", "subtree", "assetId", "archiveSha256"}), label)
                self.assertIsInstance(src["assetId"], int, label)
                self.assertGreaterEqual(src["assetId"], 1, label)
                if "archiveSha256" in src:
                    self.assertRegex(src["archiveSha256"], hash_re, label)
            files = rec["files"]
            self.assertIn("SKILL.md", files, label)
            for k, v in files.items():
                self.assertRegex(k, path_re, label)
                self.assertRegex(v, hash_re, label)
            deps = rec["dependencies"]
            self.assertEqual(len(deps), len(set(deps)), label)
            for d in deps:
                self.assertRegex(d, skill_re, label)


class ReferencePolicyTests(unittest.TestCase):
    def test_p4ignore_fragment_ignores_local_state_and_keeps_core(self):
        frag = (ROOT / "reference/ue/p4ignore.fragment").read_text(encoding="utf-8")
        lines = [ln.strip() for ln in frag.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        self.assertTrue(any("settings.local.json" in ln for ln in lines))
        self.assertFalse(any(ln == ".scratch/" or ln == ".scratch" for ln in lines))
        self.assertFalse(any(".claude" in ln.lower() for ln in frag.splitlines()))


class DescriptionValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool("check_description", "check_description.py")

    def test_valid_git_pr_body_passes(self):
        body = (
            "## Summary\nAdds boundary check. Ticket: #42.\n\n"
            "## Evidence\nStandards: GREEN\nSpec: GREEN\nTests: pytest passed\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        self.assertEqual(self.tool.validate_description("git", body), [])

    def test_valid_p4_cl_body_passes_with_ledger(self):
        body = (
            "[Core][Fix] Fix queue capacity check\n\n"
            "## Summary\nFixes off-by-one. Ticket: 01-queue.\n\n"
            "## Evidence\nStandards: GREEN\nSpec: GREEN\nDisposed: W1 accepted\n\n"
            "## Submit Risk\nReversibility: easy rollback\nImpact: queue admission only\n"
        )
        ledger = {
            "axes": {"Standards": "GREEN", "Spec": "GREEN"},
            "open_blockers": [],
            "pin_stale": False,
            "remaining_findings": [{"id": "W1", "severity": "WARNING"}],
        }
        self.assertEqual(self.tool.validate_description("p4", body, ledger=ledger), [])

    def test_rejects_combined_review_line_and_standalone_heading(self):
        body = (
            "[Core][Fix] Example\n\n"
            "## Summary\nTicket: #1\n\n"
            "## Review\nOld section\n\n"
            "## Evidence\n- Review: Standards GREEN; Spec GREEN\n\n"
            "## Submit Risk\nReversibility: low\nImpact: low\n"
        )
        errors = self.tool.validate_description("p4", body)
        self.assertTrue(any("standalone '## Review'" in e for e in errors))
        self.assertTrue(any("combined '- Review:" in e for e in errors))

    def test_rejects_non_ascii_and_missing_tags_in_p4(self):
        body = (
            "Missing tags — em dash\n\n"
            "## Summary\nTicket: #1\n\n"
            "## Evidence\nStandards: GREEN\nSpec: GREEN\n\n"
            "## Submit Risk\nReversibility: low\nImpact: low\n"
        )
        errors = self.tool.validate_description("p4", body)
        self.assertTrue(any("ASCII" in e for e in errors))
        self.assertTrue(any("bracketed tags" in e for e in errors))

    def test_rejects_stale_green_and_undispositioned_finding(self):
        body = (
            "## Summary\nTicket: #7\n\n"
            "## Evidence\nStandards: GREEN\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        ledger = {
            "axes": {"Standards": "GREEN", "Spec": "BLOCKING"},
            "open_blockers": ["Q1"],
            "pin_stale": True,
            "remaining_findings": [{"id": "W2", "severity": "WARNING"}],
        }
        errors = self.tool.validate_description("git", body, ledger=ledger)
        self.assertTrue(any("open blockers" in e or "cannot claim GREEN" in e for e in errors))
        self.assertTrue(any("Q1" in e for e in errors))
        self.assertTrue(any("W2" in e for e in errors))

    def test_rejects_blank_axis_newline_and_duplicate_axis(self):
        body = (
            "## Summary\nTicket: #11.\n\n"
            "## Evidence\nStandards:\nSpec: GREEN\nSpec: BLOCKING Q1\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        errors = self.tool.validate_description("git", body, ledger={"axes": {"Standards": "GREEN", "Spec": "GREEN"}})
        self.assertTrue(any("Standards:" in e and "same line" in e for e in errors))
        self.assertTrue(any("duplicate 'Spec:'" in e for e in errors))

    def test_rejects_verdict_only_description_without_ticket_pointer(self):
        body = (
            "## Summary\nNo source reference here.\n\n"
            "## Evidence\nStandards: GREEN\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        errors = self.tool.validate_description("git", body)
        self.assertTrue(any("missing ticket/issue pointer" in e for e in errors))

    def test_accepts_workflow_skipped_syntax(self):
        body = (
            "## Summary\nWorkflow: skipped (docs cleanup)\n\n"
            "## Evidence\nStandards: GREEN\nSpec: SKIPPED\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        self.assertEqual(self.tool.validate_description("git", body), [])

    def test_rejects_empty_risk_sections(self):
        git_body = "## Summary\nTicket: #5.\n\n## Evidence\nStandards: GREEN\nSpec: GREEN\n\n## Merge Danger\n"
        p4_body = "[Core][Fix] Test\n\n## Summary\nTicket: #5.\n\n## Evidence\nStandards: GREEN\nSpec: GREEN\n\n## Submit Risk\n"
        self.assertTrue(any("Door" in e for e in self.tool.validate_description("git", git_body)))
        self.assertTrue(any("Reversibility" in e for e in self.tool.validate_description("p4", p4_body)))

    def test_rejects_unaccepted_finding_mention_and_duplicate_conflict(self):
        body = (
            "## Summary\nTicket: #7.\n\n"
            "## Evidence\nStandards: WARNING W1 pending\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        ledger = {
            "axes": {"Standards": "WARNING", "Spec": "GREEN"},
            "remaining_findings": [{"id": "W1", "severity": "WARNING"}],
        }
        errors = self.tool.validate_description("git", body, ledger=ledger)
        self.assertTrue(any("ACCEPTED/DEFERRED" in e for e in errors))

    def test_supports_not_reviewed_verdict_and_enforces_exact_match(self):
        body = (
            "## Summary\nTicket: #8.\n\n"
            "## Evidence\nStandards: not reviewed\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        self.assertEqual(self.tool.validate_description("git", body, ledger={"axes": {"Standards": "NOT REVIEWED", "Spec": "GREEN"}}), [])
        mismatch = self.tool.validate_description("git", body, ledger={"axes": {"Standards": "GREEN", "Spec": "GREEN"}})
        self.assertTrue(any("mismatch" in e for e in mismatch))

    def test_per_finding_disposition_rejects_mixed_status_and_negation(self):
        ledger = {
            "axes": {"Standards": "WARNING", "Spec": "GREEN"},
            "remaining_findings": [{"id": "W1", "severity": "WARNING"}, {"id": "W2", "severity": "WARNING"}],
        }
        mixed = (
            "## Summary\nTicket: #9.\n\n"
            "## Evidence\nStandards: WARNING W1 fixed, W2 pending\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        self.assertTrue(any("W2" in e for e in self.tool.validate_description("git", mixed, ledger=ledger)))
        negated = (
            "## Summary\nTicket: #9.\n\n"
            "## Evidence\nStandards: WARNING W1 not yet accepted, W2 DEFERRED\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        self.assertTrue(any("W1" in e for e in self.tool.validate_description("git", negated, ledger=ledger)))
        valid = (
            "## Summary\nTicket: #9.\n\n"
            "## Evidence\nStandards: WARNING W1 ACCEPTED, W2 DEFERRED\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        self.assertEqual(self.tool.validate_description("git", valid, ledger=ledger), [])

        prefix = (
            "## Summary\nTicket: #9.\n\n"
            "## Evidence\nStandards: WARNING\nACCEPTED: W1, DEFERRED: W2\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        self.assertEqual(self.tool.validate_description("git", prefix, ledger=ledger), [])

        tech_id = (
            "## Summary\nTicket: #9.\n\n"
            "## Evidence\nStandards: WARNING W1 UE5 issue fixed, W2 DEFERRED\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        self.assertEqual(self.tool.validate_description("git", tech_id, ledger=ledger), [])

        comma_less = (
            "## Summary\nTicket: #9.\n\n"
            "## Evidence\nStandards: WARNING W1 pending W2 fixed\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        cl_errs = self.tool.validate_description("git", comma_less, ledger=ledger)
        self.assertTrue(any("W1" in e for e in cl_errs))
        self.assertFalse(any("W2" in e for e in cl_errs))

        sentence_split = (
            "## Summary\nTicket: #9.\n\n"
            "## Evidence\nStandards: WARNING W1 fixed. W2 needs follow-up.\nSpec: GREEN\n\n"
            "## Merge Danger\nDoor: two-way\nBlast Radius: low\n"
        )
        ss_errs = self.tool.validate_description("git", sentence_split, ledger=ledger)
        self.assertFalse(any("W1" in e for e in ss_errs))
        self.assertTrue(any("W2" in e for e in ss_errs))

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            body_path = Path(tmp) / "pr.md"
            body_path.write_text(
                "## Summary\nTicket: #9\n\n## Evidence\nStandards: GREEN\nSpec: GREEN\n\n"
                "## Merge Danger\nDoor: two-way\nBlast Radius: low\n",
                encoding="utf-8",
            )
            ok = subprocess.run(
                [sys.executable, str(ROOT / "tools/check_description.py"), "--vcs", "git", "--body", str(body_path)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(ok.returncode, 0, msg=ok.stdout)
            bad = subprocess.run(
                [sys.executable, str(ROOT / "tools/check_description.py"), "--vcs", "p4", "--body", str(body_path)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(bad.returncode, 1)


class WeeklyReportValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool("check_weekly_report", "check_weekly_report.py")

    def test_valid_report_passes(self):
        work = {"meta": {"complete": True}, "counts": {"completed": 2, "completed_ids_returned": 2}, "completed": [{"id": "PR-10"}, {"id": "PR-11"}]}
        report = (
            "## Completed\n- PR-10: Fix queue\n- PR-11: Add tests\n\n"
            "## Takeaways\n1. First point\n2. Second point\n3. Third point\n"
        )
        self.assertEqual(self.tool.validate_weekly_report(work, report, no_tokens=True, no_save=True), [])

    def test_rejects_incomplete_missing_id_codename_and_tokens(self):
        work = {"meta": {"complete": False}, "counts": {"completed": 2}, "completed": [{"id": "PR-10"}, {"id": "PR-11"}]}
        report = (
            "## Completed\n- PR-10: Only one\n- PR-99: Invented\n\n"
            "## Token Usage\nTotal tokens: 12000 via gpt-6.3-astra\n\n"
            "## Takeaways\n1. Only one\n"
        )
        errors = self.tool.validate_weekly_report(work, report, no_tokens=True, no_save=True)
        self.assertTrue(any("complete" in e for e in errors))
        self.assertTrue(any("PR-11" in e for e in errors))
        self.assertTrue(any("PR-99" in e for e in errors))
        self.assertTrue(any("gpt-6.3-astra" in e for e in errors))
        self.assertTrue(any("--no-tokens" in e for e in errors))
        self.assertTrue(any("exactly 3" in e for e in errors))

    def test_collector_shaped_p4_and_git_invented_ids_rejected(self):
        p4_work = {"meta": {"complete": True}, "counts": {"completed": 1, "completed_ids_returned": 1}, "completed": [{"id": "1970"}]}
        p4_report = "## Major Work Completed\n### Engine\n- CL 1970: Real change\n- CL 1971: Fabricated change\n"
        p4_errors = self.tool.validate_weekly_report(p4_work, p4_report)
        self.assertTrue(any("1971" in e for e in p4_errors), p4_errors)

        git_work = {"meta": {"complete": True}, "counts": {"completed": 1, "completed_ids_returned": 1}, "completed": [{"id": "abc1234"}]}
        git_report = "## Major Work Completed\n### Deployment\n- abc1234: Real commit\n- deadbee: Fabricated commit\n"
        git_errors = self.tool.validate_weekly_report(git_work, git_report)
        self.assertTrue(any("deadbee" in e for e in git_errors), git_errors)

    def test_nested_workstream_headings_keep_completed_ids_in_scope(self):
        work = {"meta": {"complete": True}, "counts": {"completed": 1, "completed_ids_returned": 1}, "completed": [{"id": "abc1234"}]}
        report = "## Major Work Completed\n### Deployment\n- abc1234: Shipped cleanly\n\n## Next\n- Continue rollout\n"
        self.assertEqual(self.tool.validate_weekly_report(work, report), [])

    def test_rejects_missing_meta_mismatched_counts_and_versioned_codename(self):
        work = {"counts": {"completed": 1, "completed_ids_returned": 2}, "completed": [{"id": "1970"}]}
        report = "## Completed\n- CL 1970: ok via gemini-4-neon-high\n"
        errors = self.tool.validate_weekly_report(work, report)
        self.assertTrue(any("meta.complete" in e for e in errors))
        self.assertTrue(any("completed_ids_returned" in e for e in errors))
        self.assertTrue(any("gemini-4-neon-high" in e for e in errors))

    def test_shipped_template_no_tokens_no_save_and_blockquote_takeaways(self):
        work = {"meta": {"complete": True}, "counts": {"completed": 0, "completed_ids_returned": 0}, "completed": []}
        report = (
            "## AI Compute\n| Cache Hit | Est. API-Equiv |\n\n"
            "Local Archive: saved locally\n\n"
            "> **Key Takeaways**\n"
            "> - Only one bullet\n"
        )
        errors = self.tool.validate_weekly_report(work, report, no_tokens=True, no_save=True)
        self.assertTrue(any("--no-tokens" in e for e in errors))
        self.assertTrue(any("--no-save" in e for e in errors))
        self.assertTrue(any("exactly 3" in e for e in errors))

    def test_requires_counts_fields_and_rejects_malformed_completed_entries(self):
        missing_counts = {"meta": {"complete": True}, "completed": [{"id": "1970"}]}
        self.assertTrue(any("work.counts" in e for e in self.tool.validate_weekly_report(missing_counts, "## Completed\n- CL 1970: ok\n")))
        missing_returned = {"meta": {"complete": True}, "counts": {"completed": 1}, "completed": [{"id": "1970"}]}
        self.assertTrue(any("completed_ids_returned" in e for e in self.tool.validate_weekly_report(missing_returned, "## Completed\n- CL 1970: ok\n")))
        malformed_entry = {"meta": {"complete": True}, "counts": {"completed": 1, "completed_ids_returned": 1}, "completed": [{}]}
        self.assertTrue(any("missing a non-empty string 'id'" in e for e in self.tool.validate_weekly_report(malformed_entry, "## Completed\n")))

    def test_grouped_cls_bare_bullets_http_404_zero_week_and_uppercase_hash(self):
        work = {"meta": {"complete": True}, "counts": {"completed": 1, "completed_ids_returned": 1}, "completed": [{"id": "1970"}]}
        self.assertTrue(any("1971" in e for e in self.tool.validate_weekly_report(work, "## Completed\n- CLs 1970, 1971: Release\n")))
        self.assertTrue(any("1971" in e for e in self.tool.validate_weekly_report(work, "## Completed\n- 1970: Real\n- 1971: Invented\n")))
        self.assertEqual(self.tool.validate_weekly_report(work, "## Completed\n- CL 1970: Handle HTTP `404` responses\n"), [])

        zero_work = {"meta": {"complete": True}, "counts": {"completed": 0, "completed_ids_returned": 0}, "completed": []}
        self.assertTrue(any("1971" in e for e in self.tool.validate_weekly_report(zero_work, "## Major Work Completed\n- CL 1971: Fake\n")))
        self.assertTrue(any("deadbee" in e for e in self.tool.validate_weekly_report(zero_work, "## Major Work Completed\n- `deadbee`: Fake\n")))

        git_work = {"meta": {"complete": True}, "counts": {"completed": 1, "completed_ids_returned": 1}, "completed": [{"id": "abc1234"}]}
        self.assertTrue(any("ABCDEF1" in e for e in self.tool.validate_weekly_report(git_work, "## Completed\n- abc1234: Real\n- ABCDEF1: Fake\n")))
        self.assertEqual(self.tool.validate_weekly_report(git_work, "## Completed\n- ABC1234: Fix issue #42\n"), [])

    def test_non_string_id_cl_hash_and_backticked_cl(self):
        int_work = {"meta": {"complete": True}, "counts": {"completed": 1, "completed_ids_returned": 1}, "completed": [{"id": 1970}]}
        self.assertTrue(any("string 'id'" in e for e in self.tool.validate_weekly_report(int_work, "## Completed\n- CL 1970: real\n")))

        p4_work = {"meta": {"complete": True}, "counts": {"completed": 1, "completed_ids_returned": 1}, "completed": [{"id": "1970"}]}
        self.assertEqual(self.tool.validate_weekly_report(p4_work, "## Completed\n- CL #1970: real\n"), [])
        self.assertTrue(any("1971" in e for e in self.tool.validate_weekly_report(p4_work, "## Completed\n- CL 1970: real\n- CL `1971`: invented\n")))
        self.assertTrue(any("1971" in e for e in self.tool.validate_weekly_report(p4_work, "## Completed\n- CL 1970: related CL `1971`\n")))
        self.assertTrue(any("1971" in e for e in self.tool.validate_weekly_report(p4_work, "## Completed\n- CLs #1970, #1971: Release\n")))

        zero_work = {"meta": {"complete": True}, "counts": {"completed": 0, "completed_ids_returned": 0}, "completed": []}
        for md_case in (
            "## Completed\n- **#42**: Shipped\n",
            "## Completed\n+ #42: Shipped\n",
            "## Completed\n| [#42](https://example.com) | Shipped |\n",
        ):
            with self.subTest(md_case=md_case):
                self.assertTrue(any("#42" in e for e in self.tool.validate_weekly_report(zero_work, md_case)))


if __name__ == "__main__":
    unittest.main()
