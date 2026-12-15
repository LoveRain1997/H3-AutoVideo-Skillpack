import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from capability_combinations import solve


def row(impl, outcome="satisfied"):
    return {"selected": {"implementation_id": impl}, "outcome": outcome}


class CombinationTests(unittest.TestCase):
    def setUp(self):
        self.impls = {
            "a1": {"capability_id": "a", "requires_capabilities": ["c"]},
            "a2": {"capability_id": "a"},
            "b1": {"capability_id": "b", "conflicts_with": ["a"]},
            "b2": {"capability_id": "b"},
            "c1": {"capability_id": "c"},
        }

    def run_solve(self, domains, scopes=None, **kw):
        return solve(domains, scopes or {rid: {"S01"} for rid in domains}, self.impls, **kw)

    def test_backtracks_missing_dependency(self):
        state, picked, _ = self.run_solve({"a": [row("a1"), row("a2")]})
        self.assertEqual(state, "feasible")
        self.assertEqual(picked["a"], row("a2"))

    def test_backtracks_conflict(self):
        state, picked, _ = self.run_solve({"a": [row("a2")], "b": [row("b1"), row("b2")]})
        self.assertEqual(state, "feasible")
        self.assertEqual(picked["b"], row("b2"))

    def test_dependency_can_be_covered_by_multiple_jobs(self):
        domains = {"a": [row("a1")], "cA": [row("c1")], "cB": [row("c1")]}
        scopes = {"a": {"S01", "S02"}, "cA": {"S01"}, "cB": {"S02"}}
        self.assertEqual(self.run_solve(domains, scopes)[0], "feasible")
        scopes["cB"] = {"S03"}
        self.assertEqual(self.run_solve(domains, scopes)[0], "infeasible")

    def test_degraded_provider_cannot_satisfy_hard_dependency(self):
        self.assertEqual(self.run_solve({"a": [row("a1")], "c": [row("c1", "degraded")]})[0], "infeasible")

    def test_disjoint_job_conflicts_do_not_interfere(self):
        self.assertEqual(self.run_solve({"a": [row("a2")], "b": [row("b1")]}, {"a": {"S01"}, "b": {"S02"}})[0], "feasible")

    def test_optional_omission_preserves_hard(self):
        state, picked, _ = self.run_solve({"a": [row("a2")], "b": [row("b1"), None]})
        self.assertEqual(state, "feasible")
        self.assertIsNone(picked["b"])

    def test_budget_is_unknown(self):
        self.assertEqual(self.run_solve({"a": [row("a1"), row("a2")]}, max_states=1)[0], "search_limit")

    def test_empty_domain_infeasible(self):
        self.assertEqual(self.run_solve({"a": []})[0], "infeasible")

    def test_deterministic(self):
        domains = {"a": [row("a2")], "b": [row("b1"), row("b2")]}
        self.assertEqual(self.run_solve(domains), self.run_solve(domains))

    def test_backtrack_from_later_failure(self):
        self.impls["c1"]["conflicts_with"] = ["b"]
        state, picked, _ = self.run_solve({"a": [row("a1"), row("a2")], "b": [row("b2")], "c": [row("c1"), None]})
        self.assertEqual(state, "feasible")
        self.assertEqual(picked["a"], row("a2"))
        self.assertIsNone(picked["c"])


class ResolveRowsTests(unittest.TestCase):
    def test_candidate_approval_and_backtrack(self):
        from capability_combinations import resolve_rows
        status = {"technical": "native", "executable": "ready", "policy": "allowed", "evidence": "source_verified"}
        impls = {i: {"id": i, "capability_id": "a", "kind": "script", "provider": i, "status": status,
                     "approval_required": i == "x"} for i in ("x", "y")}
        rows = [{"request_id": "r", "capability_id": "a", "necessity": "hard", "outcome": "needs_confirmation",
                 "selected": {"implementation_id": "x"}, "alternatives": ["y"], "notes": [], "missing": []}]
        got, state, _ = resolve_rows(rows, [{"request_id": "r"}], {"r": {"S01"}}, impls, lambda r, i: False)
        self.assertEqual(state, "feasible")
        self.assertEqual(got[0]["selected"]["implementation_id"], "y")
        self.assertEqual(rows[0]["outcome"], "needs_confirmation")

    def test_hard_degraded_never_promoted(self):
        from capability_combinations import resolve_rows
        rows = [{"request_id": "r", "capability_id": "a", "necessity": "hard", "outcome": "degraded",
                 "selected": {"implementation_id": "x"}, "alternatives": [], "notes": [], "missing": []}]
        impls = {"x": {"capability_id": "fallback", "status": {"technical": "native", "executable": "ready", "policy": "allowed"}}}
        got, state, _ = resolve_rows(rows, [{"request_id": "r"}], {"r": {"S01"}}, impls, lambda r, i: True)
        self.assertEqual(state, "infeasible")
        self.assertEqual(got[0]["outcome"], "degraded")


if __name__ == "__main__":
    unittest.main()
