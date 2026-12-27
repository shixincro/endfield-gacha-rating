'use strict';

const {LIMITED, COMMON} = require('../gacha_rating_app/character_ledger');
const dp = require('./special_dp');

const LABELS = {reprint: '重构', celebration: '庆典', standard: '常驻', beginner: '新手'};
const NAMES = ['莱万汀', '洁尔佩塔'];
const RULES = Object.freeze({
  debut: {rush: [30], offLimited: true},
  reprint: {rush: [30, 60, 90], offLimited: []},
  celebration: {rush: [30], offLimited: false, gift120: true},
  standard: {rush: [], offLimited: false},
  beginner: {rush: [], offLimited: false},
});
class InputError extends Error {}
function requireFact(value, text) {
  if (!value) throw new InputError(text);
}
function number(n, max) { return Number.isSafeInteger(n) && n >= 0 && n <= max; }
function label(s) { return typeof s === 'string' && s.trim().length > 0 && s.length <= 80; }
function quota(rule, n) {
  return RULES[rule].rush.filter(t => t <= n).length;
}
function isUp(rule, up, name) {
  const normalized = name === '俊卫' ? '骏卫' : name;
  if (rule === 'reprint' && normalized === up) return true;
  if (rule === 'reprint' && RULES.reprint.offLimited.includes(normalized)) return false;
  if (rule === 'celebration') {
    if (NAMES.includes(normalized)) return true;
    requireFact(['艾尔黛拉', '骏卫'].includes(normalized), '庆典六星身份需核对');
  }
  requireFact(COMMON.includes(normalized), '存在未确认或不属于本池的六星身份');
  return false;
}
function addRush(rule, series, batch, visitLength, rush) {
  requireFact(number(batch?.at, visitLength) && Array.isArray(batch.events) &&
    batch.events.length <= 10 && (batch.draws ?? 10) === 10, '加急须有完整的十连批次及使用位置');
  const at = series.total + batch.at;
  requireFact(series.batches < quota(rule, at), '加急用量超过同名池已解锁批次');
  rush.draws += 10;
  series.batches++;
  for (const hit of batch.events) {
    rush.six++;
    rush.up += Number(isUp(rule, series.up, hit?.character));
  }
}

// Ordinary vouchers advance the main clock. A rush is always separate.
// The two input formats describe the same allowance and must never stack.
function vouchers(v, max) {
  const n = v.freeAllowance ?? 0, positions = v.freeDrawPositions ?? [];
  requireFact(number(n,10000) && Array.isArray(positions) && positions.length <= max &&
    positions.every((k,i) => number(k,max) && k > (positions[i-1] ?? 0)),
    '免费主抽位置应为不重复且递增的正整数');
  requireFact(!positions.length || !n || positions.length === Math.min(n,max),
    '免费主抽额度与实际位置不符');
  return positions.length ? [...positions] : Array.from({length:n},(_,i)=>i+1);
}

