import unittest

from faults import Budget, MAX_STATES_CASE, MAX_STATES_REQUEST


class WorkBudget(unittest.TestCase):
    def test_retry_cap(self):
        budget = Budget()
        self.assertIsNone(budget.reserve("cruise", "nominal"))
        self.assertIsNone(budget.reserve("cruise", "nominal"))
        self.assertEqual(budget.reserve("cruise", "nominal"), "state_attempt_limit")
        self.assertEqual(budget.report()["attempts"], 2)
        self.assertEqual(budget.report()["states"], 1)

    def test_case_unique_state_limit_does_not_block_another_case(self):
        budget = Budget()
        for state in range(MAX_STATES_CASE):
            self.assertIsNone(budget.reserve("cruise", state))
        self.assertEqual(budget.reserve("cruise", "another"), "case_state_limit")
        self.assertIsNone(budget.reserve("stall", "expected"))

    def test_case_attempt_limit(self):
        budget = Budget()
        for state in range(MAX_STATES_CASE):
            self.assertIsNone(budget.reserve("cruise", state))
            self.assertIsNone(budget.reserve("cruise", state))
        self.assertEqual(budget.reserve("cruise", "another"), "case_attempt_limit")
        self.assertIsNone(budget.reserve("stall", "expected"))

    def test_request_state_and_attempt_limits(self):
        budget = Budget()
        for state in range(MAX_STATES_REQUEST):
            self.assertIsNone(budget.reserve(state, 0))
        self.assertEqual(budget.reserve("beyond", 0), "request_state_limit")
        for state in range(MAX_STATES_REQUEST):
            self.assertIsNone(budget.reserve(state, 0))
        self.assertEqual(budget.reserve("beyond", 0), "request_attempt_limit")
        self.assertEqual(budget.report()["attempts"], 128)


if __name__ == "__main__":
    unittest.main()
