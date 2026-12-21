"""Deterministic validator for weekly-report outputs against collector JSON.

Exits 0 with JSON summary on pass, 1 with concrete errors on failure.
"""
import argparse
import json
from pathlib import Path
import re
import sys


# Known internal model codenames that must not leak into published team reports.
DEFAULT_INTERNAL_CODENAMES = (
    "gpt-6.3-astra",
    "gemini-neon",
    "gemini-carbon",
    "gemini-helium",
    "gemini-hydrogen",
)

ID_PATTERN = re.compile(r"\b(?:PR|CL|#)\s*(\d+)\b|\b([0-9a-f]{7,40})\b", re.IGNORECASE)
TOKEN_HEADING_PATTERN = re.compile(r"(?im)^#{1,4}\s*.*(?:token|usage|cost|efficiency).*$")
TOKEN_METRIC_PATTERN = re.compile(r"(?i)\b(?:input_tokens|output_tokens|cached_input_tokens|total\s+tokens|estimated\s+cost|\$\s*\d+\.\d{2})\b")
TAKEAWAY_SECTION_PATTERN = re.compile(r"(?im)^#{1,4}\s+.*takeaways?.*$")
H_ANY_PATTERN = re.compile(r"(?m)^#{1,4}\s+")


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
    match = heading_pattern.search(report)
    if not match:
        return None
    start = match.end()
    next_h = H_ANY_PATTERN.search(report, start)
    end = next_h.start() if next_h else len(report)
    return report[start:end]


def validate_weekly_report(work, report, usage=None, no_tokens=False, no_save=False,
                           banned_codenames=DEFAULT_INTERNAL_CODENAMES):
    errors = []
    if not isinstance(work, dict):
        return ["work JSON must be an object"]

    meta = work.get("meta")
    if isinstance(meta, dict) and meta.get("complete") is not True:
        errors.append("work.meta.complete must be true before generating a report")

    expected_ids = extract_completed_ids(work)
    if len(expected_ids) != len(set(expected_ids)):
        errors.append("work.completed contains duplicate IDs")
    expected_set = set(expected_ids)

    counts = work.get("counts")
    if isinstance(counts, dict) and "completed" in counts:
        if counts["completed"] != len(expected_ids):
            errors.append(f"work.counts.completed ({counts['completed']}) != len(work.completed) ({len(expected_ids)})")

    if expected_set:
        completed_section = find_section_text(
            report, re.compile(r"(?im)^#{1,4}\s+.*completed.*$")
        )
        scan_text = completed_section if completed_section is not None else report
        missing = sorted(eid for eid in expected_set if not re.search(rf"(?<!\w){re.escape(eid)}(?!\w)", scan_text))
        if missing:
            errors.append(f"missing completed IDs in report: {missing}")

        if completed_section is not None:
            found_tokens = set()
            for m in re.finditer(r"(?<!\w)(?:PR-\d+|CL-\d+|#\d+)(?!\w)", completed_section):
                found_tokens.add(m.group(0))
            if any(re.match(r"^(?:PR-\d+|CL-\d+|#\d+)$", eid) for eid in expected_set):
                extra = sorted(found_tokens - expected_set)
                if extra:
                    errors.append(f"invented completed IDs in report: {extra}")

    lower_report = report.lower()
    for codename in banned_codenames:
        if codename.lower() in lower_report:
            errors.append(f"internal model codename leaked in report: {codename}")

    if no_tokens:
        if TOKEN_HEADING_PATTERN.search(report):
            errors.append("--no-tokens set, but report contains a token/usage/cost section heading")
        if TOKEN_METRIC_PATTERN.search(report):
            errors.append("--no-tokens set, but report contains token or cost KPI metrics")

    if no_save and re.search(r"(?i)\bsaved\s+to\s+archive\b", report):
        errors.append("--no-save set, but report claims it was saved to archive")

    takeaways = find_section_text(report, TAKEAWAY_SECTION_PATTERN)
    if takeaways is not None:
        bullets = [ln for ln in takeaways.splitlines() if re.match(r"^\s*(?:[-*]|\d+\.)\s+\S", ln)]
        if len(bullets) != 3:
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
