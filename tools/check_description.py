"""Deterministic validator for Git PR and Perforce CL descriptions.

Enforces formatting and evidence structure rules independently of LLM prose.
Exits 0 with JSON summary on pass, 1 with concrete errors on failure.
"""
import argparse
import json
from pathlib import Path
import re
import sys


REQUIRED_HEADINGS = {
    "git": ["Summary", "Evidence", "Merge Danger"],
    "p4": ["Summary", "Evidence", "Submit Risk"],
}

TICKET_PATTERN = re.compile(
    r"(?i)(?:(?:\bticket|\bissue|\bspec):|(?:\bfixes\s+)?#\d+\b|\bworkflow-skip\b|\bno\s+ticket\b)"
)
COMBINED_REVIEW_PATTERN = re.compile(r"(?im)^\s*[-*]\s*review\s*:\s*standards\b.*\bspec\b")
AXIS_LINE_PATTERN = {
    "Standards": re.compile(r"(?m)^Standards:\s*(.+)$"),
    "Spec": re.compile(r"(?m)^Spec:\s*(.+)$"),
}
TITLE_TAG_PATTERN = re.compile(r"^\[[^\]]+\]\[[^\]]+\]\s*\S")
H2_PATTERN = re.compile(r"(?m)^##\s+(.+?)\s*$")
NON_GREEN_VERDICTS = ("BLOCKING", "WARNING", "FAIL", "FAILED", "PENDING", "NOT REVIEWED", "UNKNOWN")


def split_sections(body):
    """Return (heading_list, {heading: content}) for level-2 Markdown headings."""
    matches = list(H2_PATTERN.finditer(body))
    headings = [m.group(1).strip() for m in matches]
    sections = {}
    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        name = m.group(1).strip()
        if name not in sections:
            sections[name] = body[start:end]
    return headings, sections


def validate_description(vcs, body, ledger=None):
    errors = []
    if vcs not in REQUIRED_HEADINGS:
        return [f"unsupported vcs: {vcs}"]

    if not body or not body.strip():
        return ["description body is empty"]

    lines = body.splitlines()
    first_non_empty = next((ln for ln in lines if ln.strip()), "")

    if vcs == "p4":
        try:
            body.encode("ascii")
        except UnicodeEncodeError as exc:
            errors.append(f"p4 description must be pure ASCII (offset {exc.start})")
        if not TITLE_TAG_PATTERN.match(first_non_empty):
            errors.append("p4 title line must start with two bracketed tags: [Tag1][Tag2] <summary>")

    headings, sections = split_sections(body)
    expected = REQUIRED_HEADINGS[vcs]

    if "Review" in headings:
        errors.append("standalone '## Review' heading is prohibited; place verdicts inside '## Evidence'")

    seen = set()
    for h in headings:
        if h in seen:
            errors.append(f"duplicate level-2 heading: ## {h}")
        seen.add(h)

    if headings != expected:
        errors.append(f"headings must be exactly {expected} in order, got {headings}")

    evidence_text = sections.get("Evidence", "")
    if evidence_text:
        if COMBINED_REVIEW_PATTERN.search(evidence_text):
            errors.append("combined '- Review: Standards ...; Spec ...' line is prohibited; use column-zero 'Standards:' and 'Spec:' lines")

        for axis, pattern in AXIS_LINE_PATTERN.items():
            if not pattern.search(evidence_text):
                errors.append(f"missing column-zero unbulleted '{axis}:' line inside '## Evidence'")

        if not TICKET_PATTERN.search(evidence_text) and not TICKET_PATTERN.search(sections.get("Summary", "")):
            errors.append("missing ticket/issue pointer or explicit workflow-skip note")

    if vcs == "p4":
        risk_text = sections.get("Submit Risk", "")
        if risk_text:
            for key in ("Reversibility", "Impact"):
                if not re.search(rf"(?i)\b{key}\b", risk_text):
                    errors.append(f"p4 '## Submit Risk' must cover '{key}'")
    else:
        danger_text = sections.get("Merge Danger", "")
        if danger_text:
            for key in ("Door", "Blast Radius"):
                if not re.search(rf"(?i)\b{key}\b", danger_text):
                    errors.append(f"git '## Merge Danger' must cover '{key}'")

    if ledger is not None:
        errors.extend(validate_against_ledger(body, evidence_text, ledger))

    return errors


def validate_against_ledger(body, evidence_text, ledger):
    errors = []
    if not isinstance(ledger, dict):
        return ["ledger must be a JSON object"]

    axes = ledger.get("axes") or {}
    open_blockers = ledger.get("open_blockers") or []
    pin_stale = bool(ledger.get("pin_stale", False))
    remaining_findings = ledger.get("remaining_findings") or []

    for axis in ("Standards", "Spec"):
        match = AXIS_LINE_PATTERN[axis].search(evidence_text)
        if not match:
            continue
        reported = match.group(1).strip()
        upper_reported = reported.upper()
        expected_verdict = axes.get(axis)
        if expected_verdict:
            exp_upper = str(expected_verdict).upper()
            if exp_upper == "GREEN" and (open_blockers or pin_stale):
                if "GREEN" in upper_reported:
                    reason = "open blockers" if open_blockers else "stale pin"
                    errors.append(f"{axis} cannot claim GREEN while ledger has {reason}")
            elif exp_upper not in upper_reported:
                errors.append(f"{axis} verdict mismatch: ledger has {expected_verdict!r}, body reports {reported!r}")
            if exp_upper != "GREEN" and re.search(r"\bGREEN\b", upper_reported):
                errors.append(f"{axis} cannot claim GREEN when ledger verdict is {expected_verdict!r}")
        elif (open_blockers or pin_stale) and re.search(r"\bGREEN\b", upper_reported):
            reason = "open blockers" if open_blockers else "stale pin"
            errors.append(f"{axis} cannot claim GREEN while ledger has {reason}")

    if open_blockers:
        for blocker in open_blockers:
            b_id = str(blocker)
            if b_id and b_id not in body:
                errors.append(f"open blocker '{b_id}' from ledger is not disclosed in description")

    for finding in remaining_findings:
        fid = finding.get("id") if isinstance(finding, dict) else str(finding)
        if fid and not re.search(rf"\b{re.escape(str(fid))}\b", body):
            errors.append(f"remaining finding '{fid}' from ledger is not dispositioned in description")

    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vcs", choices=("git", "p4"), required=True)
    parser.add_argument("--body", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        body = args.body.read_text(encoding="utf-8")
        ledger = json.loads(args.ledger.read_text(encoding="utf-8")) if args.ledger else None
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "vcs": args.vcs, "errors": [str(exc)]}))
        return 1

    errors = validate_description(args.vcs, body, ledger=ledger)
    result = {"ok": len(errors) == 0, "vcs": args.vcs, "errors": errors}
    print(json.dumps(result))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
