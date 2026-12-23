"""HUST 2026 ĐRL Engine & Smart Recommendation Solver.

Implements:
- 5-group cap accounting (Thông tư 40/2026/TT-BGDĐT)
- Strict marginal-gain filtering respecting `count_pending_as_owned`
- Ranking by effective gain, multi-criteria combo count, and deadline urgency
- Deterministic minimum-activity optimal target planner (exact branch-and-bound
  for tractable candidate sets, greedy fallback for larger pools)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class GroupScore:
    id: str
    code: str
    name: str
    short_name: str
    max_points: float
    earned_points: float
    pending_points: float
    effective_current: float
    remaining_cap: float
    sort_order: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "short_name": self.short_name,
            "max_points": round(self.max_points, 2),
            "earned_points": round(self.earned_points, 2),
            "pending_points": round(self.pending_points, 2),
            "effective_current": round(self.effective_current, 2),
            "remaining_cap": round(self.remaining_cap, 2),
            "is_maxed": self.remaining_cap <= 0,
            "is_group_full": self.remaining_cap <= 0,
            "sort_order": self.sort_order,
        }


def compute_group_summary(
    groups: list[dict[str, Any]],
    criteria: list[dict[str, Any]],
    count_pending_as_owned: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    earned_by_group: dict[str, float] = {g["id"]: 0.0 for g in groups}
    pending_by_group: dict[str, float] = {g["id"]: 0.0 for g in groups}

    for c in criteria:
        gid = c["group_id"]
        if gid not in earned_by_group:
            continue
        pts = float(c.get("points", 0.0))
        st = c.get("status", "MISSING")
        if st == "EARNED":
            earned_by_group[gid] += pts
        elif st == "PENDING":
            pending_by_group[gid] += pts

    group_summaries: list[dict[str, Any]] = []
    total_earned = 0.0
    total_pending = 0.0
    total_effective = 0.0
    total_max = 0.0

    for g in sorted(groups, key=lambda x: (int(x.get("sort_order", 0)), x["id"])):
        gid = g["id"]
        cap = float(g["max_points"])
        raw_earned = earned_by_group.get(gid, 0.0)
        raw_pending = pending_by_group.get(gid, 0.0)
        earned_capped = min(cap, raw_earned)
        current_raw = raw_earned + (raw_pending if count_pending_as_owned else 0.0)
        effective_current = min(cap, current_raw)
        remaining_cap = max(0.0, cap - effective_current)

        gs = GroupScore(
            id=gid,
            code=g.get("code", gid),
            name=g["name"],
            short_name=g.get("short_name", g["name"]),
            max_points=cap,
            earned_points=earned_capped,
            pending_points=min(max(0.0, cap - earned_capped), raw_pending),
            effective_current=effective_current,
            remaining_cap=remaining_cap,
            sort_order=int(g.get("sort_order", 0)),
        )
        group_summaries.append(gs.to_dict())
        total_earned += earned_capped
        total_pending += gs.pending_points
        total_effective += effective_current
        total_max += cap

    totals = {
        "max_points": round(total_max, 2),
        "earned_points": round(total_earned, 2),
        "pending_points": round(total_pending, 2),
        "current_score": round(total_effective, 2),
        "remaining_headroom": round(max(0.0, total_max - total_effective), 2),
        "classification": classify_score(total_effective),
    }
    return group_summaries, totals


def classify_score(score: float) -> str:
    if score >= 90:
        return "Xuất sắc"
    if score >= 80:
        return "Tốt"
    if score >= 65:
        return "Khá"
    if score >= 50:
        return "Trung bình"
    if score >= 35:
        return "Yếu"
    return "Kém"


def _deadline_sort_key(deadline: str) -> float:
    if not deadline:
        return float("inf")
    try:
        dt = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return float("inf")


def evaluate_activity(
    activity: dict[str, Any],
    groups: list[dict[str, Any]],
    criteria: list[dict[str, Any]],
    count_pending_as_owned: bool = True,
    *,
    group_summaries: list[dict[str, Any]] | None = None,
    totals: dict[str, float] | None = None,
) -> dict[str, Any]:
    if group_summaries is None or totals is None:
        group_summaries, totals = compute_group_summary(groups, criteria, count_pending_as_owned)

    group_map = {g["id"]: g for g in group_summaries}
    crit_map = {c["id"]: c for c in criteria}

    excluded_statuses = {"EARNED", "PENDING"} if count_pending_as_owned else {"EARNED"}
    raw_criteria_ids = activity.get("criteria_ids") or []

    missing_by_group: dict[str, list[dict[str, Any]]] = {}
    owned_criteria: list[dict[str, Any]] = []
    capped_criteria: list[dict[str, Any]] = []

    for cid in dict.fromkeys(raw_criteria_ids):
        crit = crit_map.get(cid)
        if not crit:
            continue
        gid = crit["group_id"]
        ginfo = group_map.get(gid)
        if not ginfo:
            continue
        status = crit.get("status", "MISSING")
        entry = {
            "id": crit["id"],
            "code": crit.get("code", crit["id"]),
            "group_id": gid,
            "name": crit["name"],
            "points": float(crit["points"]),
            "status": status,
        }
        if status in excluded_statuses:
            owned_criteria.append(entry)
        elif ginfo["remaining_cap"] <= 0:
            capped_criteria.append(entry)
        else:
            missing_by_group.setdefault(gid, []).append(entry)

    effective_gain = 0.0
    group_breakdown: list[dict[str, Any]] = []
    missing_unlocked: list[dict[str, Any]] = []

    for gid, clist in sorted(missing_by_group.items()):
        ginfo = group_map[gid]
        raw_sum = sum(item["points"] for item in clist)
        gained = min(ginfo["remaining_cap"], raw_sum)
        effective_gain += gained
        group_breakdown.append(
            {
                "group_id": gid,
                "group_code": ginfo["code"],
                "group_short_name": ginfo["short_name"],
                "raw_points": round(raw_sum, 2),
                "remaining_cap": round(ginfo["remaining_cap"], 2),
                "effective_gain": round(gained, 2),
                "capped": raw_sum > ginfo["remaining_cap"],
            }
        )
        missing_unlocked.extend(clist)

    effective_gain = round(effective_gain, 2)
    current_score = totals["current_score"]
    projected_total = round(min(totals["max_points"], current_score + effective_gain), 2)
    is_closed = str(activity.get("status", "OPEN")).upper() in ("CLOSED", "ENDED", "PAST")

    if is_closed:
        gain_status = "closed"
        filter_reason = "Đã hết hạn đăng ký"
    elif effective_gain > 0:
        gain_status = "recommended"
        filter_reason = ""
    else:
        gain_status = "no_gain"
        if capped_criteria and not owned_criteria:
            names = ", ".join(sorted({c["group_id"] for c in capped_criteria}))
            filter_reason = f"Chạm trần nhóm {names}"
        elif owned_criteria and not capped_criteria:
            has_pending = any(c["status"] == "PENDING" for c in owned_criteria)
            filter_reason = "Đang chờ duyệt tiêu chí" if has_pending else "Đã có đủ tiêu chí"
        elif owned_criteria and capped_criteria:
            filter_reason = "Đã có tiêu chí / Chạm trần nhóm"
        else:
            filter_reason = "Không gắn tiêu chí thiếu"

    return {
        **activity,
        "effective_gain": effective_gain,
        "projected_total": projected_total,
        "missing_criteria": missing_unlocked,
        "missing_count": len(missing_unlocked),
        "group_breakdown": group_breakdown,
        "owned_criteria": owned_criteria,
        "capped_criteria": capped_criteria,
        "gain_status": gain_status,
        "is_hidden_by_default": effective_gain <= 0 or is_closed,
        "filter_reason": filter_reason,
    }


def evaluate_and_rank_activities(
    groups: list[dict[str, Any]],
    criteria: list[dict[str, Any]],
    activities: list[dict[str, Any]],
    count_pending_as_owned: bool = True,
    *,
    include_zero_gain: bool = False,
    group_filter: str | None = None,
    criterion_filter: str | None = None,
    combo_only: bool = False,
    urgent_only: bool = False,
    exclude_ids: set[str] | None = None,
) -> dict[str, Any]:
    group_summaries, totals = compute_group_summary(groups, criteria, count_pending_as_owned)
    excluded = exclude_ids or set()
    evaluated = [
        evaluate_activity(
            act,
            groups,
            criteria,
            count_pending_as_owned,
            group_summaries=group_summaries,
            totals=totals,
        )
        for act in activities
        if str(act.get("id")) not in excluded
    ]

    # Count open activities that satisfy each missing criterion
    open_count_by_criterion: dict[str, int] = {}
    for ev in evaluated:
        if ev.get("status", "OPEN").upper() in ("CLOSED", "ENDED", "PAST"):
            continue
        for mc in ev["missing_criteria"]:
            open_count_by_criterion[mc["id"]] = open_count_by_criterion.get(mc["id"], 0) + 1

    visible: list[dict[str, Any]] = []
    hidden_count = 0
    for ev in evaluated:
        if ev["is_hidden_by_default"]:
            hidden_count += 1
            if not include_zero_gain:
                continue

        if group_filter:
            in_group = any(c["group_id"] == group_filter for c in ev["missing_criteria"]) or (
                include_zero_gain
                and any(
                    c["group_id"] == group_filter
                    for c in (ev["owned_criteria"] + ev["capped_criteria"])
                )
            )
            if not in_group:
                continue

        if criterion_filter:
            all_ids = set(ev.get("criteria_ids") or [])
            if criterion_filter not in all_ids:
                continue

        if combo_only and ev["missing_count"] < 2:
            continue

        if urgent_only:
            dl = _deadline_sort_key(ev.get("deadline", ""))
            now_ts = datetime.now(timezone.utc).timestamp()
            slots_rem = ev.get("slots_remaining")
            is_soon = (dl - now_ts) <= 3 * 86400 if dl != float("inf") else False
            is_low_slots = slots_rem is not None and slots_rem <= 20
            if not (is_soon or is_low_slots):
                continue

        visible.append(ev)

    # Sort: highest effective_gain -> more missing criteria unlocked -> earliest deadline
    visible.sort(
        key=lambda x: (
            -float(x["effective_gain"]),
            -int(x["missing_count"]),
            _deadline_sort_key(x.get("deadline", "")),
            x.get("title", ""),
        )
    )

    return {
        "groups": group_summaries,
        "totals": totals,
        "activities": visible,
        "hidden_count": hidden_count,
        "total_activities": len(evaluated),
        "open_count_by_criterion": open_count_by_criterion,
    }


def compute_completed_flags(
    groups: list[dict[str, Any]],
    criteria: list[dict[str, Any]],
    count_pending_as_owned: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Enrich groups & criteria with is_group_full / is_criterion_full + completed_summary."""
    group_summaries, totals = compute_group_summary(groups, criteria, count_pending_as_owned)
    group_full_map = {g["id"]: bool(g["is_group_full"]) for g in group_summaries}

    enriched_criteria: list[dict[str, Any]] = []
    full_criteria_count = 0
    for c in criteria:
        st = c.get("status", "MISSING")
        is_crit_full = st == "EARNED" or (count_pending_as_owned and st == "PENDING")
        if is_crit_full:
            full_criteria_count += 1
        enriched_criteria.append(
            {
                **c,
                "is_criterion_full": is_crit_full,
                "is_parent_group_full": group_full_map.get(c["group_id"], False),
            }
        )

    full_groups = [g for g in group_summaries if g["is_group_full"]]
    completed_summary = {
        "full_groups_count": len(full_groups),
        "full_groups_labels": [
            f"{g['code']}: {g['effective_current']:g}/{g['max_points']:g}" for g in full_groups
        ],
        "full_criteria_count": full_criteria_count,
        "all_groups_full": len(group_summaries) > 0 and len(full_groups) == len(group_summaries),
    }
    return group_summaries, totals, enriched_criteria, completed_summary


