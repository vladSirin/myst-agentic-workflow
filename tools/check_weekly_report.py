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
    raw_completed = work.get("completed")
    if not isinstance(raw_completed, list):
        return None, [], ["work.completed must be a JSON array"]
    ids = []
    errors = []
    for idx, item in enumerate(raw_completed):
        if isinstance(item, dict):
            raw = item.get("id")
            if isinstance(raw, str) and raw.strip():
                ids.append(raw.strip())
            else:
                errors.append(f"work.completed[{idx}] is missing a non-empty string 'id'")
        elif isinstance(item, str) and item.strip():
            ids.append(item.strip())
        else:
            errors.append(f"work.completed[{idx}] must be a non-empty string or object with 'id'")
    return raw_completed, ids, errors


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
    """Detect extra IDs in the completed section for PR-N, CL-N, #N, grouped/bare P4 CLs, and Git hashes."""
    extra = set()
    prefixed_expected = {eid.upper() for eid in expected_set if re.match(r"^(?:PR-\d+|CL-\d+|#\d+)$", eid, re.IGNORECASE)}
    numeric_expected = {eid for eid in expected_set if eid.isdigit()}
    hex_expected = {eid.lower() for eid in expected_set if re.match(r"^[0-9a-f]{7,40}$", eid, re.IGNORECASE)}

    # 1. Prefixed IDs (PR-10, CL-1970, and standalone #42 only when #N is collected or at item start)
    for m in re.finditer(r"(?<!\w)(?:PR-\d+|CL-\d+)(?!\w)", completed_section, re.IGNORECASE):
        token = m.group(0)
        up = token.upper()
        if up not in prefixed_expected:
            cl_num = re.match(r"^CL-(\d+)$", up)
            if not (cl_num and cl_num.group(1) in numeric_expected):
                extra.add(token)

    # Normalize Markdown links and emphasis for item-start ID checks (preserves line structure).
    norm_section = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", completed_section)
    norm_section = re.sub(r"[*_`]+", "", norm_section)

    has_hash_expected = any(e.startswith("#") for e in prefixed_expected)
    for m in re.finditer(r"(?<!\w)#(\d+)(?!\w)", norm_section):
        token = f"#{m.group(1)}"
        # Never treat "CL #1970" or "CLs #1970, #1971" as a standalone "#N" invented ID.
        before = norm_section[max(0, m.start() - 10):m.start()]
        if re.search(r"(?i)\bCLs?[ \t:-]+$", before):
            continue
        at_item_start = bool(re.search(r"(?:^|\n)[ \t]*(?:[-*+]|\|)[ \t]*$", norm_section[max(0, m.start() - 16):m.start()]))
        if has_hash_expected or at_item_start:
            if token.upper() not in prefixed_expected:
                extra.add(token)

    # 2. Singular & grouped Perforce CL references (supports optional # and backticks: CL `1971`, CLs #1970, #1971)
    for m in re.finditer(r"(?i)\bCLs?[ \t#:-]*(`?#?\d{3,}`?(?:[ \t]*,[ \t]*(?:CL[ \t#:-]*)?`?#?\d{3,}`?)*)", completed_section):
        for num in re.findall(r"\d{3,}", m.group(1)):
            if num not in numeric_expected and f"CL-{num}" not in prefixed_expected:
                extra.add(f"CL {num}")

    # 3. Leading bare numeric IDs at bullet or table-row start (never inline HTTP `404`!)
    for m in re.finditer(r"(?m)^[ \t]*(?:[-*]|\|)[ \t]*`?(\d{3,})`?[ \t]*(?::|\||[ \t][-–—])", completed_section):
        num = m.group(1)
        if num not in numeric_expected and f"CL-{num}" not in prefixed_expected:
            extra.add(num)

    # 4. Case-insensitive Git commit hashes (7-40 hex chars with at least 1 digit + 1 hex letter, or backticked/leading)
    for m in re.finditer(r"(?<![0-9a-zA-Z])([0-9a-fA-F]{7,40})(?![0-9a-zA-Z])", completed_section):
        raw = m.group(1)
        low = raw.lower()
        has_digit = any(ch.isdigit() for ch in low)
        has_alpha = any(ch.isalpha() for ch in low)
        if not (has_digit or has_alpha):
            continue
        # Require either mixed digit+hex-letter OR pure-hex token matching expected length/context
        if not (has_digit and has_alpha):
            # Still flag pure alpha hex like "deadbee" when it is a standalone 7+ hex word in a bullet/backtick
            before = completed_section[max(0, m.start() - 3):m.start()]
            if not (before.endswith("`") or re.search(r"(?:^|\n)[ \t]*(?:[-*]|\|)[ \t]*$", before) or (hex_expected and not any(low.startswith(e) or e.startswith(low) for e in hex_expected))):
                continue
        if not any(low.startswith(e) or e.startswith(low) for e in hex_expected):
            extra.add(raw)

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

    raw_completed, expected_ids, id_errors = extract_completed_ids(work)
    errors.extend(id_errors)
    raw_len = len(raw_completed) if raw_completed is not None else 0
    if len(expected_ids) != len(set(expected_ids)):
        errors.append("work.completed contains duplicate IDs")
    expected_set = set(expected_ids)

    counts = work.get("counts")
    if not isinstance(counts, dict):
        errors.append("work.counts must be an object containing 'completed' and 'completed_ids_returned'")
    else:
        for field in ("completed", "completed_ids_returned"):
            if field not in counts:
                errors.append(f"work.counts is missing required field '{field}'")
            elif type(counts[field]) is not int:
                errors.append(f"work.counts.{field} must be an integer")
            elif counts[field] != raw_len:
                errors.append(
                    f"work.counts.{field} ({counts[field]}) != len(work.completed) ({raw_len})"
                )

    completed_section = find_section_text(
        report, re.compile(r"(?im)^(#{1,6})[ \t]+.*completed.*$")
    )
    if expected_set:
        scan_text = completed_section if completed_section is not None else report
        missing = []
        for eid in sorted(expected_set):
            flags = re.IGNORECASE if re.match(r"^[0-9a-f]{7,40}$", eid, re.IGNORECASE) else 0
            if not re.search(rf"(?<![0-9a-zA-Z]){re.escape(eid)}(?![0-9a-zA-Z])", scan_text, flags):
                missing.append(eid)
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
