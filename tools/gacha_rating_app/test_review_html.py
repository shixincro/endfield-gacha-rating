"""The offline review page must render from the record alone, deterministically."""
import unittest

from review_html import render_review


def fixture():
    pool_rows = [
        {'index': 1, 'localLoss': 10.0, 'countedLoss': 10.0, 'idealStop': 10,
         'actual': {'stop': 60, 'permanent': 60, 'nextFree': 20}, 'missedFree': 0},
        {'index': 2, 'localLoss': 2.0, 'countedLoss': 2.0, 'idealStop': 0,
         'actual': {'stop': 10, 'permanent': 0, 'nextFree': 20}, 'missedFree': 5},
    ]
    return {
        'schemaVersion': 'gacha-rating-session-v1',
        'revision': 1,
        'updatedAt': 1796126214,
        'reviewed': True,
        'recognitionVersion': 'test-recognition-v1',
        'documents': [{'file': '测试截图.jpg', 'identity': {'uid': '1000000001', 'name': '测试玩家'}}],
        'ledger': {
            'identity': {'uid': '1000000001'},
            'issues': [],
            'unresolvedCards': [],
            'character': {'pools': [
                {'index': 1, 'banner': '测试池甲', 'up': '目标甲', 'total': 60, 'tail': 20,
                 'initialPity': 0,
                 'events': [{'character': '目标甲', 'at': 40, 'forced': False,
                             'evidence': {'raw': '40抽目标甲'}}]},
                {'index': 2, 'banner': '测试池乙', 'up': '目标乙', 'total': 10, 'tail': 30,
                 'initialPity': 20, 'events': []},
            ]},
        },
        'result': {
            'axes': {
                'characterSix': {'score': 55.0},
                'up': {'score': 70.0},
                'limited': {'score': 60.0},
                'five': {'score': 45.0},
                'weaponSix': {'score': 30.0},
                'signature': {'score': 10.0},
            },
            'mean': None,
            'scoringScenario': {'enabled': False},
            'character': {
                'counts': {'main': 70, 'rush': 0, 'total': 70},
                'effectiveCounts': {'mainSix': 1, 'mainUp': 1, 'mainLimitedWeight': 1},
            },
            'weapon': {},
            'planning': {
                'summary': {'localLossSignedSum': 12.0, 'lossTier': 3, 'title': '测试档位',
                            'opportunity': {'total': 0}},
                'actualLoss': {'total': 9.0, 'standardValue': 15},
                'pools': pool_rows,
            },
        },
    }


class ReviewHtmlTests(unittest.TestCase):
    def test_renders_the_same_bytes_twice(self):
        first = render_review(fixture(), '测试记录.json')
        second = render_review(fixture(), '测试记录.json')
        self.assertEqual(first, second)

    def test_page_uses_record_numbers_and_metadata(self):
        page = render_review(fixture(), '测试记录.json')
        self.assertTrue(page.startswith('<!DOCTYPE html>'))
        self.assertIn('终末地抽卡复盘 · 2026-12-01', page)
        self.assertIn('2 池 · 70 抽', page)
        self.assertIn('测试池甲', page)
        self.assertIn('期望亏损 12.00 抽', page)
        self.assertIn('UID 1000000001', page)
        self.assertIn('测试记录.json', page)
        self.assertIn('武器池：未记录', page)
        self.assertNotIn('__REVIEW_CSS__', page)
        # Narrow screens turn both tables into stacked cards instead of scrollers.
        self.assertIn('data-label="六星出货"', page)
        self.assertIn('class="cell-value"', page)
        self.assertIn('.table-wrap tbody tr{display:block', page)
        self.assertIn('.table-wrap td::before', page)
        # The page is analysis-only: no stop rules, decision tables or templates.
        for advice in ('停手规则', '30 秒决策表', '七条硬规则', '开池前 30 秒模板', '下次执行清单'):
            self.assertNotIn(advice, page)

    def test_missing_result_is_rejected(self):
        session = fixture()
        session.pop('result')
        with self.assertRaises(ValueError):
            render_review(session, '测试记录.json')


if __name__ == '__main__':
    unittest.main()
