"""Rerun-banner advice model, implemented but not wired to the UI or API.

The rerun model is deliberately separate from the regular first-UP dynamic
program: 80-pull six-star pity is shared by every rerun banner; the first-UP
guarantee at 120 cumulative pulls fires once per same-name series; after it is
claimed the 240 token counter restarts at zero and continues across banners of
the same series; rush rewards are auto-consumed ten-pulls identical to a draw
the player would take anyway, so they add no odds and are not inputs.

Status: implemented and covered by tests, but not connected to the current
panel or ``/api/advice``. Kept here so a future UI can call ``advise_rerun``
directly without rebuilding the model.
"""
from __future__ import annotations

import math
from itertools import accumulate

from actual_loss import p6

VERSION = 'rerun-advice-v1'
GOALS = ('must', 'want', 'optional')
GOAL_TYPES = ('single', 'guarantee')
RERUN_GUARANTEE = 120
RERUN_TOKEN = 240
WANT_PULL = 0.75
WANT_CONDITIONAL = 0.45


def _integer(value, minimum, maximum):
    return (isinstance(value, int) and not isinstance(value, bool)
            and minimum <= value <= maximum)


def _position_at_least(cdf, level):
    for position, mass in enumerate(cdf):
        if mass >= level - 1e-12:
            return position
    return len(cdf) - 1


def _pick_action(goal, odds):
    """Rerun model has no free draws, so below-band results simply skip."""
    if goal == 'must':
        return 'pull-to-get'
    if goal == 'want':
        if odds >= WANT_PULL:
            return 'pull-within-budget'
        return 'conditional' if odds >= WANT_CONDITIONAL else 'skip'
    return 'skip'


def _infeasible(at, shortfall, budget, available, goal):
    """A guarantee that the stated budget cannot reach; never quote odds."""
    return {
        'version': VERSION,
        'goalType': 'guarantee',
        'banner': {'type': 'rerun'},
        'feasible': False,
        'guarantee': {'at': at, 'available': available, 'shortfall': shortfall},
        'inputs': {'goal': goal, 'budget': budget},
        'action': {
            'code': 'infeasible',
            'headline': '预算不足，保底做不到',
            'detail': (f'保底需要抽到第 {at} 抽；当前可用 {available} 抽，'
                       f'还差 {shortfall} 抽。'),
            'stopRule': '不要按保底预期投入；补足预算，或改用概率目标重新评估。',
            'tone': 'hold',
            'reasons': [f'保底位置第 {at} 抽，当前可用 {available} 抽，缺口 {shortfall} 抽。'],
        },
        'warnings': [f'保底缺口 {shortfall} 抽，不提供猜测性的命中率。'],
        'note': '复刻池保底型只在预算覆盖强制保底时给出结论。',
    }


def _progress(payload):
    """Read rerun-only progress; never fall back to regular-banner water.

    The 120 first-UP guarantee fires once per rerun series. Its 240 token
    counter starts at zero only after that guarantee is claimed, so a series
    that still holds the guarantee has no 240 progress to enter.
    """
    missing = ['复刻池六星水位（0–79）'] if payload.get('rerunPity') is None else []
    used = payload.get('rerunGuaranteeUsed', False)
    if not isinstance(used, bool):
        raise ValueError('「120 保底已用」必须是选中或未选中。')
    if not used and payload.get('rerunGuarantee') is None:
        missing.append('系列内 120 累计（0–119），或勾选「120 保底已用」')
    if used and payload.get('rerunToken') is None:
        missing.append('120 用掉后的 240 累计（0–239）')
    if missing:
        raise ValueError('复刻池建议需要补充复刻池自己的进度，不能用常规池水位代替：'
                         + '、'.join(missing) + '。')
    pity = payload.get('rerunPity')
    if not _integer(pity, 0, 79):
        raise ValueError('复刻池六星水位必须是0–79的整数。')
    if used:
        guarantee = None
        token = payload.get('rerunToken')
        if not _integer(token, 0, RERUN_TOKEN - 1):
            raise ValueError('120 用掉后的 240 累计必须是0–239的整数。')
    else:
        guarantee = payload.get('rerunGuarantee')
        if not _integer(guarantee, 0, RERUN_GUARANTEE - 1):
            raise ValueError('系列内 120 累计必须是0–119的整数。')
        token = None
    return pity, guarantee, used, token


