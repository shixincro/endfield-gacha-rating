"""Prepare an independent scoring view from structured, ordered character rows.

Never put reruns into regular character.pools. Do not fabricate missing rows,
openings, identity, or rush batches. Each family can be held independently.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import re


RERUNS = {'绚丽异彩': '伊冯', '祖泉的新流': '汤汤', '致每一个飘游之愿': '洁尔佩塔',
          '绯红瑰宝': '洛茜'}
GROUPS = {'E_CharacterGachaPoolType_Rerun': 'reprint', 'E_CharacterGachaPoolType_Joint': 'celebration',
          'E_CharacterGachaPoolType_Standard': 'standard', 'E_CharacterGachaPoolType_Beginner': 'beginner'}
NAMED = {'辉光庆典': 'celebration', '基础寻访': 'standard', '启程寻访': 'beginner'}
CELEBRATION_FIELDS = ('freeDrawPositions', 'freeAllowance')


def declared_group(definition):
    for key in ('sourceGroup', 'sourcePoolType', 'type'):
        value = definition.get(key)
        if isinstance(value, str):
            if value in GROUPS:
                return value
            if value.lower() in ('standard', 'beginner'):
                return 'E_CharacterGachaPoolType_' + value.lower().capitalize()
    return definition.get('sourceGroup')


def series_name(banner):
    return re.sub(r'\s*(?:重构寻访)?\s*[#＃]\s*[0-9]+\s*$', '', banner).strip()


def family(item):
    group = GROUPS.get(item.get('sourceGroup'))
    if group:
        return group
    scope, banner = item.get('scoreScope'), item.get('banner', '')
    if scope == 'auxiliary-reprint' or series_name(banner) in RERUNS:
        return 'reprint'
    if scope == 'auxiliary-celebration':
        return 'celebration'
    return NAMED.get(banner)


def _need(valid, message):
    if not valid:
        raise ValueError(message)


def celebration_choices(raw, total=10000):
    """Only explicit main-ticket information is eligible. isFree is rush."""
    _need(isinstance(raw, dict), '庆典核对项须为对象')
    result = {}
    positions, allowance = raw.get('freeDrawPositions'), raw.get('freeAllowance')
    if allowance is not None:
        _need(type(allowance) is int and 0 <= allowance <= 10000, '庆典免费主抽额度须为非负整数，最多 10000 抽')
        result['freeAllowance'] = allowance
    if positions is not None:
        _need(isinstance(positions, list) and len(positions) <= total
              and all(type(n) is int and 1 <= n <= total for n in positions)
              and len(set(positions)) == len(positions), '庆典免费主抽位置须在已抽范围内且不能重复')
        _need(allowance is None or len(positions) == min(total, allowance), '庆典免费主抽位置与额度不符')
        result['freeDrawPositions'] = sorted(positions)
    return result


def validate_special_choices(character):
    choices = character.get('specialPools', {})
    _need(isinstance(choices, dict) and all(rule in GROUPS.values() and isinstance(value, dict)
          for rule, value in choices.items()), '独立角色池核对信息无效')
    if 'celebration' in choices:
        data = choices['celebration']
        if not data.get('holdReason'):
            celebration_choices(data)
    return choices


def _ordered_visits(rule, entries):
    rows = []
    for item in entries:
        _need(item.get('openingConfirmed') is True and not item.get('pendingRows'),
              '起点或待核对条目未确认')
        banner = series_name(item['banner'])
        if rule == 'reprint':
            up = RERUNS.get(banner)
            _need(up and item.get('declaredUp') in (None, '', up), '重构系列或 UP 待核对')
        if rule == 'celebration':
            _need(banner == '辉光庆典', '未知庆典池规则')
        group = item['sourceRowsDetailed']
        _need(len(group) == item['sourceRows'] and all(
            r.get('kind') == 'character' and r.get('poolId') == item['poolId']
            and r.get('banner') == item['banner'] and type(r.get('sequence')) is int
            and r['sequence'] > 0 and type(r.get('isRush')) is bool
            and r.get('classification') in ('draw', 'explicit-gift', 'character-token')
            for r in group), '逐抽明细缺失或分类不明')
        main = sum(r['classification'] == 'draw' and not r['isRush'] for r in group)
        rush = sum(r['classification'] == 'draw' and r['isRush'] for r in group)
        _need((main, rush) == (item['main'], item['rush']) and rush % 10 == 0,
              '主抽或加急数量不符')
        rows.extend(group)
    rows.sort(key=lambda r: r['sequence'])
    _need(len({r['sequence'] for r in rows}) == len(rows), '跨期顺序不唯一')
    visits, totals, gifts = [], Counter(), set()
    pid = None
    batch = []
    for row in rows:
        banner = series_name(row['banner'])
        if row['poolId'] != pid:
            _need(not batch, '切池前加急不足十抽')
            pid = row['poolId']
            visit = {'total': 0, 'events': [], 'rushBatches': [], 'mainSeq': []}
            if rule == 'reprint':
                visit.update(seriesId=banner, up=RERUNS[banner])
            visits.append(visit)
        if row['classification'] != 'draw':
            _need(not batch and not row['isRush'], '赠礼与加急混排')
            n = totals[banner]
            if rule in ('standard', 'beginner'):
                # Only recognized external rewards may bypass a main draw.
                _need((rule == 'standard' and n == 300) or (rule == 'beginner' and n == 40),
                      '非寻访奖励的位置待核对')
            else:
                _need((n > 0 and n % 240 == 0) or (rule == 'celebration' and n == 120),
                      '赠礼与累计节点不符')
            _need((banner, n) not in gifts, '同一节点的赠礼记录重复')
            gifts.add((banner, n))
            continue
        _need(row['rarity'] in (4, 5, 6), '稀有度未知')
        raw = row.get('sourceRow')
        if rule in ('reprint', 'celebration') and totals[banner] >= 30 and isinstance(raw, dict):
            _need('isFree' in raw, '解锁后缺少加急标记')
        if row['isRush']:
            batch.append(row)
            if len(batch) == 10:
                hits = [{'character': r['name'], 'seq': r['sequence']} for r in batch if r['rarity'] == 6]
                visit['rushBatches'].append({'at': visit['total'], 'seq': batch[0]['sequence'], 'events': hits})
                batch = []
        else:
            _need(not batch, '主抽之间加急不足十抽')
            totals[banner] += 1
            visit['total'] += 1
            visit['mainSeq'].append(row['sequence'])
            if row['rarity'] == 6:
                visit['events'].append({'at': visit['total'], 'character': row['name']})
    _need(not batch, '末次加急不足十抽')
    return visits


def _regular_order(character, rows):
    """Pass positions only in the transient projection. Never persist a duplicate history."""
    by_pool = defaultdict(list)
    for row in rows:
        if row.get('kind') == 'character' and row.get('classification') == 'draw':
            by_pool[row.get('poolId'), row.get('banner')].append(row)
    pools = []
    for pool in character.get('pools') or []:
        pid = (pool.get('evidence') or {}).get('sourcePoolId')
        group = sorted(by_pool[pid, pool.get('banner')], key=lambda r: r['sequence'])
        main = [r['sequence'] for r in group if not r['isRush']]
        rush = [r['sequence'] for r in group if r['isRush'] and r.get('rarity') == 6]
        if main and len(main) == pool.get('total') and len(rush) == len(pool.get('rush') or []):
            pools.append({**pool, 'mainSeq': main, 'rushSeq': rush})
        else:
            pools.append(pool)
    return {**character, 'pools': pools}


def special_scoring_view(documents, ledger):
    """Attach a compact derived view without writing a second copy of the facts."""
    grouped = defaultdict(list)
    screenshots = defaultdict(list)
    for doc in documents or []:
        evidence = (doc.get('specialPools') if doc.get('kind') == 'special'
                    else doc.get('screenshotSpecialPools'))
        if evidence is not None:
            _need(isinstance(evidence, dict), '截图中的独立角色池格式错误')
            for rule, data in evidence.items():
                _need(rule in GROUPS.values() and isinstance(data, dict), '截图中的独立角色池类型或内容错误')
                screenshots[rule].append(data)
        for item in doc.get('auxiliaryRecords') or []:
            if item.get('kind') == 'character' and (rule := family(item)):
                grouped[rule].append((doc, item))
    if not grouped and not screenshots:
        return ledger
    character = ledger.get('character') or {'pools': []}
    choices = validate_special_choices(character)
    view = {}
    for rule, sources in screenshots.items():
        if len(sources) == 1 and rule not in grouped:
            view[rule] = deepcopy(sources[0])
        else:
            view[rule] = {'holdReason': '多份来源的顺序或重叠待核对'}
    for rule, pairs in grouped.items():
        if rule in screenshots:
            continue
        doc = pairs[0][0]
        try:
            _need(all(d is doc for d, _ in pairs), '多份来源的顺序或重叠待核对')
            seq = [r.get('sequence') for r in doc['sourceRows'] if r.get('kind') == 'character']
            _need(seq and all(type(s) is int and s > 0 for s in seq)
                  and len(set(seq)) == len(seq) and min(seq) == 1,
                  '无法证明角色历史起点和先后顺序')
            gaps = [g for g in doc.get('sourceSequenceGaps', []) if g.get('kind') == 'character']
            _need(all(g.get('classification') == 'omitted-reward-slot-at-confirmed-node'
                      and g['through'] == g['from'] for g in gaps)
                  and len(seq) + len(gaps) == max(seq), '跨池历史缺号')
            # Records copied from the audit list must still describe the same
            # original draws. Different fields outside scoring are immaterial.
            original = {r['sequence']: r for r in doc['sourceRows'] if r.get('kind') == 'character'}
            fields = ('sourceId', 'poolId', 'banner', 'name', 'rarity', 'isRush', 'classification', 'sourceRow')
            for _, item in pairs:
                for row in item['sourceRowsDetailed']:
                    source = original[row['sequence']]
                    _need(all(source.get(k) == row.get(k) for k in fields), '辅助明细与原始行不一致')
            visits = _ordered_visits(rule, [item for _, item in pairs])
            view[rule] = {'completeHistory': True, 'initialPity': 0, 'visits': visits}
            if rule in ('reprint', 'celebration'):
                # The common ownership ledger derives pre-celebration copies
                # in draw order, including reruns, rushes and milestone gifts.
                character = _regular_order(character, original.values())
            if rule == 'celebration':
                # Pool-level fields are independent of the per-row rush flag.
                # A source with conflicting declarations is held for review.
                declared = {}
                for _, item in pairs:
                    for raw in (item, *(r['sourceRow'] for r in item['sourceRowsDetailed'])):
                        if not isinstance(raw, dict):
                            continue
                        for key in CELEBRATION_FIELDS:
                            if raw.get(key) is not None:
                                _need(key not in declared or declared[key] == raw[key], '庆典赠送主抽信息冲突')
                                declared[key] = raw[key]
                view[rule].update(declared)
        except ValueError as exc:
            view[rule] = {'holdReason': str(exc)}
        except (AttributeError, KeyError, TypeError):
            view[rule] = {'holdReason': '历史记录缺少可核对的逐抽证据'}
    if 'reprint' in view and 'nextSeriesId' in choices.get('reprint', {}):
        view['reprint']['nextSeriesId'] = choices['reprint']['nextSeriesId']
    if (celebration := view.get('celebration')) and not celebration.get('holdReason'):
        try:
            total = sum(v['total'] for v in celebration['visits'])
            choice = celebration_choices(choices.get('celebration', {}), total)
            if 'freeDrawPositions' in choice or 'freeAllowance' in choice:
                for key in ('freeDrawPositions', 'freeAllowance'):
                    celebration.pop(key, None)
            celebration.update(choice)
            celebration.update(celebration_choices(celebration, total))
        except ValueError as exc:
            view['celebration'] = {'holdReason': str(exc)}
        except (KeyError, TypeError):
            view['celebration'] = {'holdReason': '庆典记录缺少可核对的主抽明细'}
    return {**ledger, 'character': {**character, 'specialPools': view}}
