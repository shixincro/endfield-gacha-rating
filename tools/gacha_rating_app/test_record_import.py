"""Synthetic exports only; no player fixtures or private source files."""
import json
import unittest

from importer import revalidate_current_ledger
from record_import import import_record_text
from service import score_session_result


def api_row(seq, name='四星角色', rarity=4, banner='熔火灼痕', weapon=False, **extra):
    return {'seqId':str(seq),'gachaTs':str(seq),'poolId':banner,'poolName':banner,
            'weaponName' if weapon else 'charName':name,'rarity':rarity,'isFree':False, **extra}


def api(rows, **extra):
    return {'code':0,'data':{'list':rows,'hasMore':False,'nickName':'演示账号',**extra}}


def convert(source, **kwargs):
    result=import_record_text(json.dumps(source,ensure_ascii=False),'synthetic.json',**kwargs)
    result['ledger']=revalidate_current_ledger(result['documents'],result['ledger'])
    return result


def issues(session):
    ledger=session['ledger']
    return [item for group in [ledger,ledger['character'],ledger.get('weapon') or {},*ledger['character']['pools']]
            for item in group.get('issues',[])]


def v3(definitions, rows):
    return {'formatId':'internal_json_v3','accounts':[{'gameUid':'demo-account','nickName':'演示账号'}],
            'pools':definitions,'history':rows}


def v3_row(pid, seq, name='四星角色', rarity=4, **extra):
    return {'poolId':pid,'seqId':str(seq),'id':f'{pid}:{seq}','name':name,'rarity':rarity,
            'isFree':False,'gameUid':'demo-account','timestamp':'2026-01-22T12:00:00+08:00',**extra}