def _distribution(pity, guarantee, token, budget):
    """First-UP distribution of the rerun-only model.

    Positions are main rerun draws. While the series still holds its single
    120 guarantee, that deadline is the only forced UP point; afterwards the
    240 token (which restarted at zero) is the forced point. Rush rewards are
    auto-consumed and add nothing, so they do not appear here.
    """
    if guarantee is None:
        guarantee_at = None
        token_at = RERUN_TOKEN - token
        limit = token_at
    else:
        guarantee_at = RERUN_GUARANTEE - guarantee
        token_at = None
        limit = guarantee_at
    pmf = [0.0] * (limit + 1)
    routes = {'draw': 0.0, 'guarantee': 0.0, 'token': 0.0}
    alive = [0.0] * 80
    alive[pity] = 1.0
    for at in range(1, limit + 1):
        mass = math.fsum(alive)
        if mass <= 1e-15:
            break
        if at == limit:
            pmf[at] += mass
            routes['guarantee' if guarantee_at is not None else 'token'] += mass
            alive = [0.0] * 80
            break
        sixes = math.fsum(value * p6(water) for water, value in enumerate(alive))
        if sixes:
            pmf[at] += sixes * 0.5
            routes['draw'] += sixes * 0.5
            following = [0.0] * 80
            following[0] = sixes * 0.5
            for water, value in enumerate(alive):
                if water < 79:
                    following[water + 1] += value * (1 - p6(water))
            alive = following
        else:
            alive = [0.0] * 80
    residual = 1.0 - math.fsum(pmf)
    if residual > 0:
        pmf[limit] += residual
        routes['guarantee' if guarantee_at is not None else 'token'] += residual
    return pmf, limit, guarantee_at, token_at, routes


