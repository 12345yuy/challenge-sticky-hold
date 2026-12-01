import unittest
from datetime import datetime, timezone
from src.challenge_sticky_hold import (
    transition,
    retry_allowed,
    should_escalate_to_class_d,
    sticky_record,
)


class TestChallengeStickyHoldPure(unittest.TestCase):
    def test_running_challenge_to_sticky_hold(self):
        self.assertEqual(
            transition("running", "challenge_detected"), "sticky_hold"
        )

    def test_idle_challenge_to_sticky_hold(self):
        # A challenge on first contact (fresh/idle state) must hold, not crash.
        self.assertEqual(
            transition("idle", "challenge_detected"), "sticky_hold"
        )

    def test_retry_allowed_true_states(self):
        for state in ("idle", "running"):
            with self.subTest(state=state):
                self.assertTrue(retry_allowed(state))

    def test_retry_allowed_false_states(self):
        for state in ("challenged", "sticky_hold", "human_takeover", "class_d"):
            with self.subTest(state=state):
                self.assertFalse(retry_allowed(state))

    def test_repeat_challenge_escalates_to_class_d(self):
        # From idle (any non‑class_d) with a repeat challenge
        self.assertEqual(
            transition("idle", "site_repeat_challenge"), "class_d"
        )
        # From sticky_hold also escalates
        self.assertEqual(
            transition("sticky_hold", "site_repeat_challenge"), "class_d"
        )

    def test_class_d_is_terminal_except_reset(self):
        # Any event other than reset should raise
        with self.assertRaises(ValueError):
            transition("class_d", "challenge_detected")
        # Reset brings us back to idle
        self.assertEqual(transition("class_d", "reset"), "idle")

    def test_human_flow(self):
        # sticky_hold -> human_takeover -> idle
        s1 = transition("sticky_hold", "human_took_over")
        self.assertEqual(s1, "human_takeover")
        s2 = transition(s1, "human_cleared")
        self.assertEqual(s2, "idle")

    def test_should_escalate_logic(self):
        self.assertFalse(should_escalate_to_class_d(0))
        self.assertTrue(should_escalate_to_class_d(1))
        self.assertTrue(should_escalate_to_class_d(5))

    def test_sticky_record_structure(self):
        ts = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        rec = sticky_record("example-site.test", "captcha", ts)
        expected_keys = {"site", "challenge_kind", "first_seen", "hits", "state"}
        self.assertEqual(set(rec.keys()), expected_keys)
        self.assertEqual(rec["site"], "example-site.test")
        self.assertEqual(rec["challenge_kind"], "captcha")
        self.assertEqual(rec["first_seen"], ts)
        self.assertEqual(rec["hits"], 1)
        self.assertEqual(rec["state"], "sticky_hold")


if __name__ == "__main__":
    unittest.main()
