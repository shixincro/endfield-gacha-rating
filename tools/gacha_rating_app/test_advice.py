"""Regular-banner advice: planning model reuse, goal types and next-next planning."""
import json
import math
import unittest

from advice import advise
from planning import TABLE_FILE


def questionnaire(**overrides):
    data = {'bannerType': 'new-limited', 'goal': 'want', 'pity': 0,
            'free': 10, 'budget': 60}
    data.update(overrides)
    return data


class AdviceModelTests(unittest.TestCase):
    def test_expectation_matches_the_planning_water_table(self):
        table = json.loads(TABLE_FILE.read_text(encoding='utf-8'))
        for row in table['rows']:
            with self.subTest(pity=row['pity']):
                # Keep the total at 30 draws so the standard rush node applies,
                # which is the scenario the published table quotes.
                free10 = advise(questionnaire(pity=row['pity'], free=10, budget=20))
                self.assertAlmostEqual(free10['expectation']['draws'], row['draws'], places=9)
                self.assertAlmostEqual(free10['expectation']['paid'], row['free10'], places=9)
                free20 = advise(questionnaire(pity=row['pity'], free=20, budget=10))
                self.assertAlmostEqual(free20['expectation']['paid'], row['free20'], places=9)

    def test_odds_are_monotonic_and_closed_at_the_120_guarantee(self):
        previous = -1.0
        for budget in range(0, 121, 10):
            result = advise(questionnaire(pity=0, budget=budget))
            odds = result['odds']['withinBudget']
            self.assertTrue(0.0 <= odds <= 1.0)
            self.assertGreaterEqual(odds, previous)
            previous = odds
        self.assertEqual(previous, 1.0)
        self.assertEqual(advise(questionnaire(pity=79, budget=120))['odds']['withinBudget'], 1.0)

    def test_free_allowance_is_counted_before_paid_draws(self):
        result = advise(questionnaire(pity=79, free=10, budget=0))
        # The next draw is a guaranteed six-star but only half of them are the UP.
        self.assertEqual(result['budget']['total'], 10)
        self.assertEqual(result['odds']['withinBudget'], result['odds']['withinFree'])
        self.assertGreater(result['odds']['withinBudget'], 0.5)

    def test_actions_cover_goals_and_budget(self):
        self.assertEqual(advise(questionnaire(goal='must', budget=0))['action']['code'], 'pull-to-get')
        self.assertTrue(advise(questionnaire(goal='must', budget=0))['warnings'])
        self.assertEqual(advise(questionnaire(pity=70, free=20, budget=60))['action']['code'],
                         'pull-within-budget')
        self.assertEqual(advise(questionnaire(pity=60, free=20, budget=30))['action']['code'],
                         'conditional')
        self.assertEqual(advise(questionnaire(pity=0, free=10, budget=60))['action']['code'],
                         'free-only')
        self.assertEqual(advise(questionnaire(pity=0, free=0, budget=60))['action']['code'], 'save')
        self.assertEqual(advise(questionnaire(goal='optional', free=10))['action']['code'], 'free-only')
        self.assertEqual(advise(questionnaire(goal='optional', free=0))['action']['code'], 'skip')

    def test_rush_is_automatic_at_thirty_total_draws(self):
        without = advise(questionnaire(pity=0, free=0, budget=20))
        # Hit rate, expected cost, median and 90% stop share one scope.
        for key in ('draws', 'paid', 'median', 'p90'):
            self.assertTrue(math.isfinite(without['expectation'][key]))
        self.assertFalse(without['rush']['applied'])
        self.assertEqual(without['rush']['auto'], True)
        self.assertTrue(any('加急' in warning for warning in without['warnings']))
        reached = advise(questionnaire(pity=0, free=0, budget=30))
        self.assertTrue(reached['rush']['applied'])
        self.assertGreater(reached['odds']['withinBudget'],
                           without['odds']['withinBudget'])
        # The old explicit switch is ignored: total draws decide on their own.
        legacy = advise(questionnaire(pity=0, free=0, budget=30, rush=False))
        self.assertEqual(legacy['rush']['applied'], True)

    def test_next_next_must_win_reserves_paid_draws(self):
        open_next = advise(questionnaire(goal='want', pity=0, free=10, budget=120))
        guarded = advise(questionnaire(goal='want', pity=0, free=10, budget=120,
                                       nextGoal='must'))
        self.assertEqual(open_next['odds']['withinBudget'], 1.0)
        self.assertEqual(guarded['reservation'],
                         {'nextGoal': 'must', 'reservePaid': 110, 'usableBudget': 10,
                          'applied': True})
        self.assertEqual(guarded['budget']['paid'], 10)
        self.assertEqual(guarded['budget']['requestedPaid'], 120)
        self.assertLess(guarded['odds']['withinBudget'], open_next['odds']['withinBudget'])
        self.assertTrue(any('预留' in warning for warning in guarded['warnings']))
        self.assertEqual(guarded['nextFree'],
                         {'value': 10, 'source': 'default', 'used': True})
        explicit = advise(questionnaire(goal='want', pity=0, free=10, budget=120,
                                        nextGoal='must', nextFree=20))
        self.assertEqual(explicit['reservation'],
                         {'nextGoal': 'must', 'reservePaid': 100, 'usableBudget': 20,
                          'applied': True})
        self.assertEqual(explicit['nextFree'],
                         {'value': 20, 'source': 'explicit', 'used': True})

    def test_next_next_goal_moves_the_presentation_bands(self):
        # 75.4% odds: enough for the default band, below a later "want" bar.
        strict = advise(questionnaire(pity=75, free=10, budget=65))
        later_want = advise(questionnaire(pity=75, free=10, budget=65, nextGoal='want'))
        self.assertEqual(strict['action']['code'], 'pull-within-budget')
        self.assertEqual(later_want['action']['code'], 'conditional')
        # 66.6% odds: below the default band, enough when the later banner is skipped.
        relaxed = advise(questionnaire(pity=70, free=0, budget=70, nextGoal='skip'))
        self.assertEqual(advise(questionnaire(pity=70, free=0, budget=70))
                         ['action']['code'], 'conditional')
        self.assertEqual(relaxed['action']['code'], 'pull-within-budget')

    def test_guarantee_type_refuses_to_guess_when_120_is_not_covered(self):
        result = advise(questionnaire(goalType='guarantee', budget=100))
        self.assertEqual(result['goalType'], 'guarantee')
        self.assertFalse(result['feasible'])
        self.assertEqual(result['guarantee'],
                         {'at': 120, 'available': 110, 'shortfall': 10})
        self.assertNotIn('odds', result)
        self.assertNotIn('expectation', result)
        self.assertEqual(result['action']['code'], 'infeasible')
        covered = advise(questionnaire(goalType='guarantee', budget=110))
        self.assertTrue(covered['feasible'])
        self.assertEqual(covered['odds']['withinBudget'], 1.0)
        self.assertEqual(covered['action']['code'], 'pull-to-get')

    def test_probability_type_allocates_by_marginal_gain(self):
        skip = advise(questionnaire(goalType='probability', pity=0, free=10,
                                    budget=60, nextGoal='skip'))
        must = advise(questionnaire(goalType='probability', pity=0, free=10,
                                    budget=60, nextGoal='must'))
        # Skipping the later banner spends everything now; a later must-win
        # keeps the budget for the later pool instead of a hard reserve.
        self.assertEqual(skip['allocation']['nextPaid'], 60)
        self.assertEqual(skip['allocation']['nextNextPaid'], 0)
        self.assertEqual(must['allocation']['nextPaid'], 0)
        self.assertEqual(must['allocation']['nextNextPaid'], 60)
        self.assertEqual(must['allocation']['weight'], 1.0)
        self.assertNotIn('reservation', must)
        for result in (skip, must):
            self.assertEqual(result['allocation']['nextPaid']
                             + result['allocation']['nextNextPaid'], 60)
            self.assertTrue(math.isfinite(result['odds']['anyUp']))
        self.assertEqual(advise(questionnaire(goalType='probability', budget=0))
                         ['action']['headline'], '没有可分配的自费预算')
        with self.assertRaisesRegex(ValueError, '目标类型'):
            advise(questionnaire(goalType='later'))

    def test_next_next_free_defaults_and_feeds_probability_allocation(self):
        default = advise(questionnaire(goalType='probability', pity=40, free=10,
                                       budget=60, nextGoal='optional'))
        explicit = advise(questionnaire(goalType='probability', pity=40, free=10,
                                        budget=60, nextGoal='optional', nextFree=20))
        self.assertEqual(default['nextFree'],
                         {'value': 10, 'source': 'default', 'used': True})
        self.assertEqual(explicit['nextFree'],
                         {'value': 20, 'source': 'explicit', 'used': True})
        self.assertIn('预计免费 10 抽', default['allocation']['nextNextAssumption'])
        self.assertIn('预计免费 20 抽', explicit['allocation']['nextNextAssumption'])
        self.assertGreater(explicit['allocation']['nextPaid'],
                           default['allocation']['nextPaid'])
        self.assertGreater(explicit['odds']['nextNext'], default['odds']['nextNext'])
        # A later must-win reserve uses the next banner's free allowance.
        guarded = advise(questionnaire(pity=0, free=10, budget=120, nextGoal='must',
                                       nextFree=20))
        self.assertEqual(guarded['reservation']['reservePaid'], 100)
        self.assertEqual(guarded['reservation']['usableBudget'], 20)

    def test_returns_finite_numbers_and_keeps_the_input(self):
        payload = questionnaire(pity=30, free=20, budget=40, nextGoal='optional')
        before = dict(payload)
        result = advise(payload)
        self.assertEqual(payload, before)
        self.assertTrue(math.isfinite(result['odds']['withinBudget']))
        self.assertTrue(math.isfinite(result['expectation']['paid']))
        self.assertEqual(result['inputs'], {'goal': 'want', 'pity': 30, 'free': 20,
                                            'budget': 40, 'nextGoal': 'optional',
                                            'nextFree': 20, 'nextFreeSource': 'default'})

    def test_rejects_invalid_answers(self):
        for field, value in [('pity', 80), ('pity', -1), ('pity', True), ('free', 5),
                             ('budget', -1), ('budget', 10001), ('goal', 'maybe'),
                             ('bannerType', 'rerun'), ('bannerType', 'weapon'),
                             ('nextFree', -1), ('nextFree', 21), ('nextFree', 1.5),
                             ('nextFree', True), ('nextGoal', 'later')]:
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    advise(questionnaire(**{field: value}))
        with self.assertRaises(ValueError):
            advise([])


if __name__ == '__main__':
    unittest.main()