def advise_rerun(payload):
    """Quote a rerun banner; kept out of ``/api/advice`` until it is wired back."""
    if not isinstance(payload, dict):
        raise ValueError('复刻池建议参数格式错误。')
    goal_type = payload.get('goalType', 'single')
    if goal_type not in GOAL_TYPES:
        raise ValueError('复刻池只支持单池评估或保底型。')
    goal = payload.get('goal', 'want')
    if goal not in GOALS:
        raise ValueError('抽取目标必须是必得、想要或可有可无。')
    budget = payload.get('budget', 0)
    if not _integer(budget, 0, 10000):
        raise ValueError('可投入自费抽数必须是0–10000的整数。')
    pity, guarantee, used, token = _progress(payload)
    pmf, limit, guarantee_at, token_at, routes = _distribution(
        pity, guarantee, token, budget)
    if goal_type == 'guarantee' and budget < limit:
        return _infeasible(limit, limit - budget, budget, budget, goal)
    if goal_type == 'guarantee':
        goal = 'must'
    cdf = list(accumulate(pmf))
    odds = min(cdf[min(budget, limit)], 1.0)
    expected = math.fsum(position * mass for position, mass in enumerate(pmf))
    median = _position_at_least(cdf, 0.5)
    p80 = _position_at_least(cdf, 0.8)
    p90 = _position_at_least(cdf, 0.9)
    shortfall_paid = max(expected - budget, 0.0)
    shortfall_p80 = max(p80 - budget, 0)
    code = _pick_action(goal, odds)
    if used:
        guarantee_text = f'本系列 120 已用，240 信物还差 {token_at} 抽'
        progress_text = f'240 信物进度 {token}，还差 {token_at} 抽可直接兑换当期 UP'
    else:
        guarantee_text = f'120 保底还差 {guarantee_at} 抽必得'
        progress_text = (f'系列内 120 进度 {guarantee}，还差 {guarantee_at} 抽必得；'
                         '用掉后 240 累计从 0 重新开始')
    warnings = []
    if goal == 'must' and expected > budget:
        warnings.append(f'复刻池平均需要约 {expected:.2f} 抽，高于预算 {budget} 抽；必得目标需追加预算。')
    if goal == 'must' and budget and limit > budget:
        warnings.append(f'预算 {budget} 抽覆盖不到第 {limit} 抽的强制保底（还差 {limit - budget} 抽）。')

    if code == 'pull-to-get':
        headline = '建议抽到出为止'
        detail = (f'复刻池独立计算：六星水位 {pity}，{guarantee_text}；'
                  f'预算内命中率约 {odds * 100:.1f}%，期望自费约 {expected:.2f} 抽，'
                  f'最迟 {limit} 抽出 UP。')
        stop_rule = '出了当期 UP 即停；120 保底或 240 信物命中即停。'
        tone = 'pull'
    elif code == 'pull-within-budget':
        headline = '建议按预算抽到出'
        detail = (f'预算 {budget} 抽覆盖内拿到 UP 的概率约 {odds * 100:.1f}%，'
                  f'期望自费约 {expected:.2f} 抽；中位第 {median} 抽，90% 情况第 {p90} 抽内。'
                  f'{guarantee_text}。')
        stop_rule = '抽到当期 UP 即停；未出时停在预算上限。'
        tone = 'pull'
    elif code == 'conditional':
        headline = '建议先抽到预算上限，没出就停'
        detail = (f'预算内命中率约 {odds * 100:.1f}%，值得按计划试一次，但不建议追加；'
                  f'{guarantee_text}。')
        stop_rule = '抽到当期 UP 即停；未出时停在预算上限，把系列进度留给下一期复刻。'
        tone = 'caution'
    else:
        headline = '建议本期复刻跳过'
        detail = (f'按预算 {budget} 抽命中率仅约 {odds * 100:.1f}%，'
                  '不建议为复刻自费。')
        stop_rule = '本期不抽；六星水位只在重构寻访之间保留，不影响常规池。'
        tone = 'hold'

    reasons = [
        f'六星水位 {pity} 由所有重构寻访共用，距离六星保底最多 {80 - pity} 抽。',
        progress_text + '。',
        f'期望第 {expected:.1f} 抽拿到 UP，中位第 {median} 抽，90% 情况第 {p90} 抽内。',
        '复刻加急自动消耗、等同本来要抽的十连，不计入六星水位与 120/240 计数。',
    ]
    if guarantee_at is not None and guarantee_at <= budget:
        reasons.append(f'预算内会触发 120 保底：第 {guarantee_at} 抽必得当期 UP。')
    if token_at is not None and token_at <= budget:
        reasons.append(f'预算内会拿到 240 信物：第 {token_at} 抽可直接兑换当期 UP。')
    route_parts = [f'抽卡 {routes["draw"] * 100:.1f}%']
    if routes['guarantee'] > 0.0005:
        route_parts.append(f'120 保底 {routes["guarantee"] * 100:.1f}%')
    if routes['token'] > 0.0005:
        route_parts.append(f'240 信物 {routes["token"] * 100:.1f}%')
    reasons.append('拿到 UP 的路径：' + '、'.join(route_parts) + '。')

    return {
        'version': VERSION,
        'goalType': goal_type,
        'banner': {'type': 'rerun'},
        'feasible': True,
        'inputs': {'goal': goal, 'budget': budget, 'pity': pity,
                   'guarantee': guarantee, 'guaranteeUsed': used, 'token': token},
        'odds': {'withinBudget': odds},
        'expectation': {'draws': expected, 'paid': expected, 'median': median,
                        'p80': p80, 'p90': p90, 'worstCase': limit,
                        'guaranteeAt': guarantee_at, 'tokenAt': token_at,
                        'routes': routes},
        'budget': {'paid': budget, 'total': budget,
                   'shortfallPaid': shortfall_paid, 'shortfallToP80': shortfall_p80},
        'water': {'scope': 'rerun-only', 'pity': pity},
        'rerun': {
            'pity': pity, 'guarantee': guarantee, 'guaranteeUsed': used,
            'token': token,
            'guaranteeAt': guarantee_at, 'tokenAt': token_at,
            'tokenStartsAfterGuarantee': not used,
            'note': ('80 抽六星水位由所有重构寻访共用；120 保底每个同名系列只生效一次；'
                     '用掉后 240 累计从 0 重新开始并跨同期系列延续；复刻抽数不进入常规账本。'
                     '（「首次 120 是否按同名系列各自重置」仍待确认，当前按每个系列各一次实现。）'),
        },
        'action': {'code': code, 'headline': headline, 'detail': detail,
                   'stopRule': stop_rule, 'tone': tone, 'reasons': reasons},
        'warnings': warnings,
        'note': ('复刻池按独立模型计算：水位只在重构寻访互通；120 首 UP 每个同名系列只生效一次，'
                 '之后按每累计 240 抽发信物；加急自动消耗、不计入任何计数，也不进入常规账本。'
                 '当前未接入抽取建议界面与 /api/advice，保留备用。'),
    }
