"""Rerun advice keeps its own model; it is not wired to the UI or /api/advice."""
import math
import unittest

from rerun_advice import advise_rerun


def rerun(**overrides):
    data = {'goal': 'want', 'budget': 60, 'rerunPity': 0,
            'rerunGuarantee': 0, 'rerunGuaranteeUsed': False}
    data.update(overrides)
    return data


class RerunAdviceTests(unittest.TestCase):
    def test_requires_its_own_progress(self):
        payload = rerun()
        del payload['rerunPity']
        with self.assertRaisesRegex(ValueError, '复刻池'):
            advise_rerun(payload)
        payload = rerun()
        del payload['rerunGuarantee']
        with self.assertRaisesRegex(ValueError, '120'):
            advise_rerun(payload)
        payload = rerun(rerunGuaranteeUsed=True)
        with self.assertRaisesRegex(ValueError, '240'):
            advise_rerun(payload)
        with self.assertRaisesRegex(ValueError, '120'):
            advise_rerun(rerun(rerunGuarantee=120))
        with self.assertRaisesRegex(ValueError, '240'):
            advise_rerun(rerun(rerunGuaranteeUsed=True, rerunToken=240))
        with self.assertRaisesRegex(ValueError, '120 保底已用'):
            advise_rerun(rerun(rerunGuaranteeUsed='yes'))

    def test_120_guarantee_arrives_within_ten_draws(self):
        result = advise_rerun(rerun(rerunGuarantee=110, budget=10))
        self.assertEqual(result['banner']['type'], 'rerun')
        self.assertEqual(result['water']['scope'], 'rerun-only')
        self.assertEqual(result['rerun']['guaranteeAt'], 10)
        self.assertEqual(result['odds']['withinBudget'], 1.0)
        self.assertEqual(result['expectation']['worstCase'], 10)

    def test_token_arrives_within_five_draws(self):
        result = advise_rerun(rerun(rerunGuaranteeUsed=True, rerunToken=235, budget=5))
        self.assertIsNone(result['rerun']['guaranteeAt'])
        self.assertEqual(result['rerun']['tokenAt'], 5)
        self.assertEqual(result['odds']['withinBudget'], 1.0)

    def test_240_counter_restarts_after_the_120_and_carries_on(self):
        result = advise_rerun(rerun(rerunGuaranteeUsed=True, rerunToken=30, budget=210))
        self.assertEqual(result['rerun']['tokenAt'], 210)
        self.assertFalse(result['rerun']['tokenStartsAfterGuarantee'])
        self.assertEqual(result['odds']['withinBudget'], 1.0)

    def test_120_is_only_once_per_series(self):
        result = advise_rerun(rerun(rerunGuaranteeUsed=True, rerunToken=0, budget=60))
        self.assertTrue(result['rerun']['guaranteeUsed'])
        self.assertIsNone(result['rerun']['guaranteeAt'])
        self.assertEqual(result['expectation']['worstCase'], 240)
        self.assertLess(result['expectation']['routes']['guarantee'], 1e-12)
        self.assertLess(result['odds']['withinBudget'], 0.9)

    def test_ignores_auto_consumed_rush(self):
        base = advise_rerun(rerun(rerunGuarantee=10, budget=40))
        with_extra = advise_rerun(rerun(rerunGuarantee=10, budget=40,
                                        rerunRush30='used', rerunRush60='pending'))
        self.assertEqual(base, with_extra)
        self.assertNotIn('rush', base['rerun'])
        self.assertNotIn('free', base['inputs'])

    def test_never_borrows_regular_water(self):
        result = advise_rerun(rerun(pity=79, rerunPity=5))
        self.assertEqual(result['rerun']['pity'], 5)
        self.assertTrue(math.isfinite(result['expectation']['paid']))

    def test_guarantee_uses_its_own_forced_point(self):
        refused = advise_rerun(rerun(goalType='guarantee', rerunGuarantee=110, budget=5))
        self.assertFalse(refused['feasible'])
        self.assertEqual(refused['guarantee'], {'at': 10, 'available': 5, 'shortfall': 5})
        self.assertNotIn('odds', refused)
        covered = advise_rerun(rerun(goalType='guarantee', rerunGuarantee=110, budget=10))
        self.assertTrue(covered['feasible'])
        self.assertEqual(covered['action']['code'], 'pull-to-get')

    def test_probability_is_not_supported(self):
        with self.assertRaisesRegex(ValueError, '单池评估或保底型'):
            advise_rerun(rerun(goalType='probability'))


if __name__ == '__main__':
    unittest.main()
