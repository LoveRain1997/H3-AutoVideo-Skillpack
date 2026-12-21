"""Bounded feasibility search over already-filtered capability implementations.
No engine/model/visual ranking, no implicit dependency insertion or authorization.
"""


def solve(domains, scopes, implementations, *, max_states=20000):
    """domains: ordered {request_id: [resolution_row, ...]} (None = omit).

    Return (status, assignment, states). Candidate order is a deterministic tie
    breaker, not a quality score. Empty domain means infeasible. A search limit
    means unknown, never infeasible. Dependencies require satisfied providers
    covering every Job, using the implementation's actual capability identity.
    """
    ids = list(domains)
    if max_states < 1:
        raise ValueError("max_states must be positive")
    if any(not domains[rid] for rid in ids):
        return "infeasible", {}, 0

    def impl(row):
        return implementations[row["selected"]["implementation_id"]]

    def possible(assignment):
        active = [(rid, row, impl(row)) for rid, row in assignment.items() if row is not None]
        for i, (rid, row, item) in enumerate(active):
            for other_id, other_row, other in active[i + 1:]:
                if scopes[rid] & scopes[other_id] and (
                    other["capability_id"] in item.get("conflicts_with", []) or
                    item["capability_id"] in other.get("conflicts_with", [])
                ):
                    return False
            for dep in item.get("requires_capabilities", []):
                covered = set()
                for provider_id in ids:
                    if provider_id == rid:
                        continue
                    candidates = [assignment[provider_id]] if provider_id in assignment else domains[provider_id]
                    if any(c is not None and c["outcome"] == "satisfied" and
                           impl(c)["capability_id"] == dep for c in candidates):
                        covered.update(scopes[provider_id])
                if not scopes[rid] <= covered:
                    return False
        return True

    # Iterative backtracking avoids Python recursion limits on large Job plans.
    assignment, offsets, depth, states = {}, [0] * len(ids), 0, 0
    while depth >= 0:
        if depth == len(ids):
            return "feasible", dict(assignment), states
        rid = ids[depth]
        if offsets[depth] >= len(domains[rid]):
            assignment.pop(rid, None)
            offsets[depth] = 0
            depth -= 1
            continue
        if states >= max_states:
            return "search_limit", {}, states
        assignment[rid] = domains[rid][offsets[depth]]
        offsets[depth] += 1
        states += 1
        if possible(assignment):
            depth += 1
        else:
            assignment.pop(rid, None)
    return "infeasible", {}, states


def resolve_rows(rows, requests, scopes, implementations, authorized, *, max_states=20000):
    """Use local resolver results as domains; recheck candidate-specific approval.

    This cannot promote blocked/unknown local facts or hard degraded outcomes.
    Soft omissions remain visible for the existing director review gate.
    """
    from copy import deepcopy
    rows = deepcopy(rows)
    request_by_id = {r["request_id"]: r for r in requests}
    order = {"hard": 0, "preferred": 1, "optional": 2}
    domains = {}
    for row in sorted(rows, key=lambda r: order[r["necessity"]]):
        rid = row["request_id"]
        options = []
        choice = row.get("selected")
        if choice and row["outcome"] in ("satisfied", "degraded", "needs_confirmation"):
            for iid in dict.fromkeys([choice["implementation_id"], *row.get("alternatives", [])]):
                item = implementations[iid]
                status = item.get("status") or {}
                if status.get("executable") != "ready" or status.get("policy") != "allowed" or status.get("technical") not in ("native", "derived", "limited"):
                    continue
                if item.get("approval_required") and not authorized(request_by_id[rid], item):
                    continue
                outcome = "satisfied" if item["capability_id"] == row["capability_id"] else "degraded"
                if outcome == "degraded" and row["necessity"] == "hard":
                    continue
                candidate = deepcopy(row)
                candidate.update(outcome=outcome, missing=[], selected={
                    "implementation_id": iid, "kind": item.get("kind"),
                    "provider": item.get("provider"), "path": item.get("path"),
                    "status": dict(status), "approval_required": bool(item.get("approval_required"))})
                options.append(candidate)
        if row["necessity"] != "hard":
            options.append(None)
        domains[rid] = options
    state, assignment, states = solve(domains, scopes, implementations, max_states=max_states)
    empty_roots = [rid for rid in domains if not domains[rid]]
    for row in rows:
        rid = row["request_id"]
        if state == "feasible":
            chosen = assignment[rid]
            if chosen is not None:
                previous = (row.get("selected") or {}).get("implementation_id")
                row.update(chosen)
                iid = chosen["selected"]["implementation_id"]
                row["alternatives"] = [c["selected"]["implementation_id"] for c in domains[rid] if c and c["selected"]["implementation_id"] != iid]
                if previous != iid:
                    row["notes"].append("combination_backtrack:" + str(previous) + "->" + iid)
                row["notes"].append("alternatives_are_individual_candidates_not_joint_solutions")
            elif row.get("selected") and row["outcome"] != "needs_confirmation":
                row.update(outcome="blocked", selected=None, missing=["omitted_for_feasible_combination"])
        elif domains[rid] and row.get("selected") and row["outcome"] in ("satisfied", "degraded"):
            if state == "infeasible" and empty_roots:
                # One hard request has an empty domain.  Other requests are
                # individually satisfied; do not rewrite all of them to blocked
                # with missing=['combination_infeasible'] (avalanche).  The
                # diagnosis layer marks them DEPENDENCY_BLOCKED and points to
                # the actual empty-domain roots.
                row["notes"].append("combination_infeasible:dependency_on_blocked_hard_request")
                continue
            if state == "infeasible":
                for candidate in domains[rid]:
                    if not candidate:
                        continue
                    iid = candidate["selected"]["implementation_id"]
                    for dep in implementations[iid].get("requires_capabilities", []):
                        uncovered = set(scopes[rid])
                        for other, options in domains.items():
                            if other != rid and any(c and c["outcome"] == "satisfied"
                                                    and c["capability_id"] == dep for c in options):
                                uncovered.difference_update(scopes[other])
                        if uncovered:
                            row["notes"].append(f"{iid} requires {dep} for {sorted(uncovered)}; "
                                                "check task/capability-requests.json scope and provider")
            row.update(outcome="unknown" if state == "search_limit" else "blocked", selected=None,
                       missing=["combination_" + state])
    return rows, state, states
