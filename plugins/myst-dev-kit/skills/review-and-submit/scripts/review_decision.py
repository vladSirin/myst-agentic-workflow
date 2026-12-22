"""Decide the next review action for a JSON object or array of objects.

Required: round (integer >= 1), axes (Standards and Spec verdicts).
Optional: id (echoed), round_cap (positive integer, default 3),
axis_blockers (axis to list of nonempty IDs), blocker_id (additional string),
blocking_axis (defaults to first blocked axis), evidence_status (supported
by default, unsupported or contradicted).

All flags are JSON booleans defaulting to false. author_fixed requests review,
repeated_decline and ticket_ready_for_human require human decisions, and
human_continuation permits another round at the cap. Publication checks
preflight_clean, explicit_publish_approval, approval_invalidated,
warnings_dispositioned and spec_skip_confirmed.
Optional headless_reassessment supplies axis (defaults to blocking_axis),
verdict (GREEN or BLOCKING) and flags available, same_axis,
tier_at_least_original and complete_context.

Each output contains id if supplied, action (string), next_axes (axis list),
next_round (integer or null), blockers (open IDs) and publish (boolean).
"""
import argparse
import json
from pathlib import Path
import sys


VALID_AXES = ("Standards", "Spec")
VALID_EVIDENCE = ("supported", "unsupported", "contradicted")


def _require_bool(mapping, key, default=False):
    if key in mapping:
        if type(mapping[key]) is not bool:
            raise ValueError(f"{key} must be a JSON boolean")
        return mapping[key]
    return default