class RecordImportTests(unittest.TestCase):
    def test_bhaoo_local_file_keeps_gifts_and_rush_separate_from_draws(self):
        character_id, weapon_id = 'special_char_demo', 'weponbox_demo'
        character = [api_row(seq, poolId=character_id) for seq in range(1, 252)]
        character[19].update(charName='莱万汀', rarity=6, kind='draw')
        for row in character[30:40]:
            row.update(isFree=True, kind='draw')
        character[36].update(charName='莱万汀', rarity=6)
        character[70].update(charName='', rarity=None, kind='gift_intel_book', nameText='寻访情报书')
        character.append(api_row(252, '', 6, poolId=character_id, kind='gift_char_token', nameText='莱万汀的信物'))
        weapon = [api_row(seq, '四星武器', 4, '熔铸申领', weapon=True, poolId=weapon_id)
                  for seq in range(1, 183)]
        weapon[9].update(weaponName='熔铸火焰', rarity=6, kind='draw')
        weapon[100].update(weaponName='', rarity=6, kind='gift_weapon_box', nameText='补充武库箱')
        weapon[-1].update(weaponName='熔铸火焰', rarity=6, kind='gift_weapon')
        source = {'character_max_seqid': '252', 'weapon_max_seqid': '182',
                  'character': {'E_CharacterGachaPoolType_Special': character[::-1]},
                  'weapon': {weapon_id: weapon[::-1]}}
        session = convert(source)
        self.assertEqual(session['importMethod'], 'bhaoo-endfield-gacha-json')
        self.assertEqual(session['importSummary']['sourceRows'], 434)
        pool = session['ledger']['character']['pools'][0]
        self.assertEqual((pool['total'], pool['rushUsed'], pool['rushAt'], pool['quota']), (240, True, 30, 8960))
        self.assertEqual([e['at'] for e in pool['events']], [20])
        self.assertEqual([e['character'] for e in pool['rush']], ['莱万汀'])
        self.assertEqual(len(pool['tokens']), 1)
        result_weapon = session['ledger']['weapon']
        self.assertEqual((result_weapon['N'], result_weapon['K6'], result_weapon['KU']), (180, 1, 1))
        section = result_weapon['sections'][0]
        self.assertEqual([gift['at'] for gift in section['excludedRewards']], [100, 180])
        self.assertEqual([gift['at'] for gift in section['signatureGifts']], [180])
        self.assertEqual(session['documents'][0]['sourceExport'], source)

    def test_bhaoo_webdav_bundle_uses_game_role_and_auxiliary_categories(self):
        source = {'schema_version': 1, 'account': {'uid': 'login-id', 'provider': 'gryphline',
                   'roleId': {'roleId': 'game-id', 'nickName': '演示账号', 'serverName': '亚服'}},
                  'character': {
                      'E_CharacterGachaPoolType_Special': [api_row(1, '莱万汀', 6, poolId='special')],
                      'E_CharacterGachaPoolType_Rerun': [api_row(2, '莱万汀', 6, poolId='rerun')],
                      'E_CharacterGachaPoolType_Joint': [api_row(3, '莱万汀', 6, poolId='joint')],
                      'E_CharacterGachaPoolType_Standard': [api_row(4, poolId='standard')],
                      'E_CharacterGachaPoolType_Beginner': [api_row(5, poolId='beginner')],
                  }, 'weapon': {}, 'character_rerun_info': {'rerun': 300}}
        session = convert(source)
        self.assertEqual(session['ledger']['identity'], {'uid': 'game-id', 'name': '演示账号', 'server': '亚服'})
        self.assertEqual([p['total'] for p in session['ledger']['character']['pools']], [1])
        auxiliary = session['documents'][0]['auxiliaryRecords']
        self.assertEqual([(p['scoreScope'], p['main']) for p in auxiliary], [
            ('auxiliary-reprint', 1), ('auxiliary-celebration', 1),
            ('auxiliary-character', 1), ('auxiliary-character', 1),
        ])

    def test_bhaoo_partial_export_does_not_use_watermark_as_draw_count(self):
        source = {'character_max_seqid': '8500', 'character': {'E_CharacterGachaPoolType_Special': [
            api_row(500, poolId='special'),
        ]}}
        session = convert(source)
        pool = session['ledger']['character']['pools'][0]
        self.assertEqual(pool['total'], 1)
        self.assertIsNone(pool['initialPity'])
        self.assertIsNone(pool['tail'])
        self.assertFalse(session['ledger']['character']['completeHistory'])

    def test_bhaoo_explicit_draw_is_not_treated_as_an_extra_reward(self):
        rows = [api_row(seq, poolId='special', kind='draw') for seq in range(1, 242)]
        for row in rows[-11:]:
            row['gachaTs'] = '241'
        for seq in (40, 80, 120, 160, 200, 241):
            rows[seq - 1].update(charName='莱万汀', rarity=6)
        session = convert({'character': {'E_CharacterGachaPoolType_Special': rows}, 'weapon': {}})
        pool = session['ledger']['character']['pools'][0]
        self.assertEqual((pool['total'], pool['events'][-1]['at']), (241, 241))
        self.assertEqual(session['documents'][0]['importAudit'][0]['rewards'], [])

    def test_bhaoo_rejects_duplicate_sequences_and_invalid_bundle(self):
        source = {'character': {'E_CharacterGachaPoolType_Special': [api_row(1), api_row(1)]}, 'weapon': {}}
        with self.assertRaisesRegex(ValueError, '序号重复'):
            convert(source)
        with self.assertRaisesRegex(ValueError, 'WebDAV'):
            convert({**source, 'schema_version': 2, 'account': {'roleId': {}}})

    def test_txt_and_bare_batch_json_use_shifted_rarity(self):
        batch={'1':{'p':'熔火灼痕','c':[['莱万汀',5,1,0]]},
               '2':{'p':'熔铸申领','c':[['熔铸火焰',5,1]]}}
        left=import_record_text('1,熔火灼痕,莱万汀-5-1-0\n2,熔铸申领,熔铸火焰-5-1','demo.txt')
        right=convert(batch)
        for session in (left,right):
            self.assertEqual(session['ledger']['character']['pools'][0]['events'][0]['character'],'莱万汀')
            self.assertEqual(session['ledger']['weapon']['KU'],1)
            self.assertEqual(session['ledger']['weapon']['potentialConfig']['totalTypes'],1)
            self.assertFalse(session['ledger']['character']['completeHistory'])

    def test_wrapped_batches_and_mixed_metadata_are_supported(self):
        source={'info':{'uid':'demo-account','channel':'test'},'data':{
            '1':{'p':'熔火灼痕','pi':'a','ci':'character','seq':1,'c':[['莱万汀',5,1,0]]},
            '2':{'p':'轻飘飘的信使','s':'unknown','c':[['洁尔佩塔',5,0,0]]}}}
        session=convert(source)
        self.assertEqual(len(session['ledger']['character']['pools']),2)
        self.assertFalse(session['ledger']['character']['completeHistory'])
        self.assertTrue(any('没有抽取序号' in w for w in session['importSummary']['warnings']))

    def test_kwer_signed_json_preserves_account_and_accepts_weapon_fourth_column(self):
        source = {'info': {'uid': 'synthetic-kwer-game-id', 'channel': 'bilibili',
                           'export_app': 'endgacha', 'export_type': 'gacha', 'verify': 'synthetic-signature'},
                  'data': {
                      '1769048189.004': {'p': '熔火灼痕', 'pi': 'special', 'seq': '3',
                                         'c': [['四星角色', 3, 0, 0], ['五星角色', 4, 0, 0], ['莱万汀', 5, 1, 0]]},
                      '1769059719.34': {'p': '熔铸申领', 'pi': 'weponbox_1_0_1', 'ci': '__weapon',
                                        'seq': '2', 'c': [['四星武器', 3, 0, 0], ['熔铸火焰', 5, 1, 0]]},
                  }}
        session = convert(source)
        self.assertEqual(session['importMethod'], 'timestamp-batch-json')
        self.assertEqual(session['ledger']['identity']['uid'], 'synthetic-kwer-game-id')
        self.assertEqual(session['ledger']['identity']['server'], 'bilibili')
        self.assertEqual(session['documents'][0]['sourceExport'], source)
        self.assertEqual(session['ledger']['character']['pools'][0]['events'][0]['at'], 3)
        self.assertEqual(session['ledger']['weapon']['KU'], 1)

    def test_kwer_missing_character_rush_flag_preserves_raw_rows_and_weapon_scores(self):
        text = '1769048189.004,熔火灼痕,四星-角色-3-1@莱万汀-5-1\n1769059719.34,熔铸申领,四星-武器-3-0-0@熔铸火焰-5-1'
        batch = {'1769048189.004': {'p': '熔火灼痕', 'seq': '2',
                                    'c': [['四星-角色', 3, 1], ['莱万汀', 5, 1, None]]},
                 '1769059719.34': {'p': '熔铸申领', 'seq': '2',
                                   'c': [['四星-武器', 3, 0, 0], ['熔铸火焰', 5, 1]]}}
        for exported in (text, json.dumps(batch, ensure_ascii=False)):
            session = import_record_text(exported, 'kwer-synthetic.txt')
            document = session['documents'][0]
            ledger = revalidate_current_ledger(session['documents'], session['ledger'])
            pool = ledger['character']['pools'][0]
            self.assertEqual((pool['total'], pool['rushUsed'], pool['tail'], pool['events']), (None, None, None, []))
            self.assertEqual([(row['name'], row['isRush']) for row in document['sourceRows'][:2]],
                             [('四星-角色', None), ('莱万汀', None)])
            self.assertIn('structured_rush_flag_missing', [issue['code'] for issue in pool['issues']])
            self.assertFalse(ledger['character']['completeHistory'])
            self.assertEqual((ledger['weapon']['N'], ledger['weapon']['KU']), (2, 1))
            scores = score_session_result(session['documents'], ledger, {'enabled': False})
            self.assertIsNone(scores['axes']['characterSix']['score'])
            self.assertIsNotNone(scores['axes']['signature']['score'])

    def test_kwer_character_txt_keeps_explicit_rush_and_rejects_weapon_rush(self):
        regular = '@'.join(['四星角色-3-0-0'] * 29 + ['莱万汀-5-1-0'])
        rush = '@'.join(['四星角色-3-0-1'] * 9 + ['莱万汀-5-1-1'])
        session = import_record_text(f'1,熔火灼痕,{regular}\n2,熔火灼痕,{rush}', 'kwer.txt')
        pool = session['ledger']['character']['pools'][0]
        self.assertEqual((pool['total'], pool['rushUsed'], pool['rushAt']), (30, True, 30))
        with self.assertRaisesRegex(ValueError, '武器记录不能标为角色加急'):
            import_record_text('3,熔铸申领,熔铸火焰-5-1-1', 'kwer.txt')

    def test_batch_txt_preserves_unnamed_reward_and_weapon_record(self):
        draws = '@'.join(['四星角色-3-0-0'] * 59 + ['莱万汀-5-1-0'])
        text = f'1,熔火灼痕,{draws}\n2,熔火灼痕,-2-0-0\n3,熔铸申领,-5-1'
        session = import_record_text(text, 'kwer.txt')
        self.assertEqual(session['ledger']['character']['pools'][0]['total'], 60)
        audit = session['documents'][0]['importAudit']
        self.assertEqual(audit[0]['rewards'][0]['kind'], 'next-banner-ticket')
        self.assertEqual(session['ledger']['weapon']['N'], 1)
        self.assertIsNone(session['ledger']['weapon']['KU'])

    def test_kwer_auxiliary_rows_missing_rush_show_unknown_counts(self):
        session = import_record_text('1,熔火灼痕,莱万汀-5-1-0\n2,基础寻访,余烬-5-1', 'kwer.txt')
        item, = session['documents'][0]['auxiliaryRecords']
        self.assertEqual([item[key] for key in ('main', 'rush', 'six', 'five')], [None] * 4)
        self.assertEqual(item['pendingRows'][0]['name'], '余烬')
        self.assertEqual(session['ledger']['character']['pools'][0]['total'], 1)

    def test_official_batches_recognize_signature_weapons_across_banner_versions(self):
        pools = [
            ('绘涂申领', '艺术暴君'), ('点绘申领', '艺术暴君'),
            ('迅行申领', '使命必达'), ('疾行申领', '使命必达'), ('飘行申领', '使命必达'),
            ('新芽申领', '落草'), ('细枝申领', '落草'),
            ('月映申领', '唤月'), ('恣游申领', '甜美交易'),
        ]
        source = {f'{i}.01': {'p': banner, 'pi': f'weapon-{i}', 'ci': '__weapon', 'seq': str(i * 10),
                              'c': [[up, 5, 1]] + [['四星武器', 3, 0] for _ in range(9)]}
                  for i, (banner, up) in enumerate(pools, 1)}
        session = convert(source)
        weapon = session['ledger']['weapon']
        self.assertEqual((weapon['N'], weapon['K6'], weapon['KU']), (90, 9, 9))
        self.assertEqual([(section['banner'], section['up']) for section in weapon['sections']], pools)
        self.assertNotIn('structured_weapon_up_unknown', [item['code'] for item in weapon['issues']])

    def test_api_json_inside_txt_and_sixty_ticket(self):
        rows=[api_row(n) for n in range(1,61)]
        rows[39]['charName']='莱万汀';rows[39]['rarity']=6
        rows.append(api_row(61,'未知角色',3))
        session=import_record_text(json.dumps(api(rows),ensure_ascii=False),'demo.txt')
        pool=session['ledger']['character']['pools'][0]
        self.assertEqual(pool['total'],60)
        self.assertEqual(pool['quota'],59*20+2000)
        self.assertEqual(len(session['documents'][0]['importAudit'][0]['rewards']),1)
        self.assertEqual(session['importMethod'],'api-list-json')

    def test_unknown_three_star_outside_reward_boundary_is_blocked(self):
        session=convert(api([api_row(1,'未知角色',3)]))
        self.assertIn('structured_ambiguous_row',[i['code'] for i in issues(session)])

    def test_enduid_ticket_does_not_count_as_draw_and_opening_unknown(self):
        rows=[api_row(n,banner='冬猎') for n in range(100,160)]
        rows[20].update(charName='提弗洛斯',rarity=6)
        rows.append(api_row(160,'寻访情报书',None,banner='冬猎',kind='gift_intel_book'))
        session=convert({'uid':'demo-account','data_time':1,'data':{'角色寻访-冬猎':rows}})
        pool=session['ledger']['character']['pools'][0]
        self.assertEqual(pool['total'],60)
        self.assertFalse(session['ledger']['character']['completeHistory'])
        self.assertIsNone(pool['initialPity'])

    def test_unknown_opening_with_no_six_does_not_invent_known_tail(self):
        session=convert({'uid':'demo-account','data':{'角色寻访-冬猎':[api_row(99,banner='冬猎')]}})
        pool=session['ledger']['character']['pools'][0]
        self.assertIsNone(pool['initialPity'])
        self.assertIsNone(pool['tail'])

    def test_v3_explicit_gifts_override_shifted_source_nodes(self):
        definition={'id':'w','name':'熔铸申领','type':'weapon','up_character':'熔铸火焰','isLimitedWeapon':True}
        rows=[v3_row('w',n,name='四星武器') for n in range(1,171)]
        rows[9].update(name='熔铸火焰',rarity=6)
        rows.append(v3_row('w',171,'熔铸火焰',6,specialType='gift'))
        session=convert(v3([definition],rows))
        w=session['ledger']['weapon']
        self.assertEqual((w['N'],w['K6'],w['KU']),(170,1,1))
        self.assertEqual(w['potentialConfig']['counts'],[1,0,0,0,0])
        self.assertTrue(any('偏离固定节点' in m for m in session['importSummary']['warnings']))

    def test_nameless_eleventh_weapon_reward_is_separate(self):
        definition={'id':'w','name':'幽寒申领','type':'weapon','up_character':'寒夜幽影'}
        rows=[v3_row('w',n,'四星武器',4,batchId=f'b{(n-1)//10}') for n in range(1,181)]
        rows[9].update(name='寒夜幽影',rarity=6)
        rows.append(v3_row('w',181,'',None,batchId='b17'))
        session=convert(v3([definition],rows))
        w=session['ledger']['weapon']
        self.assertEqual((w['N'],w['K6'],w['KU']),(180,1,1))
        self.assertEqual(w['potentialConfig']['counts'][0],1)
        self.assertEqual(w['sections'][0]['signatureGifts'][0]['at'],180)

    def test_nameless_eleventh_character_token_is_not_six(self):
        rows=[v3_row('c',n,'四星角色',4,batchId=f'b{(n-1)//10}') for n in range(1,241)]
        for n in (40,100,160,220):rows[n-1].update(name='莱万汀',rarity=6)
        rows.append(v3_row('c',241,'',None,batchId='b23'))
        session=convert(v3([{'id':'c','name':'熔火灼痕','type':'limited','up_character':'莱万汀'}],rows))
        p=session['ledger']['character']['pools'][0]
        self.assertEqual(p['total'],240)
        self.assertEqual(len(p['events']),4)
        self.assertEqual(len(p['tokens']),1)

    def test_source_up_conflicts_are_rejected(self):
        for definition in [{'id':'c','name':'熔火灼痕','type':'limited','up_character':'余烬'},
                           {'id':'w','name':'雷鸣申领','type':'weapon','up_character':'楔子'}]:
            with self.assertRaisesRegex(ValueError,'冲突'):
                convert(v3([definition],[v3_row(definition['id'],1)]))

    def test_unknown_six_weapon_never_scores_as_definite_off_banner(self):
        session=convert(api([api_row(1,'',6,banner='熔铸申领',weapon=True)]))
        self.assertIsNone(session['ledger']['weapon']['KU'])
        self.assertIsNone(session['ledger']['weapon']['sections'][0]['eventsNewestFirst'][0]['isUp'])
        self.assertIn('structured_weapon_identity_unknown',[i['code'] for i in issues(session)])
        result=score_session_result(session['documents'],session['ledger'],{'enabled':False})
        self.assertIsNone(result['axes']['signature']['score'])

    def test_unknown_weapon_up_is_kept_unscored(self):
        session=convert(api([api_row(1,'六星武器',6,banner='未收录申领',weapon=True)]))
        self.assertIsNone(session['ledger']['weapon']['KU'])
        self.assertIn('structured_weapon_up_unknown',[i['code'] for i in issues(session)])

    def test_internal_sequence_gaps_block_instead_of_becoming_draw_two(self):
        for seq in (3,6):
            session=convert(api([api_row(1),api_row(seq,'莱万汀',6)]))
            self.assertFalse(session['ledger']['character']['completeHistory'])
            self.assertIsNone(session['ledger']['character']['pools'][0]['initialPity'])
            self.assertIn('structured_history_gap',[i['code'] for i in issues(session)])
            result=score_session_result(session['documents'],session['ledger'],{'enabled':False})
            self.assertIsNone(result['axes']['up']['score'])

    def test_weapon_sequence_gap_does_not_clear_character_initial_collection(self):
        rows=[api_row(1,'莱万汀',6),api_row(1,'四星武器',4,banner='熔铸申领',weapon=True),
              api_row(3,'熔铸火焰',6,banner='熔铸申领',weapon=True)]
        session=convert(api(rows))
        self.assertTrue(session['ledger']['character']['completeHistory'])
        self.assertEqual(session['ledger']['character']['initialOwned'],[])
        self.assertIn('structured_history_gap',[i['code'] for i in session['ledger']['weapon']['issues']])

    def test_single_missing_reward_slot_follows_confirmed_import_policy(self):
        rows=[api_row(n) for n in range(1,61)]+[api_row(62)]
        rows[39].update(charName='莱万汀',rarity=6)
        session=convert(api(rows))
        self.assertNotIn('structured_history_gap',[i['code'] for i in issues(session)])
        gap=session['documents'][0]['sourceSequenceGaps'][0]
        self.assertEqual(gap['classification'],'omitted-reward-slot-at-confirmed-node')
        self.assertEqual(gap['rewardKind'],'next-banner-ticket')
        self.assertEqual(session['ledger']['character']['pools'][0]['total'],61)
        self.assertTrue(session['ledger']['character']['completeHistory'])
        self.assertTrue(any('1处节点缺号' in warning for warning in session['importSummary']['warnings']))
        self.assertFalse(any('未解释' in warning or '水位保持未知' in warning for warning in session['importSummary']['warnings']))

    def test_existing_ticket_prevents_another_missing_slot_from_becoming_reward(self):
        rows=[api_row(n) for n in range(1,61)]+[api_row(61,'未知角色',3),api_row(63)]
        session=convert(api(rows))
        gap=session['documents'][0]['sourceSequenceGaps'][0]
        self.assertEqual(gap['rewardInferenceBlockedBy'],'existing-reward')
        self.assertIn('structured_history_gap',[i['code'] for i in issues(session)])

    def test_unknown_opening_does_not_make_observed_sixty_a_known_reward_node(self):
        rows=[api_row(n,banner='冬猎') for n in range(100,160)]+[api_row(161,banner='冬猎')]
        session=convert(api(rows))
        self.assertIn('structured_history_gap',[i['code'] for i in issues(session)])
        self.assertFalse(any(g['classification']=='omitted-reward-slot-at-confirmed-node'
                             for g in session['documents'][0]['sourceSequenceGaps']))

    def test_earlier_unknown_gap_prevents_later_sixty_reward_inference(self):
        rows=[api_row(n) for n in range(1,11)]+[api_row(n) for n in range(12,62)]+[api_row(63)]
        session=convert(api(rows))
        self.assertTrue(all(g['classification']=='unknown-missing-entries'
                            for g in session['documents'][0]['sourceSequenceGaps']))

    def test_two_missing_slots_at_reward_node_remain_unknown(self):
        session=convert(api([api_row(n) for n in range(1,61)]+[api_row(63)]))
        self.assertIn('structured_history_gap',[i['code'] for i in issues(session)])

    def test_switching_pool_assigns_omitted_reward_to_previous_pool(self):
        rows=[api_row(n) for n in range(1,61)]+[api_row(62,'洁尔佩塔',6,banner='轻飘飘的信使')]
        rows[39].update(charName='莱万汀',rarity=6)
        session=convert(api(rows))
        gap=session['documents'][0]['sourceSequenceGaps'][0]
        self.assertEqual((gap['rewardBanner'],gap['rewardAt']),('熔火灼痕',60))
        self.assertEqual(session['ledger']['character']['pools'][1]['total'],1)

    def test_missing_weapon_gift_does_not_duplicate_fixed_node_inference(self):
        rows=[api_row(n,'四星武器',4,banner='行舟申领',weapon=True) for n in range(1,181)]
        rows[9].update(weaponName='孤舟',rarity=6)
        rows.append(api_row(182,'四星武器',4,banner='行舟申领',weapon=True))
        session=convert(api(rows))
        w=session['ledger']['weapon']
        self.assertEqual((w['N'],w['K6'],w['KU']),(181,1,1))
        self.assertEqual(len(w['sections'][0]['signatureGifts']),1)
        self.assertEqual(w['potentialConfig']['counts'],[1,0,0,0,0])
        self.assertEqual(w['sections'][0]['signatureGifts'][0]['classificationMethod'],'user-confirmed-single-missing-reward-slot')

    def test_existing_shifted_explicit_weapon_gift_prevents_duplicate_reward(self):
        definition={'id':'w','name':'熔铸申领','type':'weapon','up_character':'熔铸火焰'}
        rows=[v3_row('w',n,'四星武器',4) for n in range(1,171)]
        rows[9].update(name='熔铸火焰',rarity=6)
        rows.append(v3_row('w',171,'熔铸火焰',6,specialType='gift'))
        rows.extend(v3_row('w',n,'四星武器',4) for n in range(172,182))
        rows.append(v3_row('w',183,'四星武器',4))
        session=convert(v3([definition],rows))
        gap=session['documents'][0]['sourceSequenceGaps'][0]
        self.assertEqual(gap['rewardInferenceBlockedBy'],'existing-reward')
        self.assertEqual(len(session['ledger']['weapon']['sections'][0]['signatureGifts']),1)
        self.assertEqual(session['ledger']['weapon']['N'],181)

    def test_missing_character_token_does_not_duplicate_fixed_node_token(self):
        rows=[api_row(n) for n in range(1,241)]+[api_row(242)]
        for n in (40,100,160,220):rows[n-1].update(charName='莱万汀',rarity=6)
        session=convert(api(rows))
        p=session['ledger']['character']['pools'][0]
        self.assertEqual((p['total'],len(p['events']),len(p['tokens'])),(241,4,1))
        self.assertEqual(session['documents'][0]['sourceSequenceGaps'][0]['rewardKind'],'character-token')

    def test_missing_supply_box_never_creates_a_signature_weapon(self):
        rows=[api_row(n,'四星武器',4,banner='行舟申领',weapon=True) for n in range(1,101)]
        rows[9].update(weaponName='孤舟',rarity=6)
        rows.append(api_row(102,'四星武器',4,banner='行舟申领',weapon=True))
        session=convert(api(rows))
        w=session['ledger']['weapon']
        self.assertEqual(w['potentialConfig']['counts'],[0,0,0,0,0])
        self.assertFalse(w['sections'][0]['signatureGifts'])
        self.assertEqual(session['documents'][0]['sourceSequenceGaps'][0]['rewardKind'],'weapon-supply-box')

    def test_standard_pool_does_not_have_limited_reward_nodes(self):
        rows=[api_row(n,banner='基础寻访') for n in range(1,61)]+[api_row(62,'莱万汀',6)]
        session=convert(api(rows))
        self.assertFalse(session['documents'][0]['sourceSequenceGaps'][0].get('candidateReward',False))
        self.assertFalse(session['ledger']['character']['completeHistory'])

    def test_unresolved_gap_revokes_inferred_milestone_gifts(self):
        rows=[api_row(n,'四星武器',4,banner='行舟申领',weapon=True) for n in range(1,182) if n!=10]
        rows[20].update(weaponName='孤舟',rarity=6)
        session=convert(api(rows))
        w=session['ledger']['weapon']
        self.assertNotIn('potentialConfig',w)
        self.assertFalse(w['sections'][0]['signatureGifts'])

    def test_v3_per_pool_sequence_reset_does_not_hide_internal_gap(self):
        definitions=[{'id':'a','name':'熔火灼痕','type':'limited'}, {'id':'b','name':'轻飘飘的信使','type':'limited'}]
        rows=[v3_row('a',1),v3_row('a',3,'莱万汀',6),v3_row('b',1),v3_row('b',2,'洁尔佩塔',6)]
        session=convert(v3(definitions,rows))
        self.assertFalse(session['ledger']['character']['completeHistory'])
        self.assertIn('structured_history_gap',[i['code'] for i in issues(session)])

    def test_v3_global_sequences_interleaved_with_standard_are_not_gaps(self):
        definitions=[{'id':'c','name':'熔火灼痕','type':'limited'}, {'id':'s','name':'基础寻访','type':'standard'}]
        rows=[v3_row('c',1),v3_row('s',2),v3_row('c',3,'莱万汀',6)]
        session=convert(v3(definitions,rows))
        self.assertFalse(session['documents'][0]['sourceSequenceGaps'])
        self.assertNotIn('structured_history_gap',[i['code'] for i in issues(session)])

    def test_v3_global_sequence_proves_later_pool_opening_without_start_time(self):
        definitions=[{'id':'a','name':'熔火灼痕','type':'limited'},
                     {'id':'b','name':'轻飘飘的信使','type':'limited'}]
        rows=[v3_row('a',1,'莱万汀',6)]+[v3_row('b',n) for n in range(2,62)]+[v3_row('b',63)]
        rows[30].update(name='洁尔佩塔',rarity=6)
        session=convert(v3(definitions,rows))
        gap=session['documents'][0]['sourceSequenceGaps'][0]
        self.assertEqual(gap['classification'],'omitted-reward-slot-at-confirmed-node')
        self.assertEqual((gap['rewardBanner'],gap['rewardAt']),('轻飘飘的信使',60))
        self.assertTrue(session['ledger']['character']['completeHistory'])
        self.assertNotIn('structured_history_gap',[i['code'] for i in issues(session)])

    def test_v3_global_opening_does_not_hide_earlier_internal_gap(self):
        definition={'id':'a','name':'熔火灼痕','type':'limited'}
        rows=[v3_row('a',n) for n in range(1,11)]+[v3_row('a',n) for n in range(12,62)]+[v3_row('a',63)]
        session=convert(v3([definition],rows))
        self.assertIn('structured_history_gap',[i['code'] for i in issues(session)])
        self.assertTrue(all(g['classification']=='unknown-missing-entries'
                            for g in session['documents'][0]['sourceSequenceGaps']))

    def test_v3_repeated_sequence_across_pools_is_not_duplicate_draw(self):
        definitions=[{'id':'c','name':'熔火灼痕','type':'limited'}, {'id':'s','name':'基础寻访','type':'standard'}]
        rows=[v3_row('c',1,'莱万汀',6),v3_row('s',1)]
        self.assertEqual(convert(v3(definitions,rows))['importSummary']['sourceRows'],2)
        with self.assertRaisesRegex(ValueError,'重复序号'):
            convert(v3(definitions,[rows[0],rows[0]]))

    def test_partial_weapon_scope_does_not_invent_unlisted_gifts(self):
        rows=[api_row(n,'四星武器',4,banner='行舟申领',weapon=True) for n in range(201,381)]
        rows[20].update(weaponName='孤舟',rarity=6)
        source={'uid':'demo-account','data':{'武器寻访-行舟申领':rows}}
        unknown=convert(source)
        self.assertNotIn('potentialConfig',unknown['ledger']['weapon'])
        confirmed=convert(source,confirmed_complete_pools=['行舟申领'])
        self.assertEqual(confirmed['ledger']['weapon']['potentialConfig']['counts'][0],1)
        self.assertEqual(confirmed['documents'][0]['userConfirmations']['fullPoolHistories'],['行舟申领'])

    def test_rush_uses_source_position_and_excludes_it_from_pity(self):
        rows=[api_row(n) for n in range(1,34)]
        rows += [api_row(n,'余烬' if n==34 else '四星角色',6 if n==34 else 4,isFree=True) for n in range(34,44)]
        rows.append(api_row(44,'莱万汀',6))
        p=convert(api(rows))['ledger']['character']['pools'][0]
        self.assertEqual((p['total'],p['rushAt'],p['events'][0]['at']),(34,33,34))
        self.assertEqual(p['rush'][0]['character'],'余烬')

    def test_partial_rush_remains_review_error(self):
        rows=[api_row(n) for n in range(1,31)]+[api_row(31,isFree=True)]
        self.assertIn('structured_partial_rush',[i['code'] for i in issues(convert(api(rows)))])

    def test_standard_weapon_without_six_is_auxiliary(self):
        source=api([api_row(1,'莱万汀',6),api_row(1,'四星武器',4,banner='星声申领',weapon=True)])
        session=convert(source)
        self.assertIsNone(session['ledger']['weapon'])
        self.assertEqual(len(session['documents'][0]['auxiliaryRecords']),1)

    def test_reprint_and_celebration_mix_only_at_score_time(self):
        session=convert(api([api_row(1,'莱万汀',6),
                             api_row(2,'伊冯',6,banner='绚丽异彩'),
                             api_row(3,'洁尔佩塔',6,banner='辉光庆典')]))
        pools=session['ledger']['character']['pools']
        self.assertEqual([(p['banner'],p['total'],len(p['events'])) for p in pools],[('熔火灼痕',1,1)])
        auxiliary=session['documents'][0]['auxiliaryRecords']
        self.assertEqual([a['scoreScope'] for a in auxiliary],['auxiliary-reprint','auxiliary-celebration'])
        self.assertEqual(len(session['documents'][0]['sourceRows']),3)
        self.assertIn('另有2个独立角色池',session['importSummary']['message'])
        result = score_session_result(session['documents'],session['ledger'],{'enabled':False})
        self.assertEqual(result['scoredAxes'], 4)
        up = result['axes']['up']['details']
        self.assertEqual([(line['kind'], line['observed']) for line in up['lines']],
                         [('debut', 1), ('reprint', 1), ('celebration', 1)])
        self.assertEqual(up['comparison']['actual'], 2)
        self.assertEqual(result['character']['specialPools']['celebration']['actual']['owned'], [1, 0])
        self.assertEqual(result['character']['actual']['up'], 1)
        self.assertFalse(result['character']['fourScores']['assumedOrder'])
        self.assertNotIn('specialPools',session['ledger']['character'])
        self.assertEqual(len(result['planning']['pools']), 1)

    def test_explicit_reprint_and_celebration_types_override_reused_regular_names(self):
        for kind in ('rerun','reprint','celebration'):
            with self.subTest(kind=kind):
                definitions=[{'id':'main','name':'熔火灼痕','type':'limited','up_character':'莱万汀'},
                             {'id':'auxiliary','name':'熔火灼痕','type':kind,'up_character':'明河'}]
                session=convert(v3(definitions,[v3_row('main',1,'莱万汀',6),v3_row('auxiliary',2,'明河',6)]))
                self.assertEqual(len(session['ledger']['character']['pools']),1)
                self.assertEqual(session['ledger']['character']['pools'][0]['total'],1)
                self.assertTrue(session['documents'][0]['auxiliaryRecords'][0]['scoreScope'].startswith('auxiliary-'))

    def test_reprint_and_celebration_have_no_off_limited_credit(self):
        session=convert(api([api_row(1,'伊冯',6,banner='绚丽异彩'),api_row(2,'洁尔佩塔',6,banner='辉光庆典')]))
        self.assertEqual(session['ledger']['character']['pools'],[])
        result=score_session_result(session['documents'],session['ledger'],{'enabled':False})
        self.assertEqual(result['scoredAxes'],3)
        # Both independent target pulls finish on draw one only with p=.004².
        self.assertAlmostEqual(result['axes']['up']['score'], 100 * (1 - .004**2 / 2))
        self.assertEqual(result['axes']['characterSix']['details']['comparison']['actual'], 1)
        self.assertGreater(result['axes']['characterSix']['score'], 99.99)
        self.assertEqual(result['planning']['pools'], [])
        self.assertEqual(result['axes']['limited']['score'], result['axes']['up']['score'])
        self.assertEqual(result['axes']['limited']['details']['comparison']['adjustment'], 0)
        self.assertIsNone(result['axes']['five']['score'])

    def test_partial_independent_pools_still_archive_without_inventing_their_start(self):
        session=convert(api([api_row(101,'伊冯',6,banner='绚丽异彩'),api_row(102,'洁尔佩塔',6,banner='辉光庆典')]))
        self.assertEqual(len(session['documents'][0]['auxiliaryRecords']), 2)
        result=score_session_result(session['documents'],session['ledger'],{'enabled':False})
        self.assertEqual(result['scoredAxes'],0)
        self.assertTrue(all(axis['score'] is None for axis in result['axes'].values()))
        self.assertIn('起点',result['character']['specialPools']['reprint']['reason'])

    def test_rerun_ownership_uses_source_sequence_inside_a_regular_banner(self):
        # The rerun can precede the first pull, arrive between pulls, or
        # arrive after a companion was already drawn on the regular line.
        for pos, opening, before, is_new in [(0,1,1,False), (1,2,1,False), (2,2,2,True), (3,2,2,True)]:
            with self.subTest(pos=pos):
                rows = [api_row(1), api_row(2,'伊冯',6), api_row(3,'莱万汀',6)]
                rows.insert(pos,api_row(4,'伊冯',6,banner='绚丽异彩'))
                for index, row in enumerate(rows, 1):
                    row.update(seqId=str(index),gachaTs=str(index))
                session = convert(api(rows[::-1]))
                saved = json.dumps(session,ensure_ascii=False)
                result = score_session_result(session['documents'],session['ledger'],{'enabled':False})
                self.assertEqual(json.dumps(session,ensure_ascii=False), saved)
                four = result['character']['fourScores']
                self.assertFalse(four['assumedOrder'])
                self.assertEqual(four['lines']['debut']['rows'][0]['kNew'],opening)
                for scope in ['mixed', 'debut']:
                    event = four['views'][scope]['events'][0]
                    self.assertEqual((event['kNew'],event['new']), (before,is_new))
                    self.assertEqual(four['views'][scope]['catalog']['details']['creditCount'],int(is_new))
                self.assertNotIn('mainSeq',session['ledger']['character']['pools'][0])

    def test_global_identity_error_cannot_be_undone_by_switching_score_scope(self):
        session = convert(api([api_row(1,'莱万汀',6),api_row(2,'伊冯',6,banner='绚丽异彩')]))
        session['ledger']['issues'].append({'message':'身份待核对', 'axes':['limited'], 'severity':'error'})
        result = score_session_result(session['documents'],session['ledger'],{'enabled':False})
        for view in result['character']['fourScores']['views'].values():
            self.assertIsNone(view['catalog']['score'])
            self.assertIsNone(view['limited']['score'])
            self.assertNotIn('offLimited',view)
            self.assertNotIn('events',view)
            self.assertIsNotNone(view['up']['score'])

    def test_reopen_by_source_order_not_by_group_order(self):
        rows = [api_row(i, banner='绚丽异彩') for i in range(1, 120)]
        rows[69].update(charName='余烬', rarity=6)
        rows += [api_row(i, banner='祖泉的新流') for i in range(120, 140)]
        rows[-1].update(charName='汤汤', rarity=6)
        rows.append(api_row(140, '伊冯', 6, banner='绚丽异彩'))
        for separate in [False, True]:
            if separate:
                rows[-1].update(poolId='rerun2',poolName='绚丽异彩 #2')
            session = convert(api(rows[::-1]))
            before = json.dumps(session, ensure_ascii=False)
            result = score_session_result(session['documents'], session['ledger'], {'enabled':False})
            self.assertEqual(before, json.dumps(session, ensure_ascii=False))
            a = result['character']['specialPools']['reprint']['actual']
            self.assertEqual([v['opening'] for v in a['visits']], [0, 49, 0])
            self.assertEqual((a['total'], a['up'], a['six'], a['forced']), (140,2,3,1))
            self.assertTrue(a['series'][0]['inherited120'])
            self.assertAlmostEqual(result['axes']['up']['score'],61.06593443446)
            six = result['axes']['characterSix']
            self.assertAlmostEqual(six['details']['comparison']['actual'], 140 / 3)
            self.assertAlmostEqual(six['score'], 51.1155464568)
            self.assertEqual(result['axes']['up']['score'],result['axes']['limited']['score'])

    def test_three_rush_batches_and_240_gift_dont_create_extra_main_draws(self):
        rows = [api_row(i, banner='绚丽异彩', kind='draw') for i in range(1, 271)]
        for i in [30, 70, 110]:
            for row in rows[i:i+10]:
                row['isFree'] = True
        for i, who in [(31,'余烬'), (32,'伊冯'), (90,'余烬'), (150,'伊冯'), (210,'余烬'), (250,'余烬')]:
            rows[i-1].update(charName=who, rarity=6)
        rows.append(api_row(271, '伊冯的信物', 6, banner='绚丽异彩', kind='gift_char_token'))
        session = convert({'character':{'E_CharacterGachaPoolType_Rerun':rows}, 'weapon':{}})
        result = score_session_result(session['documents'], session['ledger'], {'enabled':False})
        a = result['character']['specialPools']['reprint']['actual']
        self.assertEqual((a['total'],a['six'],a['up'],a['forced'],a['gifts'],a['water']), (240,4,2,1,1,20))
        self.assertEqual(a['rush'], {'draws':30,'six':2,'up':1})
        self.assertEqual(result['axes']['up']['details']['observed'],3)
        six = result['axes']['characterSix']['details']
        self.assertEqual(six['groupOutputs'], {'reprint': 6})
        self.assertEqual(six['comparison']['actual'], 240 / 6)
        self.assertEqual(a['series'][0]['rushUp'],1)

    def test_standard_and_beginner_are_independent_even_when_their_names_are_the_same(self):
        rows = [api_row(i, banner='角色寻访', poolId='standard') for i in range(1, 210)]
        for i in [65,135,206]:
            rows[i-1].update(charName='余烬', rarity=6)
        rookie = [api_row(i,banner='角色寻访',poolId='rookie') for i in range(210,250)]
        rookie[-1].update(charName='骏卫',rarity=6)
        session = convert({'character':{'E_CharacterGachaPoolType_Standard': rows,
                             'E_CharacterGachaPoolType_Beginner':rookie}, 'weapon':{}})
        result = score_session_result(session['documents'], session['ledger'], {'enabled':False})
        self.assertEqual(result['scoredAxes'], 1)
        six = result['axes']['characterSix']['details']
        self.assertEqual(six['groupOutputs'], {'standard': 3, 'beginner': 1})
        self.assertEqual(six['comparison']['fixed'], 249)
        self.assertEqual(six['comparison']['actual'], 249 / 4)
        self.assertEqual(result['character']['specialPools']['standard']['actual']['water'], 3)
        self.assertEqual(result['character']['specialPools']['beginner']['actual']['opening'], 0)

    def test_rerun_is_present_in_preview_and_enabled_scenario_without_changing_facts(self):
        from hypothesis import preview_hypothesis
        rows = [api_row(i) for i in range(1, 51)]
        rows[19].update(charName='艾尔黛拉', rarity=6)
        rows += [api_row(i, banner='绚丽异彩') for i in range(51, 121)]
        rows[-1].update(charName='伊冯', rarity=6)
        session = convert(api(rows))
        args = session['documents'], session['ledger']
        before = json.dumps(session, ensure_ascii=False)
        choices = {'100':'艾尔黛拉'}
        preview = preview_hypothesis(*args, 'banner-0', 'first-up-120', choices=choices)
        for enabled, key in [(False, 'before'), (True, 'after')]:
            setting = {'enabled':enabled, 'poolId':'banner-0', 'mode':'first-up-120', 'choices':choices}
            result = score_session_result(*args, setting)
            for axis in ['characterSix','up']:
                self.assertEqual(preview[key]['axes'][axis], result['axes'][axis])
            self.assertEqual(result['axes']['characterSix']['details']['groupOutputs']['reprint'], 1)
            self.assertEqual(result['axes']['up']['details']['lines'][-1]['main'],70)
        self.assertEqual(before, json.dumps(session, ensure_ascii=False))

    def test_declared_basic_pool_type_is_enough_without_inferring_from_forty(self):
        for kind in ['standard','beginner']:
            definitions = [{'id':'p','name':'角色寻访明细','type':kind}]
            rows = [v3_row('p', i) for i in range(1, 41)]
            rows[-1].update(name='余烬', rarity=6)
            session = convert(v3(definitions, rows))
            result = score_session_result(session['documents'],session['ledger'],{'enabled':False})
            self.assertEqual(set(result['character']['specialPools']), {kind})
            self.assertEqual(result['scoredAxes'], 1)

    def test_missing_flags_after_unlock_or_inconsistent_source_require_review(self):
        rows = [api_row(i,banner='绚丽异彩') for i in range(1, 32)]
        del rows[-1]['isFree']
        session = convert(api(rows))
        args = session['documents'],session['ledger'],{'enabled':False}
        result = score_session_result(*args)
        self.assertIn('加急标记',result['character']['specialPools']['reprint']['reason'])
        args[0][0]['auxiliaryRecords'][0]['sourceRowsDetailed'][0]['rarity'] = 6
        result = score_session_result(*args)
        self.assertIn('原始行',result['character']['specialPools']['reprint']['reason'])
        self.assertEqual(result['scoredAxes'], 0)

    def test_incomplete_rush_does_not_poison_regular_scores(self):
        rows = [api_row(1,'莱万汀',6)]
        rows += [api_row(i,banner='绚丽异彩') for i in range(2,32)]
        rows.append(api_row(32,banner='绚丽异彩',isFree=True))
        session = convert(api(rows))
        result = score_session_result(session['documents'], session['ledger'], {'enabled':False})
        self.assertEqual(result['scoredAxes'], 4)
        self.assertIn('加急',result['character']['specialPools']['reprint']['reason'])
        self.assertEqual([s['kind'] for s in result['axes']['up']['details']['lines']],['debut'])

    def test_ignored_pool_sequence_resets_do_not_block_regular_v3_records(self):
        definitions=[{'id':'main','name':'熔火灼痕','type':'limited'},
                     {'id':'rerun','name':'绚丽异彩','type':'rerun'},
                     {'id':'celebration','name':'辉光庆典','type':'celebration'}]
        rows=[v3_row(pid,seq,'莱万汀' if pid=='main' else '伊冯',6 if seq==1 else 4)
              for pid in ('main','rerun','celebration') for seq in (1,2)]
        session=convert(v3(definitions,rows))
        self.assertNotIn('structured_history_gap',[i['code'] for i in issues(session)])
        self.assertEqual(len(session['ledger']['character']['pools']),1)
        self.assertEqual(score_session_result(session['documents'],session['ledger'],{'enabled':False})['scoredAxes'],4)

    def test_missing_sequence_in_excluded_pools_does_not_block_regular_scores(self):
        session=convert(api([api_row(1,'莱万汀',6),api_row(2,'伊冯',6,banner='绚丽异彩'),
                             api_row(5,'伊冯',6,banner='绚丽异彩')]))
        self.assertNotIn('structured_history_gap',[i['code'] for i in issues(session)])
        self.assertEqual(session['documents'][0]['sourceSequenceGaps'][0]['classification'],'excluded-pool-gap')
        self.assertEqual(score_session_result(session['documents'],session['ledger'],{'enabled':False})['scoredAxes'],4)

    def test_profile_preserves_multiple_full_and_individual_overflow(self):
        rows=[]
        for banner,name,n in [('熔铸申领','熔铸火焰',7),('迅行申领','使命必达',8)]:
            for i in range(n):rows.append(api_row(len(rows)+1,name,6,banner=banner,weapon=True))
        config=convert(api(rows))['ledger']['weapon']['potentialConfig']
        self.assertEqual(config,{'totalTypes':2,'counts':[0,0,0,0,2],'overflowCopies':3,'overflowByType':[1,2]})

    def test_multiple_accounts_and_unsupported_structures_fail_clearly(self):
        invalid=[{},[],{'code':1,'data':{'list':[]}}, {'data':{'anything':42}},
                 {'formatId':'internal_json_v3','pools':[],'history':[],'accounts':[{},{}]}]
        for value in invalid:
            with self.assertRaises(ValueError):convert(value)
        for text in ('', 'not a draw record','{"a":NaN}','1,熔火灼痕,角色-5-1-0\n1,熔火灼痕,角色-5-1-0'):
            with self.assertRaises(ValueError):import_record_text(text)

    def test_source_is_not_mutated(self):
        source=api([api_row(1,'莱万汀',6)])
        before=json.dumps(source,sort_keys=True)
        session=convert(source)
        self.assertEqual(before,json.dumps(source,sort_keys=True))
        self.assertEqual(session['documents'][0]['sourceExport'],source)


if __name__=='__main__':
    unittest.main()
