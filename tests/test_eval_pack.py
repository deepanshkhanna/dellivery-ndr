"""Synthetic guards for offline score semantics, not copies of pilot fixtures."""

import unittest
from decimal import Decimal

from scripts.eval_pack import evaluate, replay_policy


def case(action, turns, **gold):
    return {
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "language": "en",
        "city": "Fixture City",
        "customer_turns": turns,
        "gold": {"action": action, **gold},
    }


class EvalPackTests(unittest.TestCase):
    def test_wrong_slot_and_date_are_not_exact(self):
        row = case(
            "reattempt",
            ["Can you come tomorrow morning?", "Yes, correct"],
            slot="evening",
            day_offset=2,
        )
        score = replay_policy(row)
        self.assertTrue(score.action_ok)
        self.assertFalse(score.exact_ok)
        self.assertEqual(set(score.errors), {"reattempt_date", "reattempt_slot"})

    def test_unconfirmed_offer_does_not_count_as_a_write(self):
        row = case("reattempt", ["Can you come tomorrow morning?"], slot="morning", day_offset=1)
        self.assertFalse(replay_policy(row).action_ok)

    def test_cost_is_per_correct_rescue_proxy_not_per_case(self):
        rows = [
            case(
                "reattempt",
                ["Can you come tomorrow morning?", "Yes, correct"],
                slot="morning",
                day_offset=1,
            ),
            case("opt_out", ["STOP"]),
        ]
        metrics = evaluate(rows, cost_per_case=Decimal("1.50"))
        self.assertEqual(metrics["overall"]["exact_correct"], 2)
        self.assertEqual(metrics["rescue_proxy"], 1)
        self.assertEqual(metrics["modeled_cost_per_rescue_inr"], 3.0)