// Input is a confirmed, chronological sequence of visits. A series key
// identifies the same rerun banner across visits, never its release banner.
function replay(rule, source) {
  if (label(source?.holdReason)) throw new InputError(source.holdReason);
  requireFact(source?.completeHistory === true && number(source.initialPity, 79),
    '缺少已确认的起点或完整进度');
  requireFact(rule === 'reprint' || source.initialPity === 0, '独立寻访未确认从第 1 抽开始');
  requireFact(Array.isArray(source.visits) && source.visits.length <= 1000, '缺少按时间排列的记录');
  const byId = new Map(), visits = [], free = [];
  const rush = {draws: 0, six: 0, up: 0};
  let total = 0, water = source.initialPity, lastUp = 0, lastSix = 0, lastSwitch = 0;
  let six = 0, naturalUp = 0, forced = 0, gifts = 0;
  for (const v of source.visits) {
    requireFact(number(v?.total, 10000) && Array.isArray(v.events) && Array.isArray(v.rushBatches ?? []),
      '主抽、六星明细或加急批次缺失');
    const local = vouchers(v, v.total);
    if (local.length) {
      requireFact(rule === 'celebration', '含额外主抽抵扣，需核对本池参照');
      for (const k of local) free.push(k + total);
    }
    const id = rule === 'reprint' ? v.seriesId : rule;
    requireFact(label(id) && (rule !== 'reprint' || LIMITED.includes(v.up)), '缺少同名池标识或 UP');
    if (!v.total && !v.events.length && !v.rushBatches?.length && !v.gifts?.length) continue;
    requireFact(total + v.total <= 10000 && (rule !== 'beginner' || total + v.total <= 40),
      '累计主抽超出支持范围');
    const s = byId.get(id) || {id, up: v.up, opening: water, visits: 0, total: 0, six: 0,
      mainUp: 0, firstUp: null, lastUp: null, inherited120: false, forced: 0, gifts: 0, batches: 0};
    requireFact(s.up === v.up && (v.progressBefore == null || v.progressBefore === s.total) &&
      (v.openingPity == null || v.openingPity === water), '同名池 UP、累计进度或入场水位冲突');
    requireFact(s.total || v.total, '加急缺少此前主抽的解锁记录');
    byId.set(id, s);
    const prior = s.total, opening = water;
    for (const batch of v.rushBatches ?? []) addRush(rule, s, batch, v.total, rush);
    if (!v.total) {
      requireFact(!v.events.length && !v.gifts?.length, '零主抽记录含有主池出货或赠礼');
      s.availableBatches = quota(rule, s.total) - s.batches;
      continue;
    }
    if (id !== visits.at(-1)?.id) lastSwitch = total;
    s.visits++;
    if (rule === 'reprint' && prior && !s.firstUp) s.inherited120 = true;
    let idx = 0;
    const given = [];
    for (let at = 1; at <= v.total; at++) {
      const n = prior + at;
      const event = v.events[idx]?.at === at ? v.events[idx++] : null;
      const force = rule === 'reprint' && n === 120 && !s.firstUp;
      requireFact(!!event || water < 79, '第 80 抽缺少六星');
      requireFact(!!event || rule !== 'beginner' || n < 40 || six > 0, '新手前 40 抽缺少六星');
      requireFact(!force || !!event, '同名重构累计第 120 抽缺少首 UP');
      if (event) {
        const hit = isUp(rule, s.up, event.character);
        requireFact(!force || hit, '同名重构累计第 120 抽应为首 UP');
        requireFact(event.forced == null || event.forced === force, '120 保底标记与主抽明细冲突');
        six++;
        s.six++;
        water = 0;
        lastSix = total + at;
        if (hit) {
          naturalUp += Number(!force);
          forced += Number(force);
          s.forced += Number(force);
          s.mainUp++;
          s.firstUp ??= n;
          s.lastUp = n;
          lastUp = total + at;
        }
      } else water++;
      if ((rule === 'celebration' && n === 120) ||
          ((rule === 'reprint' || rule === 'celebration') && n % 240 === 0)) {
        given.push(at);
        gifts++;
        s.gifts++;
        s.lastUp = n;
        lastUp = total + at;
      }
    }
    requireFact(idx === v.events.length, '六星位置越界、重复或未按先后排序');
    if (v.gifts != null) requireFact(Array.isArray(v.gifts) && v.gifts.length === given.length &&
      v.gifts.every((item, i) => (item?.at ?? item) === given[i]), '赠礼与同名系列累计节点不符');
    s.total += v.total;
    s.availableBatches = quota(rule, s.total) - s.batches;
    total += v.total;
    visits.push({id, prior, opening, total: v.total, endWater: water, given});
  }
  requireFact(total > 0, '未提供真实主抽');
  const series = [...byId.values()];
  requireFact(series.length <= 100, '系列数超出计算范围');
  const whole = vouchers(source, total);
  requireFact(!whole.length || rule === 'celebration', '含额外主抽抵扣，需核对本池参照');
  requireFact(!whole.length || !free.length || String(whole) === String(free), '全池和分段免费主抽不一致');
  const positions = whole.length ? whole : free;
  requireFact(positions.every((p,i) => p > (positions[i-1] ?? 0) && p<=10000), '免费主抽区间重叠或越界');
  const paid = total - positions.filter(t=>t<=total).length;
  return {rule, total, paid, freeDrawPositions: positions, opening: source.initialPity, water, lastUp, lastSix, lastSwitch, visits, series,
    six, up: naturalUp + forced + gifts, naturalUp, forced, gifts, rush};
}

