"""Deterministic validator for weekly-report outputs against collector JSON.

Exits 0 with JSON summary on pass, 1 with concrete errors on failure.
"""
import argparse
import json
from pathlib import Path
import re
import sys


# Match both versioned and unversioned internal model codenames.
BANNED_CODENAME_PATTERNS = (
    re.compile(r"(?i)\bgemini-\d+(?:\.\d+)?-(?:neon|carbon|helium|hydrogen)(?:-[a-z0-9]+)*\b"),
    re.compile(r"(?i)\bgemini-(?:neon|carbon|helium|hydrogen)\b"),
    re.compile(r"(?i)\bgpt-\d+(?:\.\d+)?-astra\b"),
)

TOKEN_HEADING_PATTERN = re.compile(
    r"(?im)^#{1,6}[ \t]*.*(?:token|usage|cost|efficiency|ai[ \t]+compute|cache[ \t]+hit|api-equiv).*$"
)
TOKEN_METRIC_PATTERN = re.compile(
    r"(?i)\b(?:input_tokens|output_tokens|cached_input_tokens|total[ \t]+tokens|estimated[ \t]+cost"
    r"|ai[ \t]+compute|cache[ \t]+hit|est\.?[ \t]*api-equiv)\b|\$[ \t]*\d+\.\d{2}"
)
ARCHIVE_CLAIM_PATTERN = re.compile(r"(?i)\b(?:saved[ \t]+to[ \t]+archive|local[ \t]+archive)\b")
TAKEAWAY_HEADING_PATTERN = re.compile(r"(?im)^(#{1,6})[ \t]+.*takeaways?.*$")
TAKEAWAY_QUOTE_PATTERN = re.compile(r"(?im)^>[ \t]*\*\*key[ \t]+takeaways?.*\*\*[ \t]*$")
ANY_HEADING_PATTERN = re.compile(r"(?m)^(#{1,6})[ \t]+")


def extract_completed_ids(work):
    completed = work.get("completed") or []
    ids = []
    for item in completed:
        if isinstance(item, dict):
            raw = item.get("id")
            if raw is not None and str(raw).strip():
                ids.append(str(raw).strip())
        elif isinstance(item, str) and item.strip():
            ids.append(item.strip())
    return ids


def find_section_text(report, heading_pattern):
    """Return text under matched heading until the next heading of equal or higher level."""
    match = heading_pattern.search(report)
    if not match:
        return None
    level = len(match.group(1))
    start = match.end()
    for next_h in ANY_HEADING_PATTERN.finditer(report, start):
        if len(next_h.group(1)) <= level:
            return report[start:next_h.start()]
    return report[start:]


def find_takeaways_bullets(report):
    """Return (found_section_bool, bullet_lines) for heading or blockquoted Key Takeaways."""
    heading_text = find_section_text(report, TAKEAWAY_HEADING_PATTERN)
    if heading_text is not None:
        bullets = [ln for ln in heading_text.splitlines() if re.match(r"^[ \t]*(?:[-*]|\d+\.)[ \t]+\S", ln)]
        return True, bullets

    qm = TAKEAWAY_QUOTE_PATTERN.search(report)
    if qm:
        lines = report[qm.end():].splitlines()
        bullets = []
        for ln in lines:
            stripped = ln.strip()
            if not stripped:
                continue
            if not stripped.startswith(">"):
                break
            inner = stripped[1:].lstrip()
            if re.match(r"^(?:[-*]|\d+\.)[ \t]+\S", inner):
                bullets.append(inner)
        return True, bullets

    return False, []


