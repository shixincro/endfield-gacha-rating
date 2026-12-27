"""Synthetic OCR rows only. Never open player files or saved history."""
import json
import unittest
from unittest.mock import patch

import numpy as np

import importer
import special_screenshot as screenshot


def row(text, x, y):
    return {'text': text, 'x': x, 'y': y, 'box': [x-35, y-11, x+35, y+11], 'confidence': .99}


class SpecialScreenshots(unittest.TestCase):
    def setUp(self):
        self.image = np.full((3200, 1000, 3), 230, dtype=np.uint8)
        self.rows, self.bars, self.names = [], [], {}
        self.y = 300
        self.proto = importer._prototype()

    def summary(self, name, count, pair=None):
        self.rows.extend([row('限定', 170, 45), row('1800抽', 170, 110),
                          row(name, 490, 45), row(str(count)+'抽', 490, 110),
                          row('武器', 810, 45), row('1500抽', 810, 110)])
        if pair:
            self.rows.append(row(pair, 440, 175))

    def heading(self, name, header):
        self.rows.extend([row(name, 130, self.y), row(header, 200, self.y+50)])
        self.y += 135

    def bar(self, count, name, rush=False, carried=None):
        if rush:
            self.rows.append(row('免费十连', 100, self.y))
            self.y += 65
        self.rows.append(row(f'{count}抽', 225, self.y))
        if carried is not None:
            self.rows.append(row(f'已垫{carried}抽', 600, self.y))
        self.bars.append([180, self.y-25, 300, 50])
        self.names[self.y-25] = name
        self.y += 110

    def parse(self, slot, confirmed=False):
        def portrait(image, bar, rush, pulls):
            name = self.names[bar[1]]
            return {'kind': 'no_six' if not name else 'six', 'character': name}
        with patch.object(self.proto, 'find_bars', return_value=self.bars), \
             patch.object(screenshot, '_portrait', side_effect=portrait):
            result = screenshot.parse_screenshot(self.image, self.rows, None, slot, confirmed)
        return json.loads(json.dumps(result, ensure_ascii=False, allow_nan=False))

    def blocked(self, slot, code='screenshot_wrong_family', confirmed=False):
        with self.assertRaises(importer.ScreenshotImportError) as error:
            self.parse(slot, confirmed)
        self.assertEqual(error.exception.code, code)
        return str(error.exception)

    def test_similar_header_portraits_do_not_override_title(self):
        self.heading('致每一个飘游之愿', '合计30抽垫6同名池已抽30')
        self.assertIn('复刻池', self.blocked('debut', confirmed=True))
        self.rows.clear()
        self.heading('轻飘飘的信使', '合计30抽垫6')
        self.assertIn('轻飘飘的信使', self.blocked('reprint', confirmed=True))
        self.assertIsNone(self.parse('debut'))

    def test_only_active_tab_is_evidence(self):
        self.rows.extend([row('限定池', 100, 80), row('复刻池', 250, 80), row('庆典池', 520, 80)])
        self.image[111:116, 215:285] = 20
        self.heading('未识别卡头', '合计20抽垫0')
        self.assertIn('复刻池', self.blocked('debut'))
        self.image[111:116, 215:285] = 230
        for slot in ('debut', 'reprint'):
            self.blocked(slot, 'screenshot_confirm_family')
        self.bar(20, '伊冯')
        with patch('header_avatar.recover_header_banner',
                   return_value={'banner': '绚丽异彩', 'needs_review': False}):
            doc = self.parse('reprint', True)
        self.assertEqual(doc['specialPools']['reprint']['visits'][0]['up'], '伊冯')

    def test_celeb_dates_gifts_and_no_six_rush(self):
        self.summary('庆典', 132)
        self.rows.extend([row('2', 425, 175), row('出卡数', 425, 220),
                          row('66.0', 565, 175), row('六星平均', 565, 220)])
        self.heading('辉光庆典06月05日～05月14日', '合计132抽垫0')
        self.bar(70, '艾尔黛拉')
        self.rows.append(row('赠', 180, self.y-45))
        self.bar(62, '骏卫')
        self.bar(10, None, True)
        doc = self.parse('celebration')
        self.assertFalse(doc['pools'])
        self.assertEqual(doc['overview']['celebration']['K6'], 2)
        self.assertNotIn('character', doc['overview'])
        source = doc['specialPools']['celebration']
        self.assertNotIn('initialCopies', source)
        self.assertNotIn('freeAllowance', source)
        visit, = source['visits']
        self.assertEqual([e['at'] for e in visit['events']], [62, 132])
        self.assertEqual(visit['rushBatches'][0]['at'], 30)
        self.assertFalse(visit['rushBatches'][0]['events'])
        self.assertEqual(len(doc['screenshotEvidence']['cards'][0]['gifts']), 1)
        self.blocked('debut')

    def test_summary_column_gifts_and_three_independent_misses(self):
        self.summary('复刻', 540, '11 / 8')
        self.heading('绚丽异彩', '合计540抽垫1同名池已抽540')
        self.bar(1, None)
        for count in [45, 51, 19, 35, 26, 15, 69, 71, 69, 72, 67]:
            self.bar(count, '伊冯' if count in (45, 72, 67) else '骏卫')
        for _ in range(3):
            self.bar(10, None, True)
        doc = self.parse('reprint')
        self.assertEqual(doc['overview']['reprint']['N'], 540)
        visit, = doc['specialPools']['reprint']['visits']
        self.assertEqual([b['at'] for b in visit['rushBatches']], [30, 60, 90])
        self.assertEqual(visit['events'][-1]['at'], 539)
        self.rows[3]['text'] = '541抽'
        self.assertIn('汇总', self.parse('reprint')['specialPools']['reprint']['holdReason'])

    def test_chronological_reruns_pass_only_own_progress_and_water(self):
        self.summary('复刻', 120)
        self.heading('致每一个飘游之愿', '合计30抽垫6同名池已抽30')
        self.bar(6, None)
        self.bar(24, '洁尔佩塔', carried=41)
        self.bar(3, '黎风', True)
        self.heading('祖泉的新流', '合计30抽垫30同名池已抽30')
        self.bar(30, None)
        self.bar(7, '汤汤', True)
        self.heading('绚丽异彩', '合计60抽垫11同名池已抽60')
        self.bar(11, None)
        self.bar(49, '伊冯')
        self.bar(10, None, True)
        self.bar(10, None, True)
        v = self.parse('reprint')['specialPools']['reprint']['visits']
        self.assertEqual([p['openingPity'] for p in v], [0, 11, 41])
        self.assertEqual([p['progressBefore'] for p in v], [0, 0, 0])
        self.assertEqual(v[-1]['events'][0]['at'], 24)

    def test_reopened_series_missing_history_is_held(self):
        self.heading('绚丽异彩', '合计30抽垫0同名池已抽60')
        self.bar(30, '伊冯')
        self.bar(10, None, True)
        self.blocked('reprint', 'screenshot_confirm_family')
        first = self.parse('reprint', True)
        self.assertIn('同名池', first['specialPools']['reprint']['holdReason'])
        self.heading('绚丽异彩', '合计30抽垫0同名池已抽30')
        self.bar(30, '伊冯')
        self.bar(10, None, True)
        earlier, later = self.parse('reprint', True)['specialPools']['reprint']['visits']
        self.assertEqual(earlier['progressBefore'], 0)
        self.assertEqual(later['progressBefore'], 30)
        self.assertEqual(later['rushBatches'][0]['at'], 30)

    def test_repeated_hit_labels_preserve_intervals_and_ambiguity(self):
        self.heading('绚丽异彩', '合计30抽垫0同名池已抽30')
        self.bar(30, '伊冯')
        for n in [2, 2, 4]:
            self.bar(n, '骏卫', True)
        doc = self.parse('reprint', True)
        batch, = doc['specialPools']['reprint']['visits'][0]['rushBatches']
        self.assertEqual([h['at'] for h in batch['events']], [4, 6, 8])
        self.rows[1]['text'] = '合计60抽垫0同名池已抽60'
        self.rows[2]['text'] = '60抽'
        doc = self.parse('reprint', True)
        self.assertIn('批次', doc['specialPools']['reprint']['holdReason'])
        self.assertEqual([r['pulls'] for r in doc['screenshotEvidence']['cards'][0]['rush']], [2, 2, 4])

    def test_unnamed_40_is_not_a_single_interval_test(self):
        self.rows.append(row('2026年', 125, 200))
        self.bar(16, '黎风')
        self.bar(24, '骏卫')
        for slot in ('standard', 'reprint', 'debut', 'celebration'):
            self.assertIn('这张图可能是新手池，请确认导入窗口',
                          self.blocked(slot, 'screenshot_beginner_warning'))
        # A warning cannot substitute for the required debut details.
        invalid = self.parse('debut', True)
        invalid.update(source_sha256='synthetic', confirmFamily='这张图可能是新手池')
        with self.assertRaisesRegex(ValueError, '新手池'):
            importer.prepare_screenshot_group([invalid], ['debut'])
        for slot in ('beginner', 'standard'):
            visit, = self.parse(slot, slot == 'standard')['specialPools'][slot]['visits']
            self.assertEqual(visit['total'], 40)
        self.bar(40, '别礼')
        self.blocked('beginner', confirmed=True)
        self.assertEqual(self.parse('standard')['specialPools']['standard']['visits'][0]['total'], 80)

    def test_unnamed_regular_includes_tail(self):
        self.rows.append(row('2026年', 125, 200))
        self.bar(3, None)
        for n in (10, 9, 69, 50, 68):
            self.bar(n, '骏卫')
        self.blocked('beginner')
        visit, = self.parse('standard')['specialPools']['standard']['visits']
        self.assertEqual(visit['total'], 209)
        self.assertEqual([r['at'] for r in visit['events']], [68, 118, 187, 196, 206])

    def test_incomplete_beginner_not_silently_completed(self):
        self.rows.append(row('2026年', 125, 200))
        self.bar(12, '黎风')
        doc = self.parse('beginner')
        self.assertIn('不足', doc['specialPools']['beginner']['holdReason'])
        self.assertEqual(doc['screenshotEvidence']['cards'][0]['main'][0]['pulls'], 12)

    def test_header_total_missing_still_checks_known_titles(self):
        self.rows.append(row('辉光庆典06月05日', 160, 195))
        self.blocked('debut', confirmed=True)

    def test_color_bars_and_public_portraits_with_synthetic_text(self):
        import cv2
        from avatar_match import ASSETS
        items = json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))['characters']
        self.rows.append(row('2026年', 125, 200))
        pairs = [(3, None), (10, '黎风'), (9, '别礼'), (69, '骏卫'), (50, '余烬'), (68, '艾尔黛拉')]
        for i, (n, name) in enumerate(pairs):
            y = 285 + 115*i
            self.image[y-25:y+25, 175:335+n*5] = (130, 220, 35)
            self.image[y-35:y+35, 82:152] = 185
            if name:
                path = ASSETS/next(item['file'] for item in items if item['name'] == name)
                if not path.exists():
                    self.skipTest('公开头像模板未安装')
                avatar = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
                if avatar.shape[-1] == 4:
                    alpha = avatar[:, :, 3:4] / 255
                    avatar = (avatar[:, :, :3]*alpha + 235*(1-alpha)).astype(np.uint8)
                self.image[y-35:y+35, 82:152] = cv2.resize(avatar, (70, 70), interpolation=cv2.INTER_AREA)
            self.rows.append(row(str(n)+'抽', 217, y))
        doc = screenshot.parse_screenshot(self.image, self.rows, None, 'standard')
        visit, = doc['specialPools']['standard']['visits']
        self.assertEqual(visit['total'], 209)
        self.assertEqual([r['character'] for r in visit['events']], [name for _, name in pairs[:0:-1]])


if __name__ == '__main__':
    unittest.main()
