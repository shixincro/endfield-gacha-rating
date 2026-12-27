"""Classify normalized 小黑盒 screenshots before the debut avatar fallback.

Keep evidence in display order. Only visits are chronological. Never merge
these records into the ordinary character pools used for planning.
"""
from __future__ import annotations

import re
from collections import Counter

import importer
from special_records import RERUNS


LABELS = {'debut': '限定池', 'reprint': '复刻池', 'celebration': '庆典池',
          'standard': '常驻池', 'beginner': '新手池', 'weapon': '武器池'}
TABS = {**{v: k for k, v in LABELS.items()}, '基准池': 'standard', '启程池': 'beginner'}
FIXED = ('standard', 'beginner')
TITLES = {**dict.fromkeys(importer.BANNERS, 'debut'), **dict.fromkeys(RERUNS, 'reprint'),
          '辉光庆典': 'celebration', '基础寻访': 'standard', '启程寻访': 'beginner'}
SUMMARY = {'reprint': ('复刻',), 'celebration': ('庆典',),
           'standard': ('常驻', '基准'), 'beginner': ('新手', '启程')}


def _text(value):
    return re.sub(r'[\s,，]', '', value)


def _number(pattern, text):
    m = re.search(pattern, text)
    return int(m[1]) if m else None


def _selected_tab(image, rows):
    """Tab captions and summary headings can coexist. Require an underline."""
    selected = set()
    for row in rows:
        tab = TABS.get(_text(row['text']))
        if not tab:
            continue
        x0, y0, x1, y1 = map(round, row['box'])
        h = y1 - y0
        if h < 8 or x1 - x0 < 15:
            continue
        # A single, almost continuous horizontal stroke below the caption.
        band = image[y1+round(.15*h):y1+round(1.6*h), max(x0, 0):x1]
        if band.size and ((band[:, :, :3].max(axis=2) < 100).mean(axis=1) > .72).any():
            selected.add(tab)
    return selected


def _title(raw):
    for name, family in TITLES.items():
        if _text(name) in raw:
            return family, name
    if '申领' in raw:
        return 'weapon', raw
    return None, None


def _cards(rows):
    cards = []
    for row in rows:
        if row['box'][0] > 250 or '合计' not in _text(row['text']):
            continue
        y = row['y']
        if cards and y - cards[-1]['totalRow']['y'] < 18:
            continue
        line = importer._same_line(rows, y, 18)
        header = ''.join(_text(r['text']) for r in line)
        above = [r for r in rows if r['box'][0] <= 250 and 13 < y-r['y'] < 120
                 and not re.search(r'\d+抽|免费|合计|至今|^\d{2}-\d{2}', _text(r['text']))
                 and _text(r['text']) not in TABS]
        title = max(above, key=lambda r: r['y'], default=None)
        raw = ''.join(r['text'] for r in importer._same_line(rows, title['y'], 14)
                      if r['box'][0] < 470) if title else ''
        family, name = _title(_text(raw))
        cards.append({'rawTitle': raw, 'header': header, 'totalRow': {**row, 'text': header},
                      'startY': title['y'] if title else y, 'banner': name, 'family': family,
                      'total': _number(r'合计(\d+)抽', header), 'tail': _number(r'垫(\d+)', header),
                      'cumulative': _number(r'同名池已抽(\d+)', header)})
    return cards


def _summary(rows, slot):
    summary = next((s for label in SUMMARY[slot] if (s := importer.parse_summary(rows, label))), None)
    if not summary or summary['K6'] is not None or slot == 'reprint':
        return summary
    # For pools without an off-banner column, the upper number above 出卡数
    # stands alone. Do not use an adjacent 六星平均 or a main total.
    col = summary['evidence']['rows']
    counts = {int(_text(n['text'])) for label in col if _text(label['text']) == '出卡数'
              for n in col if 0 < label['y']-n['y'] <= 80 and abs(n['x']-label['x']) < 45
              and re.fullmatch(r'\d+', _text(n['text']))}
    if len(counts) == 1:
        summary['K6'] = counts.pop()
    return summary