def detect_invented_ids(completed_section, expected_set):
    """Detect extra IDs in the completed section for PR-N, CL-N, #N, bare P4 CLs, and Git hashes."""
    extra = set()
    # Prefixed IDs (PR-10, CL-1970, #42)
    prefixed_expected = {eid for eid in expected_set if re.match(r"^(?:PR-\d+|CL-\d+|#\d+)$", eid, re.IGNORECASE)}
    if prefixed_expected:
        for m in re.finditer(r"(?<!\w)(?:PR-\d+|CL-\d+|#\d+)(?!\w)", completed_section, re.IGNORECASE):
            if m.group(0) not in expected_set:
                extra.add(m.group(0))

    # Bare numeric Perforce CL IDs (e.g., "1970" in work.completed; "CL 1971" or "`1971`" in report)
    numeric_expected = {eid for eid in expected_set if eid.isdigit()}
    if numeric_expected:
        for m in re.finditer(r"(?i)\bCL[ \t#:-]*(\d{3,})\b", completed_section):
            if m.group(1) not in numeric_expected:
                extra.add(f"CL {m.group(1)}")
        for m in re.finditer(r"`(\d{3,})`", completed_section):
            if m.group(1) not in numeric_expected:
                extra.add(m.group(1))

    # Abbreviated Git commit hashes (7-40 hex chars)
    hex_expected = {eid.lower() for eid in expected_set if re.match(r"^[0-9a-f]{7,40}$", eid, re.IGNORECASE)}
    if hex_expected:
        for m in re.finditer(r"(?<![0-9a-zA-Z])([0-9a-f]{7,40})(?![0-9a-zA-Z])", completed_section):
            token = m.group(1).lower()
            if not any(token.startswith(e) or e.startswith(token) for e in hex_expected):
                extra.add(token)

    return sorted(extra)


def check_codename_leaks(text, label="report"):
    leaks = []
    for pat in BANNED_CODENAME_PATTERNS:
        for m in pat.finditer(text):
            leaks.append(f"internal model codename leaked in {label}: {m.group(0)}")
    return leaks


def validate_weekly_report(work, report, usage=None, no_tokens=False, no_save=False):
    errors = []
    if not isinstance(work, dict):
        return ["work JSON must be an object"]

    meta = work.get("meta")
    if not isinstance(meta, dict) or meta.get("complete") is not True:
        errors.append("work.meta.complete must be true before generating a report")

    expected_ids = extract_completed_ids(work)
    if len(expected_ids) != len(set(expected_ids)):
        errors.append("work.completed contains duplicate IDs")
    expected_set = set(expected_ids)

    counts = work.get("counts")
    if isinstance(counts, dict):
        if "completed" in counts and counts["completed"] != len(expected_ids):
            errors.append(
                f"work.counts.completed ({counts['completed']}) != len(work.completed) ({len(expected_ids)})"
            )
        if "completed_ids_returned" in counts:
            returned = counts["completed_ids_returned"]
            if returned != len(expected_ids) or ("completed" in counts and returned != counts["completed"]):
                errors.append(
                    f"work.counts.completed_ids_returned ({returned}) does not reconcile with completed count ({len(expected_ids)})"
                )

    if expected_set:
        completed_section = find_section_text(
            report, re.compile(r"(?im)^(#{1,6})[ \t]+.*completed.*$")
        )
        scan_text = completed_section if completed_section is not None else report
        missing = sorted(
            eid for eid in expected_set
            if not re.search(rf"(?<![0-9a-zA-Z]){re.escape(eid)}(?![0-9a-zA-Z])", scan_text)
        )
        if missing:
            errors.append(f"missing completed IDs in report: {missing}")

        if completed_section is not None:
            invented = detect_invented_ids(completed_section, expected_set)
            if invented:
                errors.append(f"invented completed IDs in report: {invented}")

    errors.extend(check_codename_leaks(report, "report"))
    if isinstance(usage, dict):
        tier_labels = usage.get("tier_labels")
        if tier_labels is not None:
            errors.extend(check_codename_leaks(json.dumps(tier_labels), "usage.tier_labels"))

    if no_tokens:
        if TOKEN_HEADING_PATTERN.search(report):
            errors.append("--no-tokens set, but report contains a token/usage/cost section heading")
        if TOKEN_METRIC_PATTERN.search(report):
            errors.append("--no-tokens set, but report contains token or cost KPI metrics")

    if no_save and ARCHIVE_CLAIM_PATTERN.search(report):
        errors.append("--no-save set, but report claims it was saved to archive or includes a Local Archive notice")

    found_takeaways, bullets = find_takeaways_bullets(report)
    if found_takeaways and len(bullets) != 3:
        errors.append(f"Takeaways section must contain exactly 3 items, found {len(bullets)}")

    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--usage", type=Path, default=None)
    parser.add_argument("--no-tokens", action="store_true")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args(argv)

    try:
        work = json.loads(args.work.read_text(encoding="utf-8"))
        report = args.report.read_text(encoding="utf-8")
        usage = json.loads(args.usage.read_text(encoding="utf-8")) if args.usage else None
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}))
        return 1

    errors = validate_weekly_report(
        work, report, usage=usage, no_tokens=args.no_tokens, no_save=args.no_save
    )
    print(json.dumps({"ok": len(errors) == 0, "errors": errors}))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