def decide(state):
    if not isinstance(state, dict):
        raise ValueError("state must be a JSON object")
    round_num = state.get("round")
    round_cap = state.get("round_cap", 3)
    if type(round_num) is not int or round_num < 1:
        raise ValueError("round must be an integer >= 1")
    if type(round_cap) is not int or round_cap < 1:
        raise ValueError("round_cap must be an integer >= 1")

    axes = state.get("axes")
    if not isinstance(axes, dict):
        raise ValueError("axes must be a JSON object")
    blocker_id = state.get("blocker_id")
    if blocker_id is not None and not isinstance(blocker_id, str):
        raise ValueError("blocker_id must be a string or null")
    evidence_status = state.get("evidence_status", "supported")
    if evidence_status not in VALID_EVIDENCE:
        raise ValueError(f"evidence_status must be one of {VALID_EVIDENCE}")
    target_axis = state.get("blocking_axis")
    if target_axis is not None and target_axis not in VALID_AXES:
        raise ValueError(f"blocking_axis must be one of {VALID_AXES} or null")

    author_fixed = _require_bool(state, "author_fixed")
    repeated_decline = _require_bool(state, "repeated_decline")
    human_continuation = _require_bool(state, "human_continuation")
    preflight_clean = _require_bool(state, "preflight_clean")
    approval_invalidated = _require_bool(state, "approval_invalidated")
    explicit_publish_approval = _require_bool(state, "explicit_publish_approval")
    warnings_dispositioned = _require_bool(state, "warnings_dispositioned")
    spec_skip_confirmed = _require_bool(state, "spec_skip_confirmed")
    ticket_ready_for_human = _require_bool(state, "ticket_ready_for_human")

    axis_blockers = state.get("axis_blockers")
    if axis_blockers is None:
        axis_blockers = {}
    if not isinstance(axis_blockers, dict):
        raise ValueError("axis_blockers must be a JSON object or null")
    for ax, ids in axis_blockers.items():
        if ax not in VALID_AXES:
            raise ValueError(f"unknown blocker axis: {ax}")
        if not isinstance(ids, list) or any(not isinstance(i, str) or not i.strip() for i in ids):
            raise ValueError(f"axis_blockers.{ax} must be a list of non-empty strings")

    axes_state = {ax: str(axes.get(ax, "")).strip().upper() for ax in VALID_AXES}
    if target_axis is not None:
        axes_state[target_axis] = "BLOCKING"
    open_by_axis = {ax: list(dict.fromkeys(axis_blockers.get(ax, []))) for ax in VALID_AXES}

    def blocking_axes():
        return [ax for ax in VALID_AXES if axes_state[ax] == "BLOCKING" or open_by_axis[ax]]

    def all_blockers():
        return list(dict.fromkeys(i for ax in VALID_AXES for i in open_by_axis[ax]))

    def result(action, next_axes=(), next_round=None):
        out = {"id": state["id"]} if "id" in state else {}
        out.update(
            action=action, next_axes=list(next_axes), next_round=next_round,
            blockers=all_blockers(), publish=action == "publish",
        )
        return out

    if target_axis is None:
        target_axis = next(iter(blocking_axes()), None)
    if blocker_id is not None:
        if target_axis is None:
            raise ValueError("blocker_id requires a blocking axis")
        if blocker_id not in open_by_axis[target_axis]:
            open_by_axis[target_axis].append(blocker_id)
        axes_state[target_axis] = "BLOCKING"

    headless_blocking = False
    headless = state.get("headless_reassessment")
    if headless is not None:
        if not isinstance(headless, dict):
            raise ValueError("headless_reassessment must be a JSON object or null")
        reassess_axis = headless.get("axis")
        if reassess_axis is None:
            reassess_axis = target_axis
        elif reassess_axis not in VALID_AXES:
            raise ValueError(f"headless_reassessment.axis must be one of {VALID_AXES} or null")
        verdict = str(headless.get("verdict") or "").strip().upper()
        if reassess_axis is not None and verdict == "BLOCKING":
            axes_state[reassess_axis] = "BLOCKING"
        available = _require_bool(headless, "available")
        same_axis = _require_bool(headless, "same_axis")
        tier_at_least_original = _require_bool(headless, "tier_at_least_original")
        complete_context = _require_bool(headless, "complete_context")

    # Both review paths share these gates before any blocker can be cleared.
    blocked = blocking_axes()
    if blocked:
        if repeated_decline or (round_num >= round_cap and not human_continuation):
            return result("human_decision")
        if evidence_status in ("unsupported", "contradicted"):
            ev_axes = [target_axis] if target_axis in blocked else blocked
            if headless is not None:
                ev_axes = [reassess_axis]
            return result("request_evidence", ev_axes, round_num + 1)

        if headless is not None:
            eligible = available and same_axis and tier_at_least_original and complete_context
            if not eligible or verdict not in ("GREEN", "BLOCKING"):
                return result("pending_reassessment")
            if verdict == "GREEN":
                axes_state[reassess_axis] = "GREEN"
                open_by_axis[reassess_axis] = []
                blocked = blocking_axes()
            elif verdict == "BLOCKING":
                headless_blocking = True

        if blocked:
            action = "re_review" if author_fixed and not headless_blocking else "fix"
            return result(action, blocked, round_num + 1)

    if ticket_ready_for_human:
        return result("human_decision")
    std_ok = axes_state["Standards"] == "GREEN" or (
        axes_state["Standards"] == "WARNING" and warnings_dispositioned
    )
    spec_ok = (
        axes_state["Spec"] == "GREEN"
        or (axes_state["Spec"] == "WARNING" and warnings_dispositioned)
        or (axes_state["Spec"] == "SKIPPED" and spec_skip_confirmed)
    )
    if std_ok and spec_ok and preflight_clean and explicit_publish_approval and not approval_invalidated:
        return result("publish")
    return result("stop_for_approval")


def _invalid_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input", type=Path, required=True, help="JSON state object or array file")
    parser.add_argument("--output", type=Path, help="Optional JSON output file (default stdout)")
    args = parser.parse_args(argv)
    try:
        raw = json.loads(args.input.read_text(encoding="utf-8"), parse_constant=_invalid_constant)
        out = [decide(item) for item in raw] if isinstance(raw, list) else decide(raw)
        text = json.dumps(out, indent=2) + "\n"
        if args.output:
            args.output.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
