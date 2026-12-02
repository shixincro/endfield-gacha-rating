"""Next-banner pull advice.

Regular limited banners use the same dynamic program as planning loss:
``actual_loss.completion_pmf`` / ``expected_paid`` with the shared six-star
curve, the per-banner 120 first-UP guarantee, free draws first and one rush
node. The next-next banner's goal can reserve paid draws or move the
presentation bands, so the same answers give a more conservative or more
aggressive next-banner quote.

Only regular limited banners are accepted here. The rerun model lives in
``rerun_advice.py``: implemented and tested, but not wired to this module,
``/api/advice`` or the panel.
"""
from __future__ import annotations

import math
from itertools import accumulate

from actual_loss import RUSH_AFTER_MAIN, completion_pmf, expected_paid
from opportunity import FIRST_UP, FLAT_FIRST_UP_PAID

VERSION = 'next-banner-advice-v6'
GOALS = ('must', 'want', 'optional')
NEXT_GOALS = ('must', 'want', 'optional', 'skip')
GOAL_TYPES = ('single', 'guarantee', 'probability')
FREE_ALLOWANCES = (0, 10, 20)
# Priority weights used only by the probability goal: the next-next banner is
# no longer a hard reserve, just a competing pool in the marginal comparison.
NEXT_WEIGHTS = {'must': 1.0, 'want': 0.75, 'optional': 0.5, 'skip': 0.0}
NEXT_GOAL_LABELS = {'must': '必得', 'want': '想要', 'optional': '可有可无', 'skip': '不打算抽'}
# Presentation thresholds only; the exact odds are always reported alongside.
WANT_PULL = 0.75
WANT_CONDITIONAL = 0.45
NEXT_WANT_PULL = 0.85
NEXT_SKIP_PULL = 0.65


def _integer(value, minimum, maximum):
    return (isinstance(value, int) and not isinstance(value, bool)
            and minimum <= value <= maximum)


def _first_at_least(cdf, level):
    for position, mass in enumerate(cdf, 1):
        if mass >= level - 1e-12:
            return position
    return FIRST_UP


def _pick_action(goal, free, odds, pull_level=WANT_PULL):
    """Map answers to one explicit action; thresholds are presentation bands."""
    if goal == 'must':
        return 'pull-to-get'
    if goal == 'want':
        if odds >= pull_level:
            return 'pull-within-budget'
        if odds >= WANT_CONDITIONAL:
            return 'conditional'
        return 'free-only' if free else 'save'
    # Optional targets never justify paid draws; zero-cost chances are still worth using.
    return 'free-only' if free else 'skip'


def _regular_budget(payload):
    pity = payload.get('pity')
    if not _integer(pity, 0, 79):
        raise ValueError('当前水位必须是0–79的整数。')
    free = payload.get('free', 10)
    if free not in FREE_ALLOWANCES:
        raise ValueError('本期免费抽数必须是0、10或20。')
    return pity, free


def _next_free(payload, free):
    """Next banner's expected free draws; None means reuse this banner's allowance."""
    value = payload.get('nextFree')
    if value is None:
        return free, 'default'
    if not _integer(value, 0, 20):
        raise ValueError('下下池预计免费抽数必须是0–20的整数。')
    return value, 'explicit'


def _infeasible(at, shortfall, budget, available, goal):
    """A guarantee that the stated budget cannot reach; never quote odds."""
    return {
        'version': VERSION,
        'goalType': 'guarantee',
        'banner': {'type': 'new-limited'},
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
        'note': '保底型只在预算覆盖强制保底时给出结论；预算不足直接判定做不到。',
    }


def _next_goal(payload):
    next_goal = payload.get('nextGoal', 'optional')
    if next_goal not in NEXT_GOALS:
        raise ValueError('下下个卡池的抽取意愿无效。')
    return next_goal