function upPart(data, expected, nextId) {
  const {rule, series, total, water, lastUp, lastSwitch, opening, up} = data;
  const celebration = rule === 'celebration';
  const pending = series.filter(s => !s.mainUp && !s.gifts);
  const goals = series.map(s => Math.max(1, s.mainUp + s.gifts));
  requireFact(nextId == null || pending.some(s => s.id === nextId), '指定的首个补完系列不在未完成列表内');
  // A tail already spent in a later banner stays in cost, even when the
  // later banner was a return visit to a previously completed series.
  const excludedDraws = pending.length ? 0 : total - Math.max(lastUp, lastSwitch);
  const cost = total - excludedDraws;
  let scenarios;
  if (celebration && !pending.length) {
    scenarios = [{first: null, expectedRemaining: 0,
      score: dp.rank(dp.orderedUp(goals, 0, cost, true), cost)}];
  } else {
    // Before the first celebration UP, time to the first copy is capped at
    // 120 by the gift. It has the same time law, but does NOT reset water.
    scenarios = dp.completionOrders(goals, cost, pending, water, opening, nextId);
  }
  const scores = scenarios.map(x => x.score);
  const low = Math.min(...scores), high = Math.max(...scores);
  const range = high - low > 1e-10;
  return {score: range ? null : low, ...(range ? {scoreRange: [low, high]} : {}), weight: expected,
    details: {method: celebration ? 'celebration-up-gift-cost' : 'reprint-m4-ordered-up-cost',
      goals, observed: up, cost, excludedDraws, water, projected: !!pending.length,
      pending: pending.map(s => s.id), scenarios, gifts: data.gifts, forced: data.forced}};
}

function sixPart(data, expected) {
  const {rule, total, opening, water, lastSix, series, six} = data;
  const firstDeadline = rule === 'beginner' ? 40 : null;
  const cap = six ? lastSix : total;
  let score;
  if (six) {
    const law = rule === 'reprint' ? dp.orderedSix(six, series.length, opening, cap)
      : dp.ordinarySix(six, opening, cap, firstDeadline);
    score = dp.rank(law, cap);
  } else {
    // No gold at all implies <80 main draws. No forced reprint 120 can
    // precede this first gold. Projection does not create an actual copy.
    const remaining = dp.goldGap(water, firstDeadline ? firstDeadline - total : null);
    score = dp.rank(dp.goldGap(opening, firstDeadline), total, remaining);
  }
  return {score, weight: expected, details: {method: rule + '-six-cost',
    observed: six, cost: cap, excludedDraws: total - cap, water, projected: !six, forced: data.forced}};
}

// Retained solely as the original no-rush control for M4 comparisons.
// Active account scoring uses four_score.js and the configured batch nodes.
function evaluate(rule, source) {
  const data = replay(rule, source);
  const expected = dp.exposure(data.visits, data.opening, rule);
  const parts = {}, errors = {};
  const attempt = (key, fn) => {
    try { parts[key] = fn(); }
    catch (e) {
      if (!(e instanceof dp.ModelLimit || e instanceof InputError)) throw e;
      errors[key] = e.message;
    }
  };
  attempt('characterSix', () => sixPart(data, expected.six));
  if (rule === 'reprint' || rule === 'celebration') {
    attempt('up', () => upPart(data, expected.up, source.nextSeriesId));
  }
  for (const s of data.series) {
    if (rule !== 'reprint') continue;
    s.aDraws = s.firstUp ?? s.total;
    s.bDraws = s.total - s.aDraws;
    // Standalone first-copy ranks are explanatory, not extra fusion terms.
    if (s.firstUp) s.firstUpScore = dp.rank(dp.firstUp(0, s.opening), s.firstUp);
  }
  return {actual: data, expected, parts, errors};
}

module.exports = {evaluate, replay, InputError, sixPart, LABELS, RULES, NAMES};