def _mismatch(slot, actual, title=''):
    if actual == 'weapon':
        raise importer.ScreenshotImportError('screenshot_weapon_pool', '暂不支持武器池识图。')
    label = f'「{title}」' if title else ''
    raise importer.ScreenshotImportError('screenshot_wrong_family',
        f'{LABELS[slot]}窗口检测到{LABELS[actual]}{label}，请移至{LABELS[actual]}窗口。')


def _confirm(slot, reason):
    raise importer.ScreenshotImportError('screenshot_confirm_family',
        f'{LABELS[slot]}窗口{reason}，请确认池型和明细完整后再导入。')


def _portrait(image, bar, rush, pulls):
    """Reuse the normal frame finder and its acceptance thresholds."""
    import cv2
    from avatar_match import match_avatar
    from avatar_locator import locate_avatar
    frame = locate_avatar(image, bar, clipped_rush_placeholder=rush and pulls == 10)
    x, y, w, h = frame['box']
    crop = image[y:y+h, x:x+w]
    identity = {'avatar': frame, 'kind': 'unknown', 'character': None}
    if frame.get('needs_review') or not crop.size:
        return identity
    saturation = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)[:, :, 1]
    if float((saturation > 25).mean()) <= .08:
        return {**identity, 'kind': 'no_six'}
    try:
        match = match_avatar(crop)
    except (ImportError, FileNotFoundError):
        return identity
    identity['match'] = match
    if match.get('needs_review') is False and match.get('character'):
        identity.update(kind='six', character=match['character'])
    return identity


def _read_rows(image, rows, bars, card, end):
    begin = card['totalRow']['y']
    section = [r for r in rows if begin < r['y'] < end]
    labels = [r for r in section if r['box'][0] < 240 and re.search(r'免费.*[十连]', _text(r['text']))]
    first = min((r['y'] for r in labels), default=end)
    card.update(rushLabels=labels, gifts=[r for r in section if _text(r['text']) == '赠'],
                main=[], rush=[])
    for bar in bars:
        x, y, w, h = bar
        cy = y + h / 2
        if not begin + 15 < cy < end:
            continue
        line = importer._same_line(section, cy, max(18, h*.6))
        raw = ''.join(_text(r['text']) for r in line if x-20 <= r['box'][0] < x+min(w, 180))
        pulls = _number(r'^(\d+)抽', raw)
        if pulls is None and raw.isdigit():
            pulls = int(raw)
        # Decorative badges are not result bars. Only omit them with positive
        # text evidence; a blank or malformed number needs review.
        if raw and not re.search(r'\d|抽', raw) and re.search(r'超欧|超非|限定|双金|三金', raw):
            continue
        is_rush = cy >= first
        card['rush' if is_rush else 'main'].append({
            'box': list(bar), 'raw': raw, 'pulls': pulls, 'rows': line,
            'carried': _number(r'已垫(\d+)', ''.join(_text(r['text']) for r in line)),
            **_portrait(image, bar, is_rush, pulls)})


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _batches(entries, limit):
    """A repeated 免费十连 labels a row, not necessarily a new ten-pull.

    Enumerate partitions up to the unlocked count (at most three). A miss
    occupies a full batch. If two partitions fit, neither is safe to use.
    """
    groups = []

    def split(i, parts):
        if i == len(entries):
            groups.append(parts)
            return
        if len(parts) == limit or len(groups) > 1:
            return
        if entries[i]['kind'] == 'no_six':
            if entries[i]['pulls'] == 10:
                split(i+1, parts + [[]])
            return
        hits, pos = [], 0
        for j in range(i, len(entries)):
            row = entries[j]
            pos += row['pulls']
            if row['kind'] != 'six' or pos > 10:
                break
            hits.append({'character': row['character'], 'at': pos, 'pulls': row['pulls']})
            split(j+1, parts + [hits.copy()])

    split(0, [])
    _require(groups, '加急明细与已解锁次数不符')
    _require(len(groups) == 1, '加急六星可能属于不同十连，批次待核对')
    return groups[0]


