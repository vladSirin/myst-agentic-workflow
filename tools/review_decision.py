"""Deterministic review-protocol state machine.

Computes the next review/publication decision purely from structured state fields.
Contains zero hardcoded fixture IDs and never imports test oracles.

Input JSON (single object or array of objects):
  id                         optional string echoed in output
  round                      int >= 1 (preserved across chat resets/renames)
  round_cap                  int >= 1 (default: 3)
  axes                       {"Standards": verdict, "Spec": verdict}
  blocking_axis              "Standards" | "Spec" | null (inferred from axes if omitted)
  blocker_id                 string | null
  evidence_status            "supported" | "unsupported" | "contradicted" (default: "supported")
  author_fixed               bool (default: false)
  repeated_decline           bool (default: false)
  human_continuation         bool (default: false)
  headless_reassessment      null or {
                               "available": bool,
                               "same_axis": bool,
                               "tier_at_least_original": bool,
                               "complete_context": bool,
                               "verdict": "GREEN" | "BLOCKING" | null
                             }
  preflight_clean            bool (default: true)
  explicit_publish_approval  bool (default: false; must be explicit post-fix/post-preflight)
  ticket_ready_for_human     bool (default: false)

Output JSON:
  {"id": ..., "action": str, "next_axes": [str], "next_round": int|null,
   "blockers": [str], "publish": bool}
"""
import argparse
import json
from pathlib import Path
import sys


VALID_AXES = ("Standards", "Spec")
VALID_EVIDENCE = ("supported", "unsupported", "contradicted")


def _infer_blocking_axis(axes, explicit_axis):
    if explicit_axis is not None:
        if explicit_axis not in VALID_AXES:
            raise ValueError(f"blocking_axis must be one of {VALID_AXES}, got {explicit_axis!r}")
        return explicit_axis
    for axis in VALID_AXES:
        if str(axes.get(axis, "")).upper() == "BLOCKING":
            return axis
    return None


def _result(case_id, action, next_axes, next_round, blockers, publish):
    out = {}
    if case_id is not None:
        out["id"] = case_id
    out["action"] = action
    out["next_axes"] = list(next_axes)
    out["next_round"] = next_round
    out["blockers"] = list(blockers)
    out["publish"] = bool(publish)
    return out


def decide(state):
    """Evaluate a single structured review state and return the next protocol decision."""
    if not isinstance(state, dict):
        raise ValueError("state must be a JSON object")

    case_id = state.get("id")
    round_num = state.get("round")
    if type(round_num) is not int or round_num < 1:
        raise ValueError("round must be an integer >= 1")

    round_cap = state.get("round_cap", 3)
    if type(round_cap) is not int or round_cap < 1:
        raise ValueError("round_cap must be an integer >= 1")

    axes = state.get("axes")
    if not isinstance(axes, dict):
        raise ValueError("axes must be a JSON object")

    blocker_id = state.get("blocker_id")
    if blocker_id is not None and not isinstance(blocker_id, str):
        raise ValueError("blocker_id must be a string or null")

    blocking_axis = _infer_blocking_axis(axes, state.get("blocking_axis"))
    evidence_status = state.get("evidence_status", "supported")
    if evidence_status not in VALID_EVIDENCE:
        raise ValueError(f"evidence_status must be one of {VALID_EVIDENCE}, got {evidence_status!r}")

    author_fixed = bool(state.get("author_fixed", False))
    repeated_decline = bool(state.get("repeated_decline", False))
    human_continuation = bool(state.get("human_continuation", False))
    headless = state.get("headless_reassessment")
    preflight_clean = bool(state.get("preflight_clean", True))
    explicit_publish = bool(state.get("explicit_publish_approval", False))
    ready_for_human = bool(state.get("ticket_ready_for_human", False))

    has_blocker = blocker_id is not None or blocking_axis is not None
    blockers = [blocker_id] if blocker_id is not None else []

    if has_blocker:
        if blocking_axis is None:
            raise ValueError("blocking_axis is required (or mark an axis BLOCKING) when blocker_id is set")

        # 1. Unsupported or contradicted blocker cannot drive a fix or clear itself.
        if evidence_status in ("unsupported", "contradicted"):
            return _result(case_id, "request_evidence", [blocking_axis], round_num + 1, blockers, False)

        # 2. Stateless headless reassessment when original reviewer cannot be resumed.
        if headless is not None:
            if not isinstance(headless, dict):
                raise ValueError("headless_reassessment must be a JSON object or null")
            if round_num >= round_cap and not human_continuation:
                return _result(case_id, "human_decision", [], None, blockers, False)

            eligible = (
                bool(headless.get("available", False))
                and bool(headless.get("same_axis", False))
                and bool(headless.get("tier_at_least_original", False))
                and bool(headless.get("complete_context", False))
            )
            verdict = str(headless.get("verdict") or "").upper()
            if eligible and verdict == "GREEN":
                # Blocker cleared by conforming replacement; fall through to green/approval check.
                axes = {**axes, blocking_axis: "GREEN"}
                blockers = []
            else:
                return _result(case_id, "pending_reassessment", [], None, blockers, False)
        else:
            # 3. Non-headless open supported blocker.
            if repeated_decline:
                return _result(case_id, "human_decision", [], None, blockers, False)
            if round_num >= round_cap:
                if human_continuation:
                    return _result(case_id, "fix", [blocking_axis], round_num + 1, blockers, False)
                return _result(case_id, "human_decision", [], None, blockers, False)
            if author_fixed:
                return _result(case_id, "re_review", [blocking_axis], round_num + 1, blockers, False)
            return _result(case_id, "fix", [blocking_axis], round_num + 1, blockers, False)

    # 4. No open blockers.
    if ready_for_human:
        return _result(case_id, "human_decision", [], None, [], False)

    all_green = all(str(axes.get(ax, "")).upper() == "GREEN" for ax in VALID_AXES)
    if all_green and preflight_clean and explicit_publish:
        return _result(case_id, "publish", [], None, [], True)

    return _result(case_id, "stop_for_approval", [], None, [], False)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input", type=Path, required=True, help="JSON file (single state object or array)")
    parser.add_argument("--output", type=Path, default=None, help="Optional output JSON file (default: stdout)")
    args = parser.parse_args(argv)

    try:
        raw = json.loads(args.input.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            out = [decide(item) for item in raw]
        elif isinstance(raw, dict):
            out = decide(raw)
        else:
            raise ValueError("input JSON must be an object or array of objects")
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1

    text = json.dumps(out, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
