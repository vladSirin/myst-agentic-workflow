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
    r"(?i)(?:\b(?:ticket|issue):[ \t]*\S|\bworkflow:[ \t]*skipped\b|\bworkflow-skip\b|\bno[ \t]+ticket\b|(?:\bfixes[ \t]+)?#\d+\b)"
)
COMBINED_REVIEW_PATTERN = re.compile(r"(?im)^[ \t]*[-*][ \t]*review[ \t]*:[ \t]*standards\b.*\bspec\b")
AXIS_LINE_PATTERN = {
    "Standards": re.compile(r"(?m)^Standards:[ \t]*(\S.*)$"),
    "Spec": re.compile(r"(?m)^Spec:[ \t]*(\S.*)$"),
}
AXIS_ANY_LINE = {
    "Standards": re.compile(r"(?m)^Standards:"),
    "Spec": re.compile(r"(?m)^Spec:"),
}
VERDICT_TOKEN_PATTERN = re.compile(
    r"^(NOT[ \t]+REVIEWED|GREEN|WARNING|BLOCKING|SKIPPED|FAIL|FAILED|PENDING|UNKNOWN)\b",
    re.IGNORECASE,
)
DISPOSITION_PATTERN = re.compile(r"(?i)\b(?:ACCEPTED|DEFERRED|RESOLVED|FIXED|WAIVED)\b")
NEGATION_OR_UNRESOLVED_PATTERN = re.compile(
    r"(?i)\b(?:not(?:\s+yet)?|never|pending|unresolved|unaccepted|needs\s+review)\b"
)
FINDING_ID_TOKEN = re.compile(r"\b[A-Z]+\d+\b")
TITLE_TAG_PATTERN = re.compile(r"^\[[^\]]+\]\[[^\]]+\][ \t]*\S")
H2_PATTERN = re.compile(r"(?m)^##[ \t]+(.+?)[ \t]*$")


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


def parse_verdict_token(value):
    m = VERDICT_TOKEN_PATTERN.match(value.strip())
    if not m:
        return None
    return re.sub(r"[ \t]+", " ", m.group(1).upper())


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
    if "Evidence" in sections:
        if COMBINED_REVIEW_PATTERN.search(evidence_text):
            errors.append("combined '- Review: Standards ...; Spec ...' line is prohibited; use column-zero 'Standards:' and 'Spec:' lines")

        for axis in ("Standards", "Spec"):
            raw_matches = list(AXIS_ANY_LINE[axis].finditer(evidence_text))
            val_matches = list(AXIS_LINE_PATTERN[axis].finditer(evidence_text))
            if len(raw_matches) == 0:
                errors.append(f"missing column-zero unbulleted '{axis}:' line inside '## Evidence'")
            elif len(raw_matches) > 1:
                errors.append(f"duplicate '{axis}:' line inside '## Evidence' (expected exactly 1, got {len(raw_matches)})")
            elif len(val_matches) == 0:
                errors.append(f"'{axis}:' line inside '## Evidence' must have a nonblank verdict on the same line")

        # Never treat the mandatory Spec:/Standards: verdict lines as a ticket/source pointer.
        non_verdict_evidence = "\n".join(
            ln for ln in evidence_text.splitlines()
            if not re.match(r"^(?:Standards|Spec):", ln)
        )
        summary_text = sections.get("Summary", "")
        if not TICKET_PATTERN.search(summary_text) and not TICKET_PATTERN.search(non_verdict_evidence):
            errors.append("missing ticket/issue pointer or explicit workflow-skip note")

    if vcs == "p4":
        risk_text = sections.get("Submit Risk", "")
        for key in ("Reversibility", "Impact"):
            if not re.search(rf"(?i)\b{key}\b", risk_text):
                errors.append(f"p4 '## Submit Risk' must cover '{key}'")
    else:
        danger_text = sections.get("Merge Danger", "")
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
        matches = list(AXIS_LINE_PATTERN[axis].finditer(evidence_text))
        if len(matches) != 1:
            continue
        reported = matches[0].group(1).strip()
        rep_token = parse_verdict_token(reported)
        expected_verdict = axes.get(axis)

        if rep_token is None:
            errors.append(f"{axis} verdict '{reported}' must start with a recognized verdict token")
            continue

        if expected_verdict:
            exp_token = parse_verdict_token(str(expected_verdict)) or str(expected_verdict).upper()
            if exp_token == "GREEN" and (open_blockers or pin_stale):
                if rep_token == "GREEN":
                    reason = "open blockers" if open_blockers else "stale pin"
                    errors.append(f"{axis} cannot claim GREEN while ledger has {reason}")
            elif rep_token != exp_token:
                errors.append(f"{axis} verdict mismatch: ledger has {expected_verdict!r}, body reports {rep_token!r}")
        elif (open_blockers or pin_stale) and rep_token == "GREEN":
            reason = "open blockers" if open_blockers else "stale pin"
            errors.append(f"{axis} cannot claim GREEN while ledger has {reason}")

    if open_blockers:
        for blocker in open_blockers:
            b_id = str(blocker)
            if b_id and b_id not in body:
                errors.append(f"open blocker '{b_id}' from ledger is not disclosed in description")

    all_fids = [
        str(f.get("id") if isinstance(f, dict) else f)
        for f in remaining_findings
        if (f.get("id") if isinstance(f, dict) else f)
    ]
    body_lines = body.splitlines()
    for fid in all_fids:
        id_re = re.compile(rf"\b{re.escape(fid)}\b")
        other_fids = [o for o in all_fids if o != fid]
        other_re = (
            re.compile(r"\b(?:" + "|".join(re.escape(o) for o in sorted(other_fids, key=len, reverse=True)) + r")\b")
            if other_fids else None
        )
        matching_clauses = []
        for ln in body_lines:
            if not id_re.search(ln):
                continue
            for clause in re.split(r"[,;|]", ln):
                m = id_re.search(clause)
                if not m:
                    continue
                left = 0
                right = len(clause)
                if other_re:
                    for om in other_re.finditer(clause):
                        if om.end() <= m.start():
                            left = max(left, om.end())
                        elif om.start() >= m.end():
                            right = min(right, om.start())
                scoped = clause[left:right]
                matching_clauses.append(scoped)
        if not matching_clauses:
            errors.append(f"remaining finding '{fid}' from ledger is not dispositioned in description")
        else:
            has_affirmative = any(
                DISPOSITION_PATTERN.search(cl) and not NEGATION_OR_UNRESOLVED_PATTERN.search(cl)
                for cl in matching_clauses
            )
            if not has_affirmative:
                errors.append(
                    f"remaining finding '{fid}' appears in description without an affirmative ACCEPTED/DEFERRED disposition"
                )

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