def _visits(slot, cards, summary):
    totals, batches = Counter(), Counter()
    visits, water = [], 0
    for card in reversed(cards):
        banner = card['banner']
        if slot == 'reprint':
            _require(banner in RERUNS, '复刻池名待核对')
        if slot == 'celebration':
            _require(banner == '辉光庆典', '庆典池名待核对')
        prior = totals[banner]
        main, rush = card['main'], card['rush']
        _require(main or rush, '未读到抽数明细')
        _require(all(r['pulls'] and 1 <= r['pulls'] <= 80 for r in main + rush), '明细抽数待核对')
        _require(all(r['kind'] != 'unknown' for r in main + rush), '六星头像待核对')
        _require(all(r['kind'] == 'six' for r in main[1:]), '尾垫位置待核对')
        tail = main[0]['pulls'] if main and main[0]['kind'] == 'no_six' else 0
        total = sum(r['pulls'] for r in main)
        if slot not in FIXED:
            _require(card['total'] == total and card['tail'] in (None, tail), '合计或尾垫与明细不符')
        _require(card.get('cumulative') in (None, prior+total), '同名池累计与本次明细不符')
        _require(bool(card['rushLabels']) == bool(rush) and len(card['rushLabels']) <= len(rush),
                 '免费十连明细不完整')
        visit = {'total': total, 'events': [], 'rushBatches': []}
        if slot == 'reprint':
            visit.update(seriesId=banner, up=RERUNS[banner], progressBefore=prior, openingPity=water)
        pos = 0
        for row in reversed(main):
            pos += row['pulls']
            _require(row['carried'] in (None, water), '已垫抽数与前池尾垫不符')
            water += row['pulls']
            if row['kind'] == 'six':
                _require(water <= 80, '跨池六星间隔超过 80 抽')
                visit['events'].append({'at': pos, 'character': row['character']})
                water = 0
            else:
                _require(water < 80, '跨池尾垫达到 80 抽')
        totals[banner] += total
        nodes = {'celebration': (30,), 'reprint': (30, 60, 90)}.get(slot, ())
        available = [n for n in nodes if n <= totals[banner]][batches[banner]:]
        for node, hits in zip(available, _batches(rush[::-1], len(available))):
            # The separate panel does not tell us the main position. Label
            # the same convention as the regular pool, never claim observation.
            visit['rushBatches'].append({'at': max(0, node-prior), 'events': hits,
                                          'timingEvidence': 'assumed-at-unlock'})
            batches[banner] += 1
        visits.append(visit)
    total = sum(totals.values())
    _require(total > 0, '没有可核对的主抽')
    if slot == 'beginner':
        _require(total == 40, '新手明细不足 40 抽，范围待核对')
        _require(any(v['events'] for v in visits), '新手前 40 抽未读到六星')
    if summary:
        six = sum(len(v['events']) for v in visits)
        _require(summary.get('N') in (None, total) and summary.get('K6') in (None, six),
                 f'{LABELS[slot]}顶部汇总与明细不符')
        if slot == 'reprint':
            off = sum(e['character'] != v['up'] for v in visits for e in v['events'])
            _require(summary.get('off') in (None, off), '复刻池歪数与头像不符')
    return visits