def _guarantee(payload, goal, budget):
    """Hard guarantee: only answer whether 120 draws are covered, never guess odds."""
    pity, free = _regular_budget(payload)
    available = free + budget
    if available < FIRST_UP:
        return _infeasible(FIRST_UP, FIRST_UP - available, budget, available, goal)
    rush_applied = available >= RUSH_AFTER_MAIN
    pmf = completion_pmf(pity, 0, start=0, rush=rush_applied)
    cdf = list(accumulate(pmf))
    draws = math.fsum(position * mass for position, mass in enumerate(pmf, 1))
    paid = expected_paid(pity, free, 0, start=0, rush=rush_applied)
    median = _first_at_least(cdf, 0.5)
    p80 = _first_at_least(cdf, 0.8)
    p90 = _first_at_least(cdf, 0.9)
    return {
        'version': VERSION,
        'goalType': 'guarantee',
        'banner': {'type': 'new-limited'},
        'feasible': True,
        'guarantee': {'at': FIRST_UP, 'available': available, 'shortfall': 0},
        'inputs': {'goal': goal, 'pity': pity, 'free': free, 'budget': budget},
        'odds': {'withinBudget': 1.0},
        'expectation': {'draws': draws, 'paid': paid, 'median': median,
                        'p80': p80, 'p90': p90, 'worstCase': FIRST_UP},
        'budget': {'paid': budget, 'total': available,
                   'shortfallPaid': max(paid - budget, 0.0),
                   'shortfallToP80': max(max(p80 - free, 0) - budget, 0)},
        'rush': {'auto': True, 'applied': rush_applied, 'at': RUSH_AFTER_MAIN},
        'action': {
            'code': 'pull-to-get',
            'headline': '保底可以做到',
            'detail': (f'免费 {free} 抽加自费 {budget} 抽共 {available} 抽，已覆盖第 {FIRST_UP} 抽保底，'
                       f'最迟第 {FIRST_UP} 抽必得；平均第 {draws:.1f} 抽出 UP（平均自费约 {paid:.2f} 抽）。'),
            'stopRule': '抽到当期 UP 即停；未出时补到第 120 抽保底。',
            'tone': 'pull',
            'reasons': [
                f'首 UP 保底按每期新池从 0 起算，第 {FIRST_UP} 抽必得。',
                f'当前免费 {free} 抽加自费 {budget} 抽已覆盖保底，不需要猜测概率。',
                f'期望自费约 {paid:.2f} 抽，中位第 {median} 抽。',
            ],
        },
        'warnings': [],
        'note': '保底型只回答“做不做得到”：预算覆盖第 120 抽即给出 100% 保底，否则直接判定做不到。',
    }


def _odds_curve(start_pity, free, budget):
    """Odds of a first UP for every paid amount 0..budget on one banner.

    Rush is automatic: it applies exactly when this banner's total draws reach
    the rush node, so callers never pass a separate rush switch.
    """
    base = list(accumulate(completion_pmf(start_pity, 0, start=0, rush=False)))
    rushed = list(accumulate(completion_pmf(start_pity, 0, start=0, rush=True)))
    values = []
    for paid in range(budget + 1):
        total = free + paid
        if total >= FIRST_UP:
            values.append(1.0)
        elif total <= 0:
            values.append(0.0)
        elif total >= RUSH_AFTER_MAIN:
            values.append(rushed[total - 1])
        else:
            values.append(base[total - 1])
    return values


