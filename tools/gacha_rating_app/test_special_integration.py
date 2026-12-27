"""Synthetic five-family imports, confirmation, scoring and local persistence."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import server
from importer import build_ledger, revalidate_current_ledger
from service import score_session_result, validate_ledger
from special_records import special_scoring_view
from test_record_import import api, api_row, convert, v3, v3_row
from test_service import document, handler


def synthetic_rows():
    rows = []
    for banner, count, name in [('熔火灼痕', 10, '莱万汀'), ('绚丽异彩', 12, '伊冯'),
                                ('辉光庆典', 12, '洁尔佩塔'), ('基础寻访', 3, None),
                                ('启程寻访', 40, '艾尔黛拉')]:
        for _ in range(count):
            rows.append(api_row(len(rows) + 1, banner=banner))
        if name:
            rows[-1].update(charName=name, rarity=6)
    return rows


def special(session):
    return special_scoring_view(session['documents'], session['ledger'])['character']['specialPools']


def independent_documents():
    docs = [document()]
    for i, (rule, count, who) in enumerate([
        ('reprint', 12, '伊冯'), ('celebration', 12, '洁尔佩塔'),
        ('standard', 3, None), ('beginner', 40, '艾尔黛拉')
    ], 1):
        visit = {'total': count, 'events': [{'at': count, 'character': who}] if who else [],
                 'rushBatches': []}
        if rule == 'reprint':
            visit.update(seriesId='绚丽异彩', up=who)
        docs.append({'file': rule + '.png', 'identity': docs[0]['identity'], 'source_sha256': str(i)*64,
                     'kind': 'special', 'screenshotFamily': rule, 'pools': [], 'issues': [],
                     'specialPools': {rule: {'completeHistory': True, 'initialPity': 0, 'visits': [visit]}}})
    return docs


class SpecialInputTests(unittest.TestCase):
    def test_verified_opening_and_confirmed_free_draws_are_not_rush(self):
        rows = synthetic_rows()
        rows[24]['freeDrawPositions'] = [5, 2]
        session = convert(api(rows[::-1]))
        frozen = deepcopy(session)
        value = special(session)['celebration']
        self.assertNotIn('initialCopies', value)
        self.assertEqual(value['freeDrawPositions'], [2, 5])
        self.assertEqual(value['visits'][0]['mainSeq'], list(range(23, 35)))
        self.assertEqual(value['visits'][0]['rushBatches'], [])
        self.assertEqual(session, frozen)
        session['ledger']['character']['specialPools'] = {'celebration': {'freeAllowance': 3}}
        updated = special(session)['celebration']
        self.assertEqual(updated['freeAllowance'], 3)
        self.assertNotIn('freeDrawPositions', updated)
        self.assertEqual(session['documents'], frozen['documents'])

    def test_celebration_without_reprint_keeps_the_ordinary_draw_order(self):
        session = convert(api([api_row(1), api_row(2, '莱万汀', 6, '辉光庆典'), api_row(3, '莱万汀', 6)]))
        data = special_scoring_view(session['documents'], session['ledger'])['character']
        self.assertEqual(data['pools'][0]['mainSeq'], [1, 3])
        self.assertEqual(data['specialPools']['celebration']['visits'][0]['mainSeq'], [2])
        self.assertNotIn('mainSeq', session['ledger']['character']['pools'][0])
        result = score_session_result(session['documents'], session['ledger'], {'enabled': False})
        self.assertFalse(result['character']['fourScores']['assumedOrder'])
        self.assertEqual(result['character']['specialPools']['celebration']['actual']['owned'], [0, 0])

    def test_opening_full_potential_excludes_overflow_only_from_effective_up(self):
        rows = [api_row(i, '莱万汀', 6) for i in range(1, 7)]
        rows.append(api_row(7, '莱万汀', 6, '辉光庆典'))
        session = convert(api(rows[::-1]))
        result = score_session_result(session['documents'], session['ledger'], {'enabled': False})
        actual = result['character']['specialPools']['celebration']['actual']
        self.assertEqual(actual['owned'], [6, 0])
        self.assertEqual((actual['effectiveUp'], actual['overflow'], actual['six']), (0, 1, 1))
        self.assertEqual(result['axes']['characterSix']['details']['comparison']['six'], 7)

    def test_hypothetical_six_cannot_change_earlier_celebration_ownership(self):
        from hypothesis import preview_hypothesis
        session = convert(api([api_row(1), api_row(2, '洁尔佩塔', 6, '辉光庆典')]))
        original = deepcopy(session)
        result = preview_hypothesis(session['documents'], session['ledger'], 'banner-0',
                                    'first-up-120', choices={'80': '艾尔黛拉'})
        for outcome in ('before', 'after'):
            data = result[outcome]['character']
            self.assertFalse(data['fourScores']['assumedOrder'])
            self.assertEqual(data['specialPools']['celebration']['actual']['owned'], [0, 0])
        self.assertEqual(session, original)

    def test_single_missing_gift_only_at_an_unambiguous_node(self):
        for name, count, family in [('辉光庆典', 120, 'celebration'), ('绚丽异彩', 240, 'reprint')]:
            rows = [api_row(i, banner=name) for i in range(1, count+1)]
            rows.append(api_row(count+2, banner=name))
            verified = convert(api(rows))
            gap, = verified['documents'][0]['sourceSequenceGaps']
            self.assertEqual(gap['classification'], 'omitted-reward-slot-at-confirmed-node')
            visit, = special(verified)[family]['visits']
            self.assertEqual(visit['total'], count+1)
            self.assertEqual(visit['events'], [])
            rows[-1].update(seqId=str(count+3))
            self.assertIn('缺号', special(convert(api(rows)))[family]['holdReason'])
            rows[-1].update(seqId=str(count+2))
            rows.insert(-1, api_row(count+1, banner=name, kind='gift'))
            rows[-1].update(seqId=str(count+3))
            self.assertIn('缺号', special(convert(api(rows)))[family]['holdReason'])

    def test_celebration_120_gift_is_not_random_or_rush_or_a_ticket(self):
        rows = [api_row(i, banner='辉光庆典') for i in range(1, 131)]
        for row in rows[30:40]:
            row['isFree'] = True
        rows[31].update(charName='洁尔佩塔', rarity=6)
        for pos in (60, 120):
            rows[pos + 9].update(charName='骏卫', rarity=6)
        rows.append(api_row(131, '莱万汀', 6, '辉光庆典', kind='gift_char'))
        session = convert(api(rows))
        celebration = special(session)['celebration']
        self.assertNotIn('freeAllowance', celebration)
        self.assertNotIn('freeDrawPositions', celebration)
        visit, = celebration['visits']
        self.assertEqual(visit['total'], 120)
        self.assertEqual([e['at'] for e in visit['events']], [60, 120])
        rush, = visit['rushBatches']
        self.assertEqual(rush['at'], 30)
        self.assertEqual(rush['events'], [{'character': '洁尔佩塔', 'seq': 32}])
        item, = session['documents'][0]['auxiliaryRecords']
        self.assertEqual((item['main'], item['rush'], item['six'], len(item['rewards'])), (120, 10, 3, 1))
        result = score_session_result(session['documents'], session['ledger'], {'enabled': False})
        actual = result['character']['specialPools']['celebration']['actual']
        self.assertEqual((actual['effectiveUp'], actual['gifts'], actual['forced']), (2, 1, 0))
        self.assertEqual(result['axes']['characterSix']['details']['comparison']['six'], 3)

    def test_free_metadata_in_batch_and_v3_definitions(self):
        batch = {'1': {'seq': 1, 'p': '辉光庆典', 'c': [['莱万汀', 5, 1, 0]], 'freeAllowance': 1}}
        structured = v3([{'id': 'joint', 'name': '辉光庆典', 'freeAllowance': 1}],
                        [v3_row('joint', 1, '莱万汀', 6)])
        for source in [batch, structured]:
            self.assertEqual(special(convert(source))['celebration']['freeAllowance'], 1)

    def test_unknown_or_conflicting_fields_do_not_become_free_draws(self):
        session = convert(api(synthetic_rows()))
        for values in [{'freeDrawPositions': [1, 1]}, {'freeDrawPositions': [False]},
                       {'freeAllowance': -1}, {'freeAllowance': 3, 'freeDrawPositions': [1]},
                       {'freeAllowance': 10001}]:
            session['ledger']['character']['specialPools'] = {'celebration': values}
            with self.assertRaisesRegex(ValueError, '庆典'):
                validate_ledger(session['ledger'])
        for x in ([13], [0], [2, 2]):
            rows = synthetic_rows()
            rows[23]['freeDrawPositions'] = x
            self.assertIn('免费主抽', special(convert(api(rows)))['celebration']['holdReason'])
        rows = synthetic_rows()
        rows[23]['freeAllowance'], rows[24]['freeAllowance'] = 2, 3
        self.assertIn('冲突', special(convert(api(rows)))['celebration']['holdReason'])

    def test_duplicate_or_unconfirmed_family_does_not_override_other_evidence(self):
        docs = independent_documents()
        docs.append(deepcopy(docs[1]))
        docs[2]['specialPools']['celebration'] = {'holdReason': '未确认开池'}
        value = special({'documents': docs, 'ledger': build_ledger(docs)})
        self.assertIn('重叠', value['reprint']['holdReason'])
        self.assertEqual(value['celebration'], {'holdReason': '未确认开池'})
        self.assertEqual(value['beginner']['visits'][0]['total'], 40)


class SpecialPersistenceTests(unittest.TestCase):
    def check_result(self, result):
        self.assertEqual(len(result['planning']['pools']), 1)
        self.assertEqual(set(result['character']['specialPools']),
                         {'reprint', 'celebration', 'standard', 'beginner'})
        for axis, key in [('up', 'up'), ('characterSix', 'characterSix'), ('limited', 'catalog')]:
            comparison = result['axes'][axis]['details']['comparison']
            views = result['character']['fourScores']['views']
            self.assertEqual(views['mixed'][key]['details']['comparison'], comparison)
            self.assertAlmostEqual(comparison['expected'] - comparison['actual'], comparison['delta'])
            self.assertAlmostEqual(comparison['actual'], 65 / 4 if key == 'characterSix' else 22)
        self.assertNotIn('comparison', result['axes']['five'].get('details', {}))
        self.assertNotIn('comparison', views['mixed']['limited'].get('details', {}))

    def test_screenshot_choices_survive_revalidation_and_do_not_replace_visits(self):
        docs = independent_documents()
        original = deepcopy(docs)
        ledger = build_ledger(docs)
        ledger['character']['specialPools'] = {'celebration': {'freeAllowance': 2}}
        saved = revalidate_current_ledger(docs, ledger)
        result = score_session_result(docs, saved, {'enabled': False})
        self.assertEqual(saved['character']['specialPools'], ledger['character']['specialPools'])
        self.assertEqual(docs, original)
        self.assertEqual(len(saved['character']['pools']), 1)
        self.check_result(result)

    def test_desktop_import_edit_reopen_restore(self):
        rows = synthetic_rows()
        with tempfile.TemporaryDirectory() as directory, patch.object(server, 'DATA', Path(directory)):
            code, session = handler('POST', '/api/records/import',
                                    {'name': 'synthetic.json', 'text': json.dumps(api(rows))})
            self.assertEqual(code, 200, session)
            raw = deepcopy(session['documents'])
            self.assertNotIn('specialPools', session['ledger']['character'])
            session['ledger']['character']['specialPools'] = {'celebration': {'freeDrawPositions': [2, 5]}}
            session['revision'] += 1
            code, edited = handler('POST', '/api/score', {'session': session, 'expectedRevision': 1})
            self.assertEqual(code, 200, edited)
            self.check_result(edited['result'])
            code, opened = handler('GET', '/api/sessions/' + session['id'])
            self.assertEqual(code, 200, opened)
            self.assertEqual(opened['documents'], raw)
            self.assertEqual(opened['ledger']['character']['specialPools'], session['ledger']['character']['specialPools'])
            self.check_result(opened['result'])
            opened.pop('result')
            code, restored = handler('POST', '/api/restore', opened)
            self.assertEqual(code, 200, restored)
            self.assertNotEqual(restored['id'], session['id'])
            self.assertEqual(restored['documents'], raw)
            self.check_result(restored['result'])


if __name__ == '__main__':
    unittest.main()