def _score_subset(
    subset_indices: list[int],
    candidate_gains: list[dict[str, dict[str, float]]],
    remaining_caps: dict[str, float],
) -> tuple[float, dict[str, float]]:
    """Compute exact total gain and per-group gain taking group caps and shared criteria into account."""
    unlocked_by_group: dict[str, dict[str, float]] = {}
    for idx in subset_indices:
        for gid, crit_pts in candidate_gains[idx].items():
            gdict = unlocked_by_group.setdefault(gid, {})
            for cid, pts in crit_pts.items():
                if cid not in gdict:
                    gdict[cid] = pts

    per_group_gain: dict[str, float] = {}
    total_gain = 0.0
    for gid, cap in remaining_caps.items():
        raw = sum(unlocked_by_group.get(gid, {}).values())
        gained = min(cap, raw)
        per_group_gain[gid] = round(gained, 2)
        total_gain += gained
    return round(total_gain, 2), per_group_gain


def solve_optimal_plan(
    target_score: float,
    groups: list[dict[str, Any]],
    criteria: list[dict[str, Any]],
    activities: list[dict[str, Any]],
    count_pending_as_owned: bool = True,
) -> dict[str, Any]:
    """Find the minimum number of activities needed to reach `target_score`.

    Uses exact iterative-deepening branch-and-bound when <= 20 relevant candidates
    are available (guaranteed minimum subset size), and a deterministic greedy
    fallback otherwise.
    """
    group_summaries, totals = compute_group_summary(groups, criteria, count_pending_as_owned)
    current_score = totals["current_score"]
    target_score = float(min(target_score, totals["max_points"]))
    needed = round(max(0.0, target_score - current_score), 2)

    remaining_caps = {g["id"]: float(g["remaining_cap"]) for g in group_summaries}
    before_scores = {g["id"]: float(g["effective_current"]) for g in group_summaries}

    if needed <= 0:
        return {
            "target_score": target_score,
            "current_score": current_score,
            "needed_points": 0.0,
            "reached": True,
            "projected_score": current_score,
            "projected_gain": 0.0,
            "algorithm": "already_reached",
            "selected_activities": [],
            "group_projections": [
                {
                    "id": g["id"],
                    "code": g["code"],
                    "short_name": g["short_name"],
                    "max_points": g["max_points"],
                    "before": g["effective_current"],
                    "added": 0.0,
                    "after": g["effective_current"],
                }
                for g in group_summaries
            ],
        }

    # Prepare open, positive-gain candidate activities
    candidates: list[dict[str, Any]] = []
    candidate_gains: list[dict[str, dict[str, float]]] = []
    for act in activities:
        if act.get("status", "OPEN").upper() in ("CLOSED", "ENDED", "PAST"):
            continue
        ev = evaluate_activity(
            act, groups, criteria, count_pending_as_owned,
            group_summaries=group_summaries, totals=totals,
        )
        if ev["effective_gain"] <= 0:
            continue
        per_group: dict[str, dict[str, float]] = {}
        for mc in ev["missing_criteria"]:
            per_group.setdefault(mc["group_id"], {})[mc["id"]] = float(mc["points"])
        candidates.append(ev)
        candidate_gains.append(per_group)

    # Sort descending by individual effective gain, then urgency
    order = sorted(
        range(len(candidates)),
        key=lambda i: (
            -float(candidates[i]["effective_gain"]),
            _deadline_sort_key(candidates[i].get("deadline", "")),
        ),
    )
    candidates = [candidates[i] for i in order]
    candidate_gains = [candidate_gains[i] for i in order]

    n = len(candidates)
    all_gain, all_per_group = _score_subset(list(range(n)), candidate_gains, remaining_caps)

    best_indices: list[int] = []
    best_gain = 0.0
    algorithm = "exact_bnb"

    if all_gain < needed:
        # Even picking every available activity cannot reach the target; greedily pick only those that add gain.
        algorithm = "max_achievable"
        chosen: list[int] = []
        curr_gain = 0.0
        for i in range(n):
            g, _ = _score_subset(chosen + [i], candidate_gains, remaining_caps)
            if g > curr_gain:
                chosen.append(i)
                curr_gain = g
        best_indices = chosen
        best_gain = curr_gain
    elif n <= 20:
        # Iterative deepening by subset size k = 1..n guarantees strictly minimum number of activities
        indiv_gains = [float(c["effective_gain"]) for c in candidates]
        found_for_k = False

        # Upper bound suffix sums for pruning
        suffix_max: list[list[float]] = []
        for start in range(n + 1):
            rem = sorted(indiv_gains[start:], reverse=True)
            suffix_max.append(rem)

        def dfs(start: int, k_left: int, current_chosen: list[int]) -> None:
            nonlocal best_indices, best_gain, found_for_k
            curr_gain, _ = _score_subset(current_chosen, candidate_gains, remaining_caps)
            if k_left == 0:
                if curr_gain >= needed and (not found_for_k or curr_gain > best_gain):
                    best_indices = list(current_chosen)
                    best_gain = curr_gain
                    found_for_k = True
                return
            if start + k_left > n:
                return
            optimistic = curr_gain + sum(suffix_max[start][:k_left])
            if optimistic < needed:
                return
            if found_for_k and optimistic <= best_gain:
                return

            for idx in range(start, n - k_left + 1):
                current_chosen.append(idx)
                dfs(idx + 1, k_left - 1, current_chosen)
                current_chosen.pop()

        for k in range(1, n + 1):
            dfs(0, k, [])
            if found_for_k:
                break
    else:
        algorithm = "greedy"
        chosen = []
        used: set[int] = set()
        curr_gain = 0.0
        while curr_gain < needed and len(used) < n:
            best_next = -1
            best_next_gain = curr_gain
            for i in range(n):
                if i in used:
                    continue
                g, _ = _score_subset(chosen + [i], candidate_gains, remaining_caps)
                if g > best_next_gain:
                    best_next_gain = g
                    best_next = i
            if best_next == -1:
                break
            chosen.append(best_next)
            used.add(best_next)
            curr_gain = best_next_gain
        best_indices = chosen
        best_gain = curr_gain

    final_gain, final_per_group = _score_subset(best_indices, candidate_gains, remaining_caps)
    selected = [candidates[i] for i in best_indices]
    projected_score = round(min(totals["max_points"], current_score + final_gain), 2)

    group_projections = []
    for g in group_summaries:
        gid = g["id"]
        added = final_per_group.get(gid, 0.0)
        before = before_scores[gid]
        group_projections.append(
            {
                "id": gid,
                "code": g["code"],
                "short_name": g["short_name"],
                "max_points": g["max_points"],
                "before": round(before, 2),
                "added": round(added, 2),
                "after": round(min(g["max_points"], before + added), 2),
            }
        )

    return {
        "target_score": target_score,
        "current_score": current_score,
        "needed_points": needed,
        "reached": final_gain >= needed,
        "projected_score": projected_score,
        "projected_gain": final_gain,
        "algorithm": algorithm,
        "selected_activities": selected,
        "group_projections": group_projections,
    }