def _probability(payload, goal, budget):
    """Maximise any-UP odds across this banner and the next one by marginal gain."""
    pity, free = _regular_budget(payload)
    next_free, next_free_source = _next_free(payload, free)
    next_goal = _next_goal(payload)
    weight = NEXT_WEIGHTS[next_goal]
    current = _odds_curve(pity, free, budget)
    # The next-next banner water is unknown; quote it from zero pity with its
    # own expected free allowance.
    later = _odds_curve(0, next_free, budget)
    best_k, best_score = 0, -1.0
    for k in range(budget + 1):
        score = current[k] + weight * later[budget - k]
        if score > best_score + 1e-12:
            best_score, best_k = score, k
    k = best_k
    odds_current = current[k]
    odds_later = later[budget - k]
    any_up = 1 - (1 - odds_current) * (1 - odds_later)
    total = free + k
    rush_applied = total >= RUSH_AFTER_MAIN
    pmf = completion_pmf(pity, 0, start=0, rush=rush_applied)
    cdf = list(accumulate(pmf))
    draws = math.fsum(position * mass for position, mass in enumerate(pmf, 1))
    paid = expected_paid(pity, free, 0, start=0, rush=rush_applied)
    median = _first_at_least(cdf, 0.5)
    p80 = _first_at_least(cdf, 0.8)
    p90 = _first_at_least(cdf, 0.9)
    if budget == 0:
        headline, tone = '没有可分配的自费预算', 'hold'
    elif k == budget:
        headline, tone = '建议本期用满预算', 'pull'
    elif k == 0:
        headline, tone = '建议本期不投入，预算留给下下池', 'hold'
    else:
        headline, tone = f'建议本期投入 {k} 抽，其余 {budget - k} 抽留给下下池', 'caution'
    reasons = [
        '目标是在有限抽数内拿到任意 UP，不锁定具体角色。',
        (f'本期投入 {k} 抽命中率约 {odds_current * 100:.1f}%；'
         f'下下池（零水位估算）投入 {budget - k} 抽命中率约 {odds_later * 100:.1f}%。'),
        (f'下下池意愿「{NEXT_GOAL_LABELS[next_goal]}」只作为权重 {weight:g} 参与边际收益比较，'
         '不再硬性预留抽数。'),
    ]
    if 0 < k < budget:
        gain_current = current[k] - current[k - 1]
        gain_later = weight * (later[budget - k + 1] - later[budget - k])
        reasons.append(f'第 {k + 1} 抽放本期约 +{gain_current * 100:.2f}%，'
                       f'放下下池约 +{gain_later * 100:.2f}%。')
    warnings = []
    if not rush_applied:
        warnings.append('总抽数不足 30 抽，加急本次没有计入任何概率与停点。')
    return {
        'version': VERSION,
        'goalType': 'probability',
        'banner': {'type': 'new-limited'},
        'feasible': True,
        'inputs': {'goal': goal, 'pity': pity, 'free': free, 'budget': budget,
                   'nextGoal': next_goal, 'nextFree': next_free,
                   'nextFreeSource': next_free_source},
        'odds': {'withinBudget': odds_current, 'nextNext': odds_later, 'anyUp': any_up},
        'allocation': {'budget': budget, 'nextPaid': k, 'nextNextPaid': budget - k,
                       'nextGoal': next_goal, 'weight': weight,
                       'nextNextAssumption': f'下下池按零水位、预计免费 {next_free} 抽估算'},
        'nextFree': {'value': next_free, 'source': next_free_source, 'used': True},
        'expectation': {'draws': draws, 'paid': paid, 'median': median,
                        'p80': p80, 'p90': p90, 'worstCase': FIRST_UP},
        'budget': {'paid': k, 'total': total, 'requestedPaid': budget,
                   'shortfallPaid': max(paid - k, 0.0),
                   'shortfallToP80': max(max(p80 - free, 0) - k, 0)},
        'rush': {'auto': True, 'applied': rush_applied, 'at': RUSH_AFTER_MAIN},
        'action': {
            'code': 'allocate',
            'headline': headline,
            'detail': (f'本期水位 {pity}，投入 {k} 抽的命中率约 {odds_current * 100:.1f}%；'
                       f'下下池按零水位估算 {budget - k} 抽约 {odds_later * 100:.1f}%，'
                       f'两池拿到任意 UP 的概率约 {any_up * 100:.1f}%。'),
            'stopRule': f'抽到任意 UP 即停；本期达到 {k} 抽仍未出 UP 就停手，把预算留给下下池。',
            'tone': tone,
            'reasons': reasons,
        },
        'warnings': warnings,
        'note': ('概率型按“任意 UP”目标，在本期与下下池之间按边际收益分配预算；'
                 f'下下池按零水位与预计免费 {next_free} 抽估算，意愿只作优先级权重。'),
    }


