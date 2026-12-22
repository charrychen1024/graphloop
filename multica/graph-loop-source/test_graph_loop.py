"""Exercise the branches that must stay deterministic across agent runs."""

import copy
import json
import unittest
from unittest.mock import patch

from controller.graph_loop import Invalid, compact_state, hydrate, reduce, turn


PASS = {"status": "pass", "evidence": "exit 0 from the pinned snapshot"}
FAIL = {"status": "fail", "evidence": "exit 1 from the pinned snapshot"}
FINDING = {"id": "F-01", "severity": "blocking", "status": "open", "claim": "test failed",
           "location": "T-01", "evidence": "exit 1 from the pinned snapshot"}


class LoopTest(unittest.TestCase):
    def setUp(self):
        self.state = reduce(None, {"kind": "start", "id": "kickoff", "goal": "produce artifact",
                                   "roster": {role: f"agent-{role}" for role in "ABCD"}})

    def post(self, role, ref, action, *, summary="", **fields):
        pending = self.state.get("outbox")
        if pending:
            self.state = reduce(self.state, {"kind": "sent", "token": pending["token"],
                                             "id": f"dispatch-{pending['token']}"})
        header = f"[GL] phase={self.state['phase']} from={role} to=CTRL round={turn(self.state)} ref={ref}"
        envelope = json.dumps({"next_action": action, **fields})
        event = {"kind": "report", "id": f"report-{ref}", "parent": self.state["dispatch"],
                 "author": f"agent-{role}", "content": "\n".join((header, summary, "```json", envelope, "```"))}
        self.state = reduce(self.state, event)
        return event

    def approved_plan(self):
        self.post("A", "plan-v1", "review", background="Start", scope="One file", steps=["Write"],
                  acceptance={"AC-01": "Check exact bytes"}, tests={"T-01": "run test"}, rollback="Discard")
        self.post("B", "findings-v1", "gate", subject="plan-v1", findings=[])
        self.post("C", "verdict-v1", "implement", subject="plan-v1", verdict="approved", blocking=[],
                  evidence={"AC-01": "Acceptance condition verified", "T-01": "Test is specified"})

    def snapshot(self, version, status, findings):
        self.post("D", f"snap-v{version}", "audit", snapshot=f"attachment-{version}",
                  changes="Wrote bytes", tests={"T-01": status})
        self.post("B", f"findings-v{version+1}", "gate", subject=f"snap-v{version}",
                  findings=findings, acceptance={"AC-01": status}, tests={"T-01": status})

    def test_failure_fix_and_success(self):
        self.approved_plan()
        self.snapshot(1, FAIL, [FINDING])
        for action, declared, blockers in (("accept", "approved", []),
                                           ("revise", "changes_requested", ["F-01"])):
            with self.assertRaises(Invalid):
                self.post("C", "verdict-v2", action, subject="snap-v1", verdict=declared,
                          blocking=blockers, disagreements={"F-01": "recorded both reasons"},
                          evidence="checked", acceptance={"AC-01": PASS}, tests={"T-01": PASS})
        self.post("C", "verdict-v2", "fix", subject="snap-v1", verdict="changes_requested",
                  blocking=["F-01"], required={"R-01": "F-01 fix exact bytes"}, evidence="T-01 failed")
        event = self.post("B", "check-v1", "fix", subject="verdict-v2", evidence="T-01 evidence confirmed")
        self.assertEqual(self.state["counts"]["fix"], 1)
        self.assertEqual(reduce(self.state, event), self.state)
        self.snapshot(2, PASS, [FINDING | {"status": "closed", "evidence": PASS["evidence"]}])
        self.post("C", "verdict-v3", "accept", subject="snap-v2", verdict="approved", blocking=[],
                  evidence="AC-01 and T-01 verified", acceptance={"AC-01": PASS}, tests={"T-01": PASS})
        self.post("B", "check-v2", "accept", subject="verdict-v3", evidence="Evidence matches")
        self.assertEqual(self.state["phase"], "done")

    def test_stale_reply_and_three_retries(self):
        for index in range(4):
            pending = self.state["outbox"]
            dispatch = f"dispatch-{index}"
            self.state = reduce(self.state, {"kind": "sent", "token": pending["token"], "id": dispatch})
            if index:
                with self.assertRaises(Invalid):
                    reduce(self.state, {"kind": "report", "id": "stale", "parent": "dispatch-0"})
            self.state = reduce(self.state, {"kind": "timeout", "id": f"timeout-{index}", "dispatch": dispatch})
        self.assertEqual(self.state["phase"], "blocked")
        self.assertEqual(self.state["retries"], 3)
        self.assertEqual(self.state["counts"]["plan"], 0)

    def test_initial_report_author_cannot_impersonate_role(self):
        self.state = reduce(self.state, {"kind": "sent", "token": "gl-1", "id": "dispatch"})
        with self.assertRaisesRegex(Invalid, "回报者"):
            reduce(self.state, {"kind": "report", "id": "fake", "parent": "dispatch", "author": "agent-C"})

    def test_plan_accepts_task_specific_outline_and_requires_evidence_ids(self):
        acceptance = {"AC-01": "Check exact bytes"}
        tests = {"T-01": "run test"}
        with self.assertRaisesRegex(Invalid, "acceptance"):
            self.post("A", "plan-v1", "review", tests=tests)
        with self.assertRaisesRegex(Invalid, "tests"):
            self.post("A", "plan-v1", "review", acceptance=acceptance, tests={})

        for summary in ("Write the file and check its exact bytes.",
                        "\n\n".join(f"## Step {step}\nDetails." for step in range(1, 9))):
            with self.subTest(summary=summary):
                self.setUp()
                self.post("A", "plan-v1", "review", summary=summary, acceptance=acceptance, tests=tests)
                self.assertEqual(self.state["phase"], "plan_review")

    def test_review_revision_cap_preserves_findings_for_the_gate(self):
        for version in range(1, 4):
            self.post("A", f"plan-v{version}", "review", background="Start", scope="One file",
                      steps="Write", acceptance={"AC-01": "Check exact bytes"}, tests={"T-01": "run test"},
                      rollback="Discard")
            self.post("B", f"findings-v{version}", "revise", subject=f"plan-v{version}",
                      findings=[FINDING])
        self.assertEqual(self.state["phase"], "gate_plan")
        self.assertEqual(self.state["counts"]["plan"], 2)
        self.assertEqual(self.state["records"]["plan_review"]["body"]["findings"], [FINDING])
        with self.assertRaisesRegex(Invalid, "分歧缺"):
            self.post("C", "verdict-v1", "implement", subject="plan-v3", verdict="approved",
                      blocking=[], evidence="Gate decision")

    def test_large_evidence_stays_in_comments_and_can_be_retrieved(self):
        self.approved_plan()
        plan = self.state["records"]["plan_draft"]["body"]
        plan["background"] = "原始方案的完整说明" * 3000
        compact = compact_state(copy.deepcopy(self.state))
        self.assertLess(len(json.dumps(compact, ensure_ascii=False).encode()), 4096)
        with patch("controller.graph_loop.comment_body", return_value=plan):
            hydrate(compact, "test-issue")
            self.assertEqual(compact["records"]["plan_draft"]["body"], plan)
        del compact["records"]["plan_draft"]["body"]
        with patch("controller.graph_loop.comment_body", return_value=plan | {"scope": "edited"}):
            with self.assertRaisesRegex(Invalid, "已接受的证据发生变更"):
                hydrate(compact, "test-issue")


if __name__ == "__main__":
    unittest.main()