def parse_screenshot(image, rows, output_dir, slot='debut', confirmed=False):
    """Return None for the ordinary parser, or one independent document.

    All coordinates are normalized to width 1000. Keep boxes and original OCR
    rows against the same source image without making duplicate image files.
    """
    if slot not in LABELS or slot == 'weapon':
        raise importer.ScreenshotImportError('screenshot_wrong_family', '请选择角色池窗口。')
    cards = _cards(rows)
    tabs = _selected_tab(image, rows)
    for actual in tabs:
        if actual != slot:
            _mismatch(slot, actual)
    for card in cards:
        if card['family'] and card['family'] != slot:
            _mismatch(slot, card['family'], card['banner'])
        if '同名池已抽' in card['header'] and slot != 'reprint':
            _mismatch(slot, 'reprint', card['rawTitle'])
    year = next((r for r in rows if r['box'][0] < 250 and re.fullmatch(r'20\d{2}年', _text(r['text']))), None)
    if not cards and not year:
        # Even when OCR lost 合计, do not pass a known rerun to the regular
        # portrait fallback. Only a left-hand heading counts as a title.
        for row in rows:
            if row['box'][0] < 250:
                family, name = _title(_text(row['text']))
                if family and family != slot:
                    _mismatch(slot, family, name)
        if slot == 'debut':
            return None
        raise importer.ScreenshotImportError('screenshot_wrong_family', f'{LABELS[slot]}窗口未读到合计或年份，请提供完整明细。')
    if slot == 'debut' and cards and any(c['family'] for c in cards):
        if not tabs and not confirmed and any(not c['family'] for c in cards):
            unknown = next(c for c in cards if not c['family'])
            _confirm(slot, f'未能核实卡头「{unknown["rawTitle"] or "未读到池名"}」')
        return None
    proto = importer._prototype()
    bars = proto.find_bars(image)
    if not cards:
        cards = [{'totalRow': year, 'startY': year['y'], 'rawTitle': '', 'banner': None,
                  'total': None, 'tail': None}]
    for i, card in enumerate(cards):
        end = cards[i+1]['startY'] if i+1 < len(cards) else image.shape[0]
        _read_rows(image, rows, bars, card, end)
    main = [r for c in cards for r in c['main']]
    total = sum(r['pulls'] or 0 for r in main)
    reliable = bool(main) and all(r['pulls'] for r in main)
    unnamed = not any(c['banner'] for c in cards)
    if reliable and unnamed and total == 40 and slot != 'beginner' and not confirmed:
        raise importer.ScreenshotImportError('screenshot_beginner_warning',
            f'无池名明细合计 40 抽。这张图可能是新手池，请确认导入窗口（当前为{LABELS[slot]}）。')
    if reliable and total > 40 and slot == 'beginner':
        raise importer.ScreenshotImportError('screenshot_wrong_family',
            f'新手池窗口识别到 {total} 抽，超过 40 抽，请核对常驻池窗口。')
    if slot not in FIXED and year and unnamed:
        if reliable and total > 40:
            _mismatch(slot, 'standard')
        if not confirmed:
            _confirm(slot, '只读到年份明细，可能是常驻池或新手池')
        if slot == 'debut':
            # There is no debut card here. Keep the explicit warning visible
            # in group validation instead of passing year rows to avatar lookup.
            return {'kind': 'unsupported', 'pools': [], 'weapon': None, 'overview': {}, 'issues': [],
                    'screenshotEvidence': {'cards': cards}}
    if slot == 'debut':
        if not tabs and not confirmed:
            _confirm(slot, f'未能核实卡头「{cards[0]["rawTitle"] or "未读到池名"}」')
        return None
    for card in cards:
        if slot == 'reprint' and not card['banner'] and not year:
            if not tabs and '同名池已抽' not in card['header'] and not confirmed:
                _confirm(slot, f'未能核实卡头「{card["rawTitle"] or "未读到池名"}」')
            from header_avatar import recover_header_banner
            match = recover_header_banner(image, card['totalRow'], {v: k for k, v in RERUNS.items()})
            card['headerAvatar'] = match
            if match.get('needs_review') is False:
                card['banner'] = match['banner']
    summary = _summary(rows, slot)
    if not confirmed and slot not in FIXED and (summary or {}).get('N') is None:
        _confirm(slot, f'只读到卡头「{cards[0]["banner"] or "待核对"}」，缺少该池顶部总抽数')
    if not confirmed and slot in FIXED and not year and not tabs and unnamed:
        _confirm(slot, '未读到年份或选中页签')
    issues = []
    try:
        visits = _visits(slot, cards, summary)
        source = {'completeHistory': True, 'initialPity': 0, 'visits': visits}
    except ValueError as exc:
        source = {'holdReason': str(exc)}
        issues.append(importer.issue('special_screenshot_review', f'{LABELS[slot]}待核对，{exc}。'))
    return {'kind': 'special', 'screenshotFamily': slot, 'pools': [], 'weapon': None,
            'specialPools': {slot: source}, 'overview': {slot: summary}, 'issues': issues,
            'screenshotEvidence': {'cards': cards, 'selectedTabs': sorted(tabs),
                                   'confirmed': confirmed is True, 'normalizedWidth': 1000}}