def _new_limited(payload, goal, budget):
    pity, free = _regular_budget(payload)
    next_free, next_free_source = _next_free(payload, free)
    next_goal = _next_goal(payload)
    # A later must-win banner keeps a hard 120-guarantee reserve, so the
    # current banner can only spend what is left of the paid budget. The
    # reserve uses the next banner's expected free draws, not this one's.
    reserve = max(FIRST_UP - next_free, 0) if next_goal == 'must' else 0
    usable = max(budget - reserve, 0)
    total = free + usable
    rush_applied = total >= RUSH_AFTER_MAIN
    pmf = completion_pmf(pity, 0, start=0, rush=rush_applied)
    cdf = list(accumulate(pmf))
    odds = 1.0 if total >= FIRST_UP else (cdf[total - 1] if total else 0.0)
    odds_free = cdf[free - 1] if free else 0.0
    draws = math.fsum(position * mass for position, mass in enumerate(pmf, 1))
    paid = expected_paid(pity, free, 0, start=0, rush=rush_applied)
    median = _first_at_least(cdf, 0.5)
    p80 = _first_at_least(cdf, 0.8)
    p90 = _first_at_least(cdf, 0.9)
    paid_to_p80 = max(p80 - free, 0)
    shortfall_paid = max(paid - usable, 0.0)
    shortfall_p80 = max(paid_to_p80 - usable, 0)

    # The next-next goal also moves the presentation bands: a later want needs
    # a higher confidence, a later skip may spend at a lower one.
    pull_level = (NEXT_WANT_PULL if next_goal == 'want'
                  else NEXT_SKIP_PULL if next_goal == 'skip' else WANT_PULL)
    code = _pick_action(goal, free, odds, pull_level)
    warnings = []
    if goal == 'must' and shortfall_p80:
        warnings.append(f'预算 {usable} 抽不足以覆盖八成出货情况，还需约 {shortfall_p80} 抽自费才能到第 {p80} 抽。')
    if goal == 'must' and paid > usable:
        warnings.append(f'本期平均自费约 {paid:.2f} 抽，高于当前可用预算 {usable} 抽；必得目标需准备追加预算。')
    if not rush_applied:
        warnings.append('总抽数不足 30 抽，加急本次没有计入任何概率与停点。')
    if reserve:
        warnings.append(f'下下个卡池是必得，按下下池预计免费 {next_free} 抽预留 {reserve} 抽'
                        f'（120 保底减去下下池免费 {next_free} 抽）；'
                        f'下期可用自费预算从 {budget} 压缩到 {usable} 抽。')
        if goal == 'must':
            warnings.append('本期必得与下下池必得同时满足需要追加预算；当前配置优先保证下下池。')

    if code == 'pull-to-get':
        headline = '建议抽到出为止'
        detail = (f'目标为必得。按当前水位 {pity}，本期首个 UP 平均在第 {draws:.1f} 抽出现'
                  f'（平均自费约 {paid:.2f} 抽），第 {p80} 抽前拿到 UP 的概率约 80%。')
        stop_rule = '出了当期 UP 即停；免费额度内的剩余抽数可以抽完，但不额外自费垫水位。'
        tone = 'pull'
    elif code == 'pull-within-budget':
        headline = '建议按预算抽到出'
        detail = (f'自费预算 {usable} 抽加免费 {free} 抽，共覆盖到第 {total} 抽，'
                  f'拿到 UP 的概率约 {odds * 100:.1f}%，已是值得按计划抽取的水平；'
                  f'平均自费约 {paid:.2f} 抽。')
        stop_rule = ('抽到当期 UP 即停；若未出，用完免费额度后停在自费预算上限。'
                     '若在第 46–59 抽出 UP，可补到第 60 抽拿下一期的免费额度。')
        tone = 'pull'
    elif code == 'conditional':
        headline = '建议先抽到预算上限，没出就停'
        detail = (f'预算内命中率约 {odds * 100:.1f}%，值得按计划试一次，但不建议追加。'
                  f'要覆盖八成情况约需第 {p80} 抽。')
        stop_rule = ('抽到当期 UP 即停；未出时停在自费预算上限，保留水位给下期。'
                     '若在第 46–59 抽出 UP，可补到第 60 抽拿下一期的免费额度。')
        tone = 'caution'
    elif code == 'free-only':
        headline = '建议只用免费抽试水'
        if goal == 'optional':
            detail = (f'本期前 {free} 抽免费，免费额度内拿到 UP 的概率约 {odds_free * 100:.1f}%。'
                      '目标不是必得，不建议额外自费。')
        else:
            detail = (f'按自费预算 {usable} 抽加免费 {free} 抽计算，命中率仅约 {odds * 100:.1f}%，'
                      f'不建议自费追 UP；免费额度内仍有约 {odds_free * 100:.1f}% 的机会。')
        stop_rule = '免费抽完即停；出了 UP 也继续用完免费额度，不追加自费。'
        tone = 'hold'
    else:
        headline = '建议本期跳过，把预算留给下期'
        detail = (f'按当前水位 {pity} 和预算 {usable} 抽，命中率仅约 {odds * 100:.1f}%，'
                  f'常规平铺每期拿 UP 的平均自费约 {FLAT_FIRST_UP_PAID:.2f} 抽。')
        stop_rule = '本期不抽；水位会保留到下期，下期仍按同一水位继续计算。'
        tone = 'hold'

    reasons = [
        f'平均第 {draws:.1f} 抽出 UP，中位停点第 {median} 抽，80% 情况在第 {p80} 抽内出货。',
        f'按自费 {usable} 抽加免费 {free} 抽计算，共可抽到第 {total} 抽。',
        f'常规平铺每期拿到首 UP 的平均自费约 {FLAT_FIRST_UP_PAID:.2f} 抽，可用来判断本期是否划算。',
    ]
    if reserve:
        reasons.append(f'为下下池必得预留 {reserve} 抽，本期可用自费预算 {usable} 抽。')
    elif next_goal == 'want':
        reasons.append('下下池还想要，本期需要更高把握（约 85%）才建议按预算投入。')
    elif next_goal == 'skip':
        reasons.append('下下池计划跳过，本期可以适当提高投入意愿（约 65% 把握即可按预算抽）。')
    if rush_applied:
        reasons.append(f'已计入第 {RUSH_AFTER_MAIN} 抽的加急机会（零成本额外十连）。')
    if free:
        reasons.append(f'本期前 {free} 抽免费；出了 UP 后仍建议把剩余免费额度抽完。')
    if pity >= 60:
        reasons.append(f'当前水位 {pity} 较高，距离六星保底最多 {80 - pity} 抽，继续抽的边际成本较低。')
    elif pity == 0:
        reasons.append('当前为零水位，首个 UP 的成本接近常规平铺水平。')
    else:
        reasons.append(f'当前水位 {pity} 会保留到下期，停手不会清空六星保底进度。')

    return {
        'version': VERSION,
        'goalType': 'single',
        'banner': {'type': 'new-limited'},
        'inputs': {'goal': goal, 'pity': pity, 'free': free, 'budget': budget,
                   'nextGoal': next_goal, 'nextFree': next_free,
                   'nextFreeSource': next_free_source},
        'odds': {'withinBudget': odds, 'withinFree': odds_free},
        'nextFree': {'value': next_free, 'source': next_free_source,
                     'used': bool(reserve)},
        'expectation': {'draws': draws, 'paid': paid, 'median': median,
                        'p80': p80, 'p90': p90, 'worstCase': FIRST_UP},
        'budget': {'paid': usable, 'total': total, 'requestedPaid': budget,
                   'shortfallPaid': shortfall_paid, 'shortfallToP80': shortfall_p80},
        'reservation': {'nextGoal': next_goal, 'reservePaid': reserve,
                        'usableBudget': usable, 'applied': bool(reserve)},
        'water': {'pity': pity, 'free': free, 'flatBenchmarkPaid': FLAT_FIRST_UP_PAID,
                  'carriesOver': True},
        'rush': {'auto': True, 'applied': rush_applied, 'at': RUSH_AFTER_MAIN},
        'action': {'code': code, 'headline': headline, 'detail': detail,
                   'stopRule': stop_rule, 'tone': tone, 'reasons': reasons},
        'warnings': warnings,
        'note': ('按常规限定新池计算：水位递推、120 首 UP 保底与免费抽优先；'
                 '复刻建议已移至 rerun_advice.py，当前未接入。概率来自现有规划亏损的同一动态规划。'),
    }


def advise(payload):
    """Validate the questionnaire and quote one clear recommendation."""
    if not isinstance(payload, dict):
        raise ValueError('抽取建议参数格式错误。')
    banner_type = payload.get('bannerType', 'new-limited')
    if banner_type != 'new-limited':
        raise ValueError('抽取建议只支持常规限定新池。')
    goal_type = payload.get('goalType', 'single')
    if goal_type not in GOAL_TYPES:
        raise ValueError('目标类型必须是单池评估、保底型或概率型。')
    goal = payload.get('goal', 'want')
    if goal not in GOALS:
        raise ValueError('抽取目标必须是必得、想要或可有可无。')
    budget = payload.get('budget', 0)
    if not _integer(budget, 0, 10000):
        raise ValueError('可投入自费抽数必须是0–10000的整数。')
    if goal_type == 'guarantee':
        return _guarantee(payload, goal, budget)
    if goal_type == 'probability':
        return _probability(payload, goal, budget)
    return _new_limited(payload, goal, budget)
